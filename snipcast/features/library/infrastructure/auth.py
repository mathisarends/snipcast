import asyncio
import os
import secrets
import tempfile
import time
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import NamedTuple

import httpx2
from filelock import FileLock
from mcp import ClientSession
from mcp.client.auth import AuthorizationCodeResult, OAuthClientProvider
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.auth import (
    OAuthClientInformationFull,
    OAuthClientMetadata,
    OAuthMetadata,
    OAuthToken,
)
from pydantic import AnyUrl, BaseModel

from snipcast.features.library.domain.errors import SignInError, SignInRequiredError

_LOGIN_TIMEOUT_SECONDS = 300
ENDPOINT = "https://mcp.snipd.com/mcp"


class StoredToken(OAuthToken):
    expires_at: float | None = None


class Credentials:
    def __init__(self, directory: Path) -> None:
        self.directory = directory

    def _read[T: BaseModel](self, filename: str, model: type[T]) -> T | None:
        try:
            return model.model_validate_json((self.directory / filename).read_bytes())
        except FileNotFoundError:
            return None

    def _save(self, filename: str, model: BaseModel) -> None:
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(dir=self.directory)
        path = Path(name)
        try:
            with os.fdopen(fd, "wb") as file:
                file.write(model.model_dump_json().encode())
            os.replace(path, self.directory / filename)
        finally:
            path.unlink(missing_ok=True)

    async def get_tokens(self) -> StoredToken | None:
        return self._read("tokens.json", StoredToken)

    async def set_tokens(self, tokens: OAuthToken) -> None:
        expiry = (
            time.time() + tokens.expires_in if tokens.expires_in is not None else None
        )
        stored = StoredToken(
            access_token=tokens.access_token,
            token_type=tokens.token_type,
            expires_in=tokens.expires_in,
            refresh_token=tokens.refresh_token,
            scope=tokens.scope,
            expires_at=expiry,
        )
        self._save("tokens.json", stored)

    def restore_metadata(
        self, provider: OAuthClientProvider, token: StoredToken
    ) -> None:
        metadata = self._read("issuer.json", OAuthMetadata)
        if metadata:
            provider.context.oauth_metadata = metadata
            provider.context.auth_server_url = str(metadata.issuer)
            provider.context.token_expiry_time = token.expires_at

    def save_metadata(self, provider: OAuthClientProvider) -> None:
        if provider.context.oauth_metadata:
            self._save("issuer.json", provider.context.oauth_metadata)

    async def get_client_info(self) -> OAuthClientInformationFull | None:
        return self._read("client.json", OAuthClientInformationFull)

    async def set_client_info(self, client_info: OAuthClientInformationFull) -> None:
        self._save("client.json", client_info)


class _NewCredentials(Credentials):
    def __init__(self, directory: Path, redirect_uri: str) -> None:
        super().__init__(directory)
        self._redirect_uri = AnyUrl(redirect_uri)
        self._client: OAuthClientInformationFull | None = None

    async def get_tokens(self) -> None:
        return None

    async def get_client_info(self) -> OAuthClientInformationFull | None:
        client = await super().get_client_info()
        if client and self._redirect_uri in (client.redirect_uris or []):
            return client
        return None

    async def set_client_info(self, client_info: OAuthClientInformationFull) -> None:
        self._client = client_info

    async def set_tokens(self, tokens: OAuthToken) -> None:
        if self._client:
            await super().set_client_info(self._client)
        await super().set_tokens(tokens)


class Login:
    def __init__(self, redirect_uri: str) -> None:
        loop = asyncio.get_running_loop()
        self.redirect_uri = redirect_uri
        self.url: asyncio.Future[str] = loop.create_future()
        self._result: asyncio.Future[AuthorizationCodeResult] = loop.create_future()
        self._state = ""

    async def open(self, url: str) -> None:
        endpoint = httpx2.URL(url)
        authorize = endpoint.copy_set_param("scope", "snipd:read")
        self._state = authorize.params["state"]
        self.url.set_result(str(authorize))

    async def callback(self) -> AuthorizationCodeResult:
        return await asyncio.wait_for(self._result, _LOGIN_TIMEOUT_SECONDS)

    def expects(self, state: str) -> bool:
        return self.url.done() and secrets.compare_digest(
            self._state.encode(), state.encode()
        )

    def receive(self, result: AuthorizationCodeResult) -> None:
        if not self._result.done():
            self._result.set_result(result)


class _SignedOut:
    def __init__(self) -> None:
        self.detected = False

    async def open(self, _url: str) -> None:
        self.detected = True
        raise SignInRequiredError

    async def callback(self) -> AuthorizationCodeResult:
        raise SignInRequiredError


class _Attempt(NamedTuple):
    login: Login
    task: asyncio.Task[None]


class SignIn:
    def __init__(self, directory: Path) -> None:
        self._directory = directory
        self._attempt: _Attempt | None = None

    async def start(self, redirect_uri: str) -> str:
        await self.cancel()
        login = Login(redirect_uri)
        task = asyncio.create_task(self._connect(login))
        self._attempt = _Attempt(login, task)
        await asyncio.wait({task, login.url}, return_when=asyncio.FIRST_COMPLETED)
        if not login.url.done():
            self._attempt = None
            raise SignInError(
                "Could not start the Snipd sign-in. A library sync may be running."
            ) from task.exception()
        return login.url.result()

    async def finish(self, state: str, code: str | None, issuer: str | None) -> None:
        attempt = self._attempt
        if attempt is None or not attempt.login.expects(state):
            raise SignInError("This sign-in has expired. Open /login again.")
        if code is None:
            await self.cancel()
            raise SignInError("Snipd sign-in was declined. Open /login to try again.")
        self._attempt = None
        attempt.login.receive(
            AuthorizationCodeResult(code=code, state=state, iss=issuer)
        )
        await asyncio.wait({attempt.task})
        if error := attempt.task.exception():
            raise SignInError(
                "Snipd did not complete the sign-in. Open /login to try again."
            ) from error

    async def cancel(self) -> None:
        if self._attempt:
            task = self._attempt.task
            self._attempt = None
            task.cancel()
            await asyncio.wait({task})

    async def _connect(self, login: Login) -> None:
        self._directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        with FileLock(self._directory / "snipd.lock", timeout=0):
            async with new_session(self._directory, login):
                pass


@asynccontextmanager
async def new_session(directory: Path, login: Login) -> AsyncGenerator[ClientSession]:
    storage = _NewCredentials(directory, login.redirect_uri)
    auth = OAuthClientProvider(
        ENDPOINT, _metadata(login.redirect_uri), storage, login.open, login.callback
    )
    async with _connect(auth, storage) as client:
        yield client


@asynccontextmanager
async def session(directory: Path) -> AsyncGenerator[ClientSession]:
    storage = Credentials(directory)
    token = await storage.get_tokens()
    client_info = await storage.get_client_info()
    if token is None or client_info is None or not client_info.redirect_uris:
        raise SignInRequiredError
    signed_out = _SignedOut()
    redirect_uri = str(client_info.redirect_uris[0])
    auth = OAuthClientProvider(
        ENDPOINT,
        _metadata(redirect_uri),
        storage,
        signed_out.open,
        signed_out.callback,
    )
    storage.restore_metadata(auth, token)
    try:
        async with _connect(auth, storage) as client:
            yield client
    except Exception as exc:
        if signed_out.detected:
            raise SignInRequiredError from exc
        raise


def _metadata(redirect_uri: str) -> OAuthClientMetadata:
    return OAuthClientMetadata(
        client_name="Snipcast",
        redirect_uris=[AnyUrl(redirect_uri)],
        scope="snipd:read",
        token_endpoint_auth_method="none",
    )


@asynccontextmanager
async def _connect(
    auth: OAuthClientProvider, storage: Credentials
) -> AsyncGenerator[ClientSession]:
    async with (
        httpx2.AsyncClient(auth=auth, timeout=30) as http,
        streamable_http_client(ENDPOINT, http_client=http) as (read, write),
        ClientSession(read, write) as client,
    ):
        await client.initialize()
        storage.save_metadata(auth)
        yield client
