import asyncio
import os
import sys
import tempfile
import time
import webbrowser
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx2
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

_REQUEST_LINE_TIMEOUT_SECONDS = 5
_LOGIN_TIMEOUT_SECONDS = 300
ENDPOINT = "https://mcp.snipd.com/mcp"
CALLBACK = "http://127.0.0.1:48917/callback"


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


class Login:
    def __init__(self, interactive: bool) -> None:
        self._interactive = interactive
        self._server: asyncio.Server | None = None
        self._result: asyncio.Future[AuthorizationCodeResult] = (
            asyncio.get_running_loop().create_future()
        )
        self._expected_state = ""

    async def open(self, url: str) -> None:
        if not self._interactive:
            raise ValueError("Sign in first with 'snipcast login'.")
        endpoint = httpx2.URL(url)
        authorize = endpoint.copy_set_param("scope", "snipd:read")
        self._expected_state = authorize.params["state"]
        self._server = await asyncio.start_server(
            self._receive, "127.0.0.1", urlsplit(CALLBACK).port
        )
        print(
            f"Sign in to Snipd in your browser:\n{authorize}",
            file=sys.stderr,
            flush=True,
        )
        await asyncio.to_thread(webbrowser.open, str(authorize))

    async def _receive(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        try:
            line = (
                (
                    await asyncio.wait_for(
                        reader.readline(), _REQUEST_LINE_TIMEOUT_SECONDS
                    )
                )
                .decode("ascii")
                .split()
            )
            path = urlsplit(line[1]) if len(line) == 3 and line[0] == "GET" else None
            query = parse_qs(path.query) if path else {}
            state = query.get("state", [""])[0]
            accepted = (
                path is not None
                and path.path == "/callback"
                and self._expected_state == state
                and not self._result.done()
            )
            if accepted and ("code" in query or "error" in query):
                if "error" in query:
                    self._result.set_exception(
                        ValueError("Snipd sign-in was declined.")
                    )
                else:
                    self._result.set_result(
                        AuthorizationCodeResult(
                            code=query["code"][0],
                            state=state,
                            iss=query.get("iss", [None])[0],
                        )
                    )
                status, message = "200 OK", "Return to Snipcast to continue."
            else:
                status, message = "400 Bad Request", "Invalid sign-in callback."
            writer.write(
                f"HTTP/1.1 {status}\r\nContent-Type: text/plain\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n{message}".encode()
            )
            await writer.drain()
        except (ValueError, OSError, TimeoutError):
            pass
        finally:
            writer.close()

    async def callback(self) -> AuthorizationCodeResult:
        return await asyncio.wait_for(self._result, _LOGIN_TIMEOUT_SECONDS)

    async def close(self) -> None:
        if self._server:
            self._server.close()
            await self._server.wait_closed()


@asynccontextmanager
async def session(
    directory: Path, *, interactive: bool = False
) -> AsyncGenerator[ClientSession]:
    storage = Credentials(directory)
    token = await storage.get_tokens()
    if not interactive and token is None:
        raise ValueError("Sign in first with 'snipcast login'.")
    login = Login(interactive)
    auth = OAuthClientProvider(
        ENDPOINT,
        OAuthClientMetadata(
            client_name="Snipcast",
            redirect_uris=[AnyUrl(CALLBACK)],
            scope="snipd:read",
            token_endpoint_auth_method="none",
        ),
        storage,
        login.open,
        login.callback,
    )
    if token:
        storage.restore_metadata(auth, token)
    try:
        async with (
            httpx2.AsyncClient(auth=auth, timeout=30) as http,
            streamable_http_client(ENDPOINT, http_client=http) as (read, write),
            ClientSession(read, write) as client,
        ):
            await client.initialize()
            storage.save_metadata(auth)
            yield client
    finally:
        await login.close()
