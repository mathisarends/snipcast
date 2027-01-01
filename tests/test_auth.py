import asyncio
import functools
import hashlib
import json
from base64 import urlsafe_b64encode
from collections.abc import AsyncGenerator
from pathlib import Path
from unittest.mock import AsyncMock
from urllib.parse import parse_qs, urlsplit

import httpx
import httpx2
import pytest
from fastapi_canon.testing import running
from filelock import FileLock
from mcp.shared.auth import OAuthToken

from snipcast.config import Config
from snipcast.features.library.application.service import LibrarySync
from snipcast.features.library.domain.errors import SignInRequiredError
from snipcast.features.library.infrastructure import auth
from snipcast.features.library.infrastructure.auth import Credentials, session
from snipcast.server import create_app

CALLBACK = "http://127.0.0.1:8765/login/callback"


class SnipdAccount:
    issuer = "https://issuer.example"
    metadata = "https://mcp.snipd.com/.well-known/oauth-protected-resource/mcp"

    def __init__(self) -> None:
        self.challenge = ""
        self.redirect_uris: list[str] = []
        self.valid_tokens: set[str] = set()
        self.grants: list[str] = []
        self.expires_in = 3600
        self.revoked = False

    def respond(self, request: httpx2.Request) -> httpx2.Response:
        url = str(request.url)
        if url == auth.ENDPOINT:
            return self._mcp(request)
        if url == self.metadata:
            return httpx2.Response(
                200,
                json={
                    "resource": auth.ENDPOINT,
                    "authorization_servers": [self.issuer],
                    "scopes_supported": ["snipd:read", "snipd:write"],
                },
            )
        if url == f"{self.issuer}/.well-known/oauth-authorization-server":
            return httpx2.Response(
                200,
                json={
                    "issuer": self.issuer,
                    "authorization_endpoint": f"{self.issuer}/authorize",
                    "registration_endpoint": f"{self.issuer}/register",
                    "token_endpoint": f"{self.issuer}/token",
                    "response_types_supported": ["code"],
                    "code_challenge_methods_supported": ["S256"],
                },
            )
        if url == f"{self.issuer}/register":
            client = json.loads(request.content)
            self.redirect_uris += client["redirect_uris"]
            return httpx2.Response(201, json={**client, "client_id": "test-client"})
        assert url == f"{self.issuer}/token"
        return self._token(parse_qs(request.content.decode()))

    def _mcp(self, request: httpx2.Request) -> httpx2.Response:
        token = request.headers.get("authorization", "").removeprefix("Bearer ")
        if token not in self.valid_tokens:
            challenge = f'Bearer resource_metadata="{self.metadata}"'
            return httpx2.Response(401, headers={"WWW-Authenticate": challenge})
        if request.method != "POST":
            return httpx2.Response(405)
        message = json.loads(request.content)
        if "id" not in message:
            return httpx2.Response(202)
        result = {
            "protocolVersion": message["params"]["protocolVersion"],
            "capabilities": {},
            "serverInfo": {"name": "Snipd", "version": "1"},
        }
        return httpx2.Response(
            200, json={"jsonrpc": "2.0", "id": message["id"], "result": result}
        )

    def _token(self, data: dict[str, list[str]]) -> httpx2.Response:
        grant = data["grant_type"][0]
        self.grants.append(grant)
        if self.revoked:
            return httpx2.Response(400, json={"error": "invalid_grant"})
        if grant == "authorization_code":
            assert data["code"] == ["fixture-code"]
            digest = hashlib.sha256(data["code_verifier"][0].encode()).digest()
            assert urlsafe_b64encode(digest).decode().rstrip("=") == self.challenge
        else:
            assert data["refresh_token"] == ["renew"]
        token = f"token-{len(self.grants)}"
        self.valid_tokens = {token}
        return httpx2.Response(
            200,
            json={
                "access_token": token,
                "refresh_token": "renew",
                "token_type": "Bearer",
                "expires_in": self.expires_in,
            },
        )


@pytest.fixture
def snipd(monkeypatch: pytest.MonkeyPatch) -> SnipdAccount:
    account = SnipdAccount()
    transport = httpx2.MockTransport(account.respond)
    client = functools.partial(httpx2.AsyncClient, transport=transport)
    monkeypatch.setattr(auth.httpx2, "AsyncClient", client)
    return account


@pytest.fixture
def imported(monkeypatch: pytest.MonkeyPatch) -> AsyncMock:
    sync_library = AsyncMock(spec=LibrarySync.sync_library)
    monkeypatch.setattr(LibrarySync, "sync_library", sync_library)
    return sync_library


@pytest.fixture
async def browser(
    tmp_path: Path, snipd: SnipdAccount, imported: AsyncMock
) -> AsyncGenerator[httpx.AsyncClient]:
    app = create_app(Config(data_dir=tmp_path, refresh_minutes=0))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost:8765"
    ) as client:
        yield client


async def authorize(browser: httpx.AsyncClient, snipd: SnipdAccount) -> dict[str, str]:
    response = await browser.get("/login")
    assert response.status_code == 303
    url = urlsplit(response.headers["location"])
    assert f"{url.scheme}://{url.netloc}{url.path}" == f"{snipd.issuer}/authorize"
    query = {name: value for name, (value,) in parse_qs(url.query).items()}
    snipd.challenge = query["code_challenge"]
    return query


async def test_browser_sign_in_connects_and_imports_the_library(
    browser: httpx.AsyncClient, snipd: SnipdAccount, imported: AsyncMock, tmp_path: Path
):
    query = await authorize(browser, snipd)
    assert query["redirect_uri"] == CALLBACK
    assert query["scope"] == "snipd:read"
    assert query["code_challenge_method"] == "S256"
    assert not (tmp_path / "client.json").exists()

    response = await browser.get(
        "/login/callback", params={"code": "fixture-code", "state": query["state"]}
    )
    assert response.status_code == 200
    assert response.text.startswith("Snipd is connected.")
    imported.assert_awaited_once()
    async with session(tmp_path):
        pass
    assert snipd.grants == ["authorization_code"]


async def test_expired_token_is_refreshed_without_a_browser(
    browser: httpx.AsyncClient, snipd: SnipdAccount, tmp_path: Path
):
    snipd.expires_in = 0
    query = await authorize(browser, snipd)
    params = {"code": "fixture-code", "state": query["state"]}
    await browser.get("/login/callback", params=params)
    snipd.expires_in = 3600
    snipd.grants.clear()
    async with session(tmp_path):
        pass
    assert snipd.grants == ["refresh_token"]


async def test_revoked_access_asks_for_a_new_sign_in(
    browser: httpx.AsyncClient, snipd: SnipdAccount, tmp_path: Path
):
    query = await authorize(browser, snipd)
    params = {"code": "fixture-code", "state": query["state"]}
    await browser.get("/login/callback", params=params)
    snipd.valid_tokens.clear()
    with pytest.raises(SignInRequiredError):
        async with session(tmp_path):
            pass


async def test_second_sign_in_reuses_the_registered_client(
    browser: httpx.AsyncClient, snipd: SnipdAccount
):
    for _ in range(2):
        query = await authorize(browser, snipd)
        response = await browser.get(
            "/login/callback", params={"code": "fixture-code", "state": query["state"]}
        )
        assert response.status_code == 200
    assert snipd.redirect_uris == [CALLBACK]


@pytest.mark.parametrize(
    ("callback", "detail"),
    [
        pytest.param({"error": "access_denied"}, "declined", id="declined"),
        pytest.param({"code": "x", "state": "forged"}, "expired", id="wrong-state"),
    ],
)
async def test_failed_sign_in_keeps_existing_credentials(
    browser: httpx.AsyncClient,
    snipd: SnipdAccount,
    imported: AsyncMock,
    tmp_path: Path,
    callback: dict[str, str],
    detail: str,
):
    storage = Credentials(tmp_path)
    await storage.set_tokens(OAuthToken(access_token="existing"))
    query = await authorize(browser, snipd)
    response = await browser.get(
        "/login/callback", params={"state": query["state"], **callback}
    )
    assert response.status_code == 409
    assert detail in response.json()["detail"]
    token = await storage.get_tokens()
    assert token is not None and token.access_token == "existing"
    imported.assert_not_awaited()


async def test_rejected_code_reports_failure(
    browser: httpx.AsyncClient, snipd: SnipdAccount, imported: AsyncMock
):
    query = await authorize(browser, snipd)
    snipd.revoked = True
    response = await browser.get(
        "/login/callback", params={"code": "fixture-code", "state": query["state"]}
    )
    assert response.status_code == 409
    assert "did not complete" in response.json()["detail"]
    imported.assert_not_awaited()


async def test_callback_without_a_sign_in(browser: httpx.AsyncClient):
    response = await browser.get(
        "/login/callback", params={"code": "fixture-code", "state": ""}
    )
    assert response.status_code == 409


async def test_sign_in_waits_for_a_running_sync(
    browser: httpx.AsyncClient, tmp_path: Path
):
    with FileLock(tmp_path / "snipd.lock"):
        response = await browser.get("/login")
    assert response.status_code == 409
    assert "sync may be running" in response.json()["detail"]


async def test_sign_in_is_only_offered_on_the_server_itself(
    browser: httpx.AsyncClient,
):
    response = await browser.get("/login", headers={"Host": "192.0.2.5:8765"})
    assert response.status_code == 409
    assert "127.0.0.1" in response.json()["detail"]


async def test_shutdown_abandons_an_open_sign_in(tmp_path: Path, snipd: SnipdAccount):
    app = create_app(Config(data_dir=tmp_path, refresh_minutes=0))
    transport = httpx.ASGITransport(app=app)
    async with (
        asyncio.timeout(4),
        running(app),
        httpx.AsyncClient(
            transport=transport, base_url="http://localhost:8765"
        ) as client,
    ):
        await authorize(client, snipd)
    with FileLock(tmp_path / "snipd.lock", timeout=0):
        assert not (tmp_path / "tokens.json").exists()
