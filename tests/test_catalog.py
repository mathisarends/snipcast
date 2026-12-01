import sqlite3
from pathlib import Path

import httpx
import pytest
from pydantic import AnyHttpUrl

from snipcast.catalog import Catalog, Folder, Snapshot
from snipcast.config import Config
from snipcast.models import Episode, PlayedItem
from snipcast.sync import rss_snapshot


async def test_catalog_snapshots_positions_and_failed_refresh(tmp_path: Path):
    async def rss(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            text="""<rss><channel><title>Listening Room</title>
        <item><guid>ep</guid><title>Pilot</title><enclosure type="audio/mpeg"
        url="https://podcast.example/pilot.mp3"/></item></channel></rss>""",
        )

    config = Config(
        data_dir=tmp_path, feeds={"lr": AnyHttpUrl("https://podcast.example/rss")}
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(rss)) as http:
        snapshot = await rss_snapshot(http, config)
    catalog = Catalog(tmp_path)
    catalog.replace("rss", snapshot)
    key = next(iter(snapshot.episodes))
    catalog.save_positions([PlayedItem(objectId=key, positionMillis=75000)])
    catalog.save_positions([PlayedItem(objectId=key, positionMillis=12000)])
    catalog.replace("rss", snapshot)
    snipd = Snapshot()
    snipd.folder(Folder(id="queue", title="Queue"), "root")
    catalog.replace("snipd", snipd)
    assert [i.id for i in catalog.browse("root", 0, 5)[1]] == ["queue", "feeds"]
    snapshot.members["feeds"].append("missing")
    with pytest.raises(sqlite3.IntegrityError):
        catalog.replace("rss", snapshot)
    assert catalog.browse("feed:lr", 1, 1) == (1, [])
    item = Catalog(tmp_path).get(key)
    assert isinstance(item, Episode) and item.position_ms == 12000
