import hashlib
import json
from base64 import urlsafe_b64encode
from contextlib import AsyncExitStack
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import urlopen

import httpx2
import pytest
from mcp.client.auth import OAuthClientProvider
from mcp.shared.auth import OAuthClientMetadata
from pydantic import AnyUrl

from snipcast import auth


async def test_pkce_login_and_later_unattended_refresh(
    tmp_path: Path, unused_tcp_port: int, monkeypatch: pytest.MonkeyPatch
):
    callback = f"http://127.0.0.1:{unused_tcp_port}/callback"
    monkeypatch.setattr(auth, "CALLBACK", callback)
    issuer = "https://issuer.example"
    resource = "https://library.example/mcp"
    prm = "https://library.example/.well-known/oauth-protected-resource/mcp"
    challenge = ""
    grants = []

    def browser(url: str) -> bool:
        nonlocal challenge
        query = parse_qs(urlsplit(url).query)
        assert query["scope"] == ["snipd:read"]
        assert query["code_challenge_method"] == ["S256"]
        challenge = query["code_challenge"][0]
        args = urlencode({"code": "fixture-code", "state": query["state"][0]})
        with urlopen(f"{callback}?{args}", timeout=3) as response:
            assert response.status == 200
        return True

    def endpoints(request: httpx2.Request) -> httpx2.Response:
        url = str(request.url)
        if url == resource:
            if request.headers.get("authorization") in {
                "Bearer first",
                "Bearer rotated",
            }:
                return httpx2.Response(200, json={})
            return httpx2.Response(
                401, headers={"WWW-Authenticate": f'Bearer resource_metadata="{prm}"'}
            )
        if url == prm:
            return httpx2.Response(
                200,
                json={
                    "resource": resource,
                    "authorization_servers": [issuer],
                    "scopes_supported": ["snipd:read", "snipd:write"],
                },
            )
        if url == issuer + "/.well-known/oauth-authorization-server":
            return httpx2.Response(
                200,
                json={
                    "issuer": issuer,
                    "authorization_endpoint": issuer + "/authorize",
                    "registration_endpoint": issuer + "/register",
                    "token_endpoint": issuer + "/token",
                    "response_types_supported": ["code"],
                    "code_challenge_methods_supported": ["S256"],
                },
            )
        if url == issuer + "/register":
            return httpx2.Response(
                201, json={**json.loads(request.content), "client_id": "test-client"}
            )
        assert url == issuer + "/token"
        data = parse_qs(request.content.decode())
        grant = data["grant_type"][0]
        grants.append(grant)
        if grant == "authorization_code":
            assert data["code"] == ["fixture-code"]
            digest = hashlib.sha256(data["code_verifier"][0].encode()).digest()
            assert urlsafe_b64encode(digest).decode().rstrip("=") == challenge
            token = "first"
        else:
            assert data["refresh_token"] == ["renew"]
            token = "rotated"
        return httpx2.Response(
            200,
            json={
                "access_token": token,
                "refresh_token": "renew",
                "token_type": "Bearer",
                "expires_in": 0 if grant == "authorization_code" else 3600,
            },
        )

    monkeypatch.setattr(auth.webbrowser, "open", browser)
    storage = auth.Credentials(tmp_path)
    metadata = OAuthClientMetadata(
        client_name="Snipcast",
        redirect_uris=[AnyUrl(callback)],
        scope="snipd:read",
        token_endpoint_auth_method="none",
    )
    for interactive in (True, False):
        login = auth.Login(interactive)
        provider = OAuthClientProvider(
            resource, metadata, storage, login.open, login.callback
        )
        if token := await storage.get_tokens():
            storage.restore_metadata(provider, token)
        async with AsyncExitStack() as stack:
            stack.push_async_callback(login.close)
            async with httpx2.AsyncClient(
                auth=provider, transport=httpx2.MockTransport(endpoints)
            ) as client:
                response = await client.post(resource)
                response.raise_for_status()
            storage.save_metadata(provider)
    assert grants == ["authorization_code", "refresh_token"]
