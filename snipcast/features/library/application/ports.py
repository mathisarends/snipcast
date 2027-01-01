from contextlib import AbstractAsyncContextManager
from typing import Protocol

from snipcast.config import Config
from snipcast.features.library.domain import Snapshot


class SignInFlow(Protocol):
    async def start(self, redirect_uri: str) -> str: ...
    async def finish(
        self, state: str, code: str | None, issuer: str | None
    ) -> None: ...


class Snapshots(Protocol):
    async def snipd(self) -> Snapshot: ...
    async def rss(self, config: Config) -> Snapshot: ...


class LibrarySources(Protocol):
    async def signed_in(self) -> bool: ...
    def open(self) -> AbstractAsyncContextManager[Snapshots]: ...
