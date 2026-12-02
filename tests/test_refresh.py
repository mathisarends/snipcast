from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from filelock import FileLock, Timeout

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
    monkeypatch.setattr("snipcast.sync.refresh", refresh_library)
    with TestClient(create_app(Config(data_dir=tmp_path))) as client:
        assert client.get("/manifest").status_code == 200
    refresh_library.assert_not_awaited()
