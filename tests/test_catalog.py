import sqlite3
from pathlib import Path

import httpx
import pytest
from pydantic import AnyHttpUrl

from snipcast.catalog import Catalog, Folder, Snapshot
from snipcast.config import Config
from snipcast.models import Episode, PlayedItem
from snipcast.sync import rss_snapshot


async def test_existing_outputs_keep_their_session_after_upgrade(tmp_path: Path):
    catalog = await Catalog.open(tmp_path)
    episode = Episode(id="pilot", show_id="lab", show_title="Lab", title="Pilot")
    snapshot = Snapshot()
    snapshot.tracks("queue", [episode])
    await catalog.replace("snipd", snapshot)
    async with catalog.connect() as db:
        await db.execute("ALTER TABLE output_episodes DROP COLUMN session_id")
        await db.execute(
            "INSERT INTO output_episodes VALUES ('sonos:192.0.2.1','ep:pilot')"
        )
    upgraded = await Catalog.open(tmp_path)
    (session,) = await upgraded.sessions()
    assert session.id and session.episode.id == "pilot"
    reopened = await Catalog.open(tmp_path)
    assert await reopened.sessions() == [session]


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
    catalog = await Catalog.open(tmp_path)
    await catalog.replace("rss", snapshot)
    key = next(iter(snapshot.episodes))
    await catalog.save_positions([PlayedItem(objectId=key, positionMillis=75000)])
    await catalog.save_positions([PlayedItem(objectId=key, positionMillis=12000)])
    await catalog.replace("rss", snapshot)
    snipd = Snapshot()
    snipd.folder(Folder(id="queue", title="Queue"), "root")
    await catalog.replace("snipd", snipd)
    _, roots = await catalog.browse("root", 0, 5)
    assert [i.id for i in roots] == ["queue", "feeds"]
    snapshot.members["feeds"].append("missing")
    with pytest.raises(sqlite3.IntegrityError):
        await catalog.replace("rss", snapshot)
    assert await catalog.browse("feed:lr", 1, 1) == (1, [])
    reopened = await Catalog.open(tmp_path)
    item = await reopened.get(key)
    assert isinstance(item, Episode) and item.position_ms == 12000
