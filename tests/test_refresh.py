import asyncio
import functools
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi.testclient import TestClient
from fastapi_canon.testing import running
from filelock import FileLock
from mcp import Client, ClientSession
from mcp.server.mcpserver import MCPServer
from mcp.shared.auth import OAuthToken
from pydantic import AnyHttpUrl
from structlog.testing import capture_logs

from snipcast.config import Config
from snipcast.features.library.application.service import LibrarySync
from snipcast.features.library.domain import Episode
from snipcast.features.library.domain.errors import SignInRequiredError, SyncError
from snipcast.features.library.infrastructure import sources
from snipcast.features.library.infrastructure.auth import Credentials
from snipcast.features.library.infrastructure.sources import Sources
from snipcast.server import create_app
from snipcast.storage.catalog import Catalog

FEED = "https://lab.example/feed"


async def sync_library(catalog: Catalog, config: Config) -> list[Episode]:
    return await LibrarySync(catalog, config, Sources(config)).sync_library()


async def test_concurrent_sync_preserves_existing_snapshot(tmp_path: Path):
    catalog = await Catalog.open(tmp_path)
    config = Config(data_dir=tmp_path, feeds={"lab": AnyHttpUrl(FEED)})
    with FileLock(tmp_path / "snipd.lock"):
        with pytest.raises(SyncError, match="still running"):
            await sync_library(catalog, config)
    assert await catalog.revision() == "0"


def test_service_without_credentials_browses_offline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    refresh_library = AsyncMock()
    monkeypatch.setattr(LibrarySync, "sync_library", refresh_library)
    with TestClient(create_app(Config(data_dir=tmp_path))) as client:
        assert client.get("/manifest").status_code == 200
    refresh_library.assert_not_awaited()


async def test_server_refreshes_at_startup_and_cancels_at_shutdown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    await Credentials(tmp_path).set_tokens(OAuthToken(access_token="token"))
    started, cancelled = asyncio.Event(), asyncio.Event()

    async def refresh_until_cancelled(self: LibrarySync) -> None:
        started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            cancelled.set()
            raise

    monkeypatch.setattr(LibrarySync, "sync_library", refresh_until_cancelled)
    async with (
        asyncio.timeout(4),
        running(create_app(Config(data_dir=tmp_path))),
    ):
        await started.wait()
    assert cancelled.is_set()


async def test_server_without_refresh_interval_never_refreshes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    await Credentials(tmp_path).set_tokens(OAuthToken(access_token="token"))
    refresh_library = AsyncMock()
    monkeypatch.setattr(LibrarySync, "sync_library", refresh_library)
    app = create_app(Config(data_dir=tmp_path, refresh_minutes=0))
    async with running(app) as services:
        catalog = await services.get(Catalog)
        assert await catalog.revision() == "0"
    refresh_library.assert_not_awaited()


@pytest.fixture
def feeds(monkeypatch: pytest.MonkeyPatch) -> dict[str, httpx.Response]:
    responses = {
        FEED: httpx.Response(
            200,
            text="""<rss><channel><title>The Lab</title>
            <item><guid>one</guid><title>Pilot</title><enclosure type="audio/mpeg"
            url="https://lab.example/pilot.mp3"/></item></channel></rss>""",
        )
    }
    transport = httpx.MockTransport(lambda request: responses[str(request.url)])
    client = functools.partial(httpx.AsyncClient, transport=transport)
    monkeypatch.setattr(sources.httpx, "AsyncClient", client)
    return responses


async def test_feeds_are_imported_without_an_account(
    tmp_path: Path, feeds: dict[str, httpx.Response]
):
    catalog = await Catalog.open(tmp_path)
    config = Config(data_dir=tmp_path, feeds={"lab": AnyHttpUrl(FEED)})
    with capture_logs() as logs:
        (episode,) = await sync_library(catalog, config)
    assert episode.title == "Pilot"
    _, (show,) = await catalog.browse("feeds", 0, 5)
    assert show.id == "feed:lab"
    assert {
        "event": "library.sync.completed",
        "episodes": 1,
        "log_level": "info",
    } in logs


async def test_failed_background_refresh_logs_error_type(tmp_path: Path):
    config = Config(data_dir=tmp_path, feeds={"lab": AnyHttpUrl(FEED)})
    catalog = await Catalog.open(tmp_path)
    with FileLock(tmp_path / "snipd.lock"), capture_logs() as logs:
        await LibrarySync(catalog, config, Sources(config)).try_refresh()
    assert logs == [
        {
            "event": "library.sync.failed",
            "error_type": "SyncError",
            "log_level": "warning",
        }
    ]


async def test_only_unmapped_feeds_are_listed_beside_the_snipd_library(
    tmp_path: Path, feeds: dict[str, httpx.Response], monkeypatch: pytest.MonkeyPatch
):
    server = MCPServer("Snipd")

    @server.tool()
    def followed_shows_list() -> dict:
        return {"data": {"shows": [{"show_id": "mapped", "title": "Mapped"}]}}

    @server.tool(name="queue_list")
    @server.tool(name="favorite_episodes_list")
    @server.tool(name="shows_episodes")
    def no_episodes() -> dict:
        return {"data": {"episodes": []}}

    @asynccontextmanager
    async def account(directory: Path) -> AsyncGenerator[ClientSession]:
        async with Client(server) as client:
            yield client.session

    monkeypatch.setattr(sources, "session", account)
    await Credentials(tmp_path).set_tokens(OAuthToken(access_token="token"))
    catalog = await Catalog.open(tmp_path)
    urls = {"mapped": AnyHttpUrl(FEED), "lab": AnyHttpUrl(FEED)}
    await sync_library(catalog, Config(data_dir=tmp_path, feeds=urls))
    _, listed = await catalog.browse("feeds", 0, 5)
    assert [show.id for show in listed] == ["feed:lab"]
    _, followed = await catalog.browse("shows", 0, 5)
    assert [show.id for show in followed] == ["show:mapped"]


async def test_failed_feed_names_the_host_and_keeps_the_library(
    tmp_path: Path, feeds: dict[str, httpx.Response]
):
    catalog = await Catalog.open(tmp_path)
    config = Config(data_dir=tmp_path, feeds={"lab": AnyHttpUrl(FEED)})
    await sync_library(catalog, config)
    feeds[FEED] = httpx.Response(404)
    with pytest.raises(SyncError, match=r"lab\.example returned HTTP 404"):
        await sync_library(catalog, config)
    total, _ = await catalog.browse("feed:lab", 0, 5)
    assert total == 1


async def test_sync_without_account_or_feeds_asks_for_sign_in(tmp_path: Path):
    catalog = await Catalog.open(tmp_path)
    with pytest.raises(SignInRequiredError):
        await sync_library(catalog, Config(data_dir=tmp_path))
