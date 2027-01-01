import sqlite3
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from pydantic import AnyHttpUrl

from snipcast.config import Config
from snipcast.features.library.domain import Episode, Folder, Snapshot
from snipcast.features.library.infrastructure.sources import SourceSnapshots
from snipcast.features.playback.domain import PlayedItem
from snipcast.storage.catalog import Catalog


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


@pytest.fixture
async def library(tmp_path: Path) -> Catalog:
    rows = [
        ("old", "Über Schlaf", "Gesund", 2024),
        ("new", "Schlaf und Sport", "Gesund", 2026),
        ("percent", "100% Fokus", "Arbeit", 2025),
    ]
    episodes = [
        Episode(
            id=key,
            title=title,
            show_id=show,
            show_title=show,
            released=datetime(year, 1, 1, tzinfo=UTC),
        )
        for key, title, show, year in rows
    ]
    snapshot = Snapshot()
    snapshot.tracks("queue", episodes)
    catalog = await Catalog.open(tmp_path)
    await catalog.replace("snipd", snapshot)
    return catalog


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        pytest.param("schlaf", ["new", "old"], id="newest-first"),
        pytest.param("SCHLAF gesund ÜBER", ["old"], id="every-word-in-title-or-show"),
        pytest.param("%", ["percent"], id="wildcard-is-literal"),
        pytest.param("schlaf arbeit", [], id="no-match"),
    ],
)
async def test_search(library: Catalog, query: str, expected: list[str]):
    total, items = await library.search(query, 10)
    assert total == len(expected)
    assert [item.id for item in items] == expected


async def test_search_limits_items_but_counts_every_match(library: Catalog):
    total, items = await library.search("schlaf", 1)
    assert total == 2
    assert [item.id for item in items] == ["new"]


async def test_search_reports_progress_and_skips_removed_episodes(library: Catalog):
    await library.save_positions([PlayedItem(objectId="ep:old", positionMillis=9000)])
    _, (episode,) = await library.search("über", 10)
    assert isinstance(episode, Episode) and episode.resume_ms == 9000
    await library.replace("snipd", Snapshot())
    assert await library.search("schlaf", 10) == (0, [])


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
        snapshot = await SourceSnapshots(config, http).rss(config)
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
