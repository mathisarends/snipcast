import asyncio
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from fastapi_canon.testing import running
from filelock import FileLock, Timeout
from mcp.shared.auth import OAuthToken

from snipcast import sync
from snipcast.auth import Credentials
from snipcast.catalog import Catalog
from snipcast.config import Config
from snipcast.server import create_app
from snipcast.sync import refresh


async def test_concurrent_sync_preserves_existing_snapshot(tmp_path: Path):
    catalog = await Catalog.open(tmp_path)
    with FileLock(tmp_path / "snipd.lock"):
        with pytest.raises(Timeout):
            await refresh(catalog, Config(data_dir=tmp_path))
    assert await catalog.revision() == "0"


def test_service_without_credentials_browses_offline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    refresh_library = AsyncMock()
    monkeypatch.setattr(sync, "refresh", refresh_library)
    with TestClient(create_app(Config(data_dir=tmp_path))) as client:
        assert client.get("/manifest").status_code == 200
    refresh_library.assert_not_awaited()


async def test_server_refreshes_at_startup_and_cancels_at_shutdown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    await Credentials(tmp_path).set_tokens(OAuthToken(access_token="token"))
    started, cancelled = asyncio.Event(), asyncio.Event()

    async def refresh_until_cancelled(catalog: Catalog, config: Config) -> None:
        started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            cancelled.set()
            raise

    monkeypatch.setattr(sync, "refresh", refresh_until_cancelled)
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
    monkeypatch.setattr(sync, "refresh", refresh_library)
    app = create_app(Config(data_dir=tmp_path, refresh_minutes=0))
    async with running(app) as services:
        catalog = await services.get(Catalog)
        assert await catalog.revision() == "0"
    refresh_library.assert_not_awaited()
