import copy
import json
from collections.abc import AsyncGenerator, Iterable, Iterator
from contextlib import asynccontextmanager
from importlib.resources import files
from pathlib import Path
from typing import NamedTuple, Self

import aiosqlite
from pydantic import AnyHttpUrl, BaseModel, Field

from .models import Episode, PlaybackSession, PlayedItem


class UnknownItemError(KeyError):
    pass


class Folder(BaseModel):
    id: str
    title: str
    podcast: bool = False
    image: AnyHttpUrl | None = None
    summary: str = ""


type Item = Folder | Episode


class Snapshot(BaseModel):
    folders: dict[str, Folder] = Field(default_factory=dict)
    episodes: dict[str, Episode] = Field(default_factory=dict)
    members: dict[str, list[str]] = Field(default_factory=dict)

    def folder(self, folder: Folder, parent: str | None = None) -> None:
        self.folders[folder.id] = folder
        if parent is not None:
            self.members.setdefault(parent, []).append(folder.id)

    def tracks(self, parent: str, episodes: Iterable[Episode]) -> None:
        members = self.members.setdefault(parent, [])
        for episode in episodes:
            key = f"ep:{episode.id}"
            self.episodes.setdefault(key, episode)
            members.append(key)


class Catalog:
    def __init__(self, path: Path) -> None:
        self.path = path

    @classmethod
    async def open(cls, directory: Path) -> Self:
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        catalog = cls(directory / "catalog.sqlite3")
        async with catalog.connect() as db:
            schema = files("snipcast").joinpath("catalog.sql")
            await db.executescript(schema.read_text(encoding="utf-8"))
            columns = await db.execute_fetchall("PRAGMA table_info(output_episodes)")
            if not any(column["name"] == "session_id" for column in columns):
                await db.execute(
                    "ALTER TABLE output_episodes ADD COLUMN session_id TEXT"
                )
                await db.execute(
                    "UPDATE output_episodes SET session_id=lower(hex(randomblob(16)))"
                )
        return catalog

    @asynccontextmanager
    async def connect(self) -> AsyncGenerator[aiosqlite.Connection]:
        async with aiosqlite.connect(self.path, timeout=10) as db:
            db.row_factory = aiosqlite.Row
            await db.execute("PRAGMA foreign_keys=ON")
            yield db
            await db.commit()

    async def replace(self, source: str, snapshot: Snapshot) -> None:
        async with self.connect() as db:
            await db.execute("DELETE FROM members WHERE source=?", (source,))
            await db.executemany(
                "INSERT INTO items VALUES (?,?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload",
                (
                    (key, item.model_dump_json())
                    for key, item in (snapshot.folders | snapshot.episodes).items()
                ),
            )
            await db.executemany(
                "INSERT INTO members VALUES (?,?,?,?)",
                _member_rows(source, snapshot),
            )
            await db.execute("UPDATE revisions SET value=value+1")

    async def get(self, key: str) -> Item:
        if key == "root":
            return Folder(id="root", title="Snipcast")
        async with self.connect() as db:
            async with db.execute(
                "SELECT i.id, payload, offset_ms FROM items i LEFT JOIN progress USING(id) WHERE i.id=?",
                (key,),
            ) as cursor:
                row = await cursor.fetchone()
        if row is None:
            raise UnknownItemError(key)
        return _item(row)

    async def browse(
        self, parent: str, index: int, count: int
    ) -> tuple[int, list[Item]]:
        async with self.connect() as db:
            await db.execute("BEGIN")
            (count_row,) = await db.execute_fetchall(
                "SELECT count(*) FROM members WHERE parent=?", (parent,)
            )
            rows = await db.execute_fetchall(
                """
                SELECT i.id, i.payload, p.offset_ms FROM members m JOIN items i ON i.id=m.child
                LEFT JOIN progress p ON i.id=p.id WHERE parent=?
                ORDER BY source DESC, ordinal LIMIT ? OFFSET ?
            """,
                (parent, count, index),
            )
        return count_row[0], [_item(row) for row in rows]

    async def search(self, query: str, count: int) -> tuple[int, list[Item]]:
        words = json.dumps(query.casefold().split())
        async with self.connect() as db:
            await db.create_function("casefold", 1, str.casefold, deterministic=True)
            rows = await db.execute_fetchall(
                """
                WITH episodes AS (
                    SELECT i.id, i.payload, p.offset_ms, casefold(
                        json_extract(payload, '$.title') || ' ' ||
                        json_extract(payload, '$.show_title')) AS text
                    FROM items i LEFT JOIN progress p USING(id)
                    WHERE i.id LIKE 'ep:%' AND i.id IN (SELECT child FROM members))
                SELECT id, payload, offset_ms FROM episodes
                WHERE NOT EXISTS (
                    SELECT 1 FROM json_each(?) word WHERE instr(text, word.value) = 0)
                ORDER BY datetime(json_extract(payload, '$.released')) DESC, id
            """,
                (words,),
            )
        matches = [_item(row) for row in rows]
        return len(matches), matches[:count]

    async def save_positions(self, updates: Iterable[PlayedItem]) -> None:
        async with self.connect() as db:
            await db.execute("BEGIN IMMEDIATE")
            changed = False
            for report in updates:
                key = report.object_id
                if (
                    key is None
                    or not key.startswith("ep:")
                    or report.position_ms is None
                ):
                    continue
                async with db.execute(
                    "SELECT 1 FROM items WHERE id=?", (key,)
                ) as cursor:
                    if await cursor.fetchone() is None:
                        continue
                if report.report_id and report.elapsed_ms is not None:
                    async with db.execute(
                        """
                        INSERT INTO playbacks(episode,report,elapsed_ms) VALUES (?,?,?)
                        ON CONFLICT(episode,report) DO UPDATE SET elapsed_ms=excluded.elapsed_ms
                        WHERE excluded.elapsed_ms > elapsed_ms AND sequence=(
                            SELECT MAX(sequence) FROM playbacks WHERE episode=excluded.episode)
                    """,
                        (key, report.report_id, report.elapsed_ms),
                    ) as cursor:
                        if not cursor.rowcount:
                            continue
                async with db.execute(
                    """
                    INSERT INTO progress VALUES (?,?) ON CONFLICT(id) DO UPDATE SET offset_ms=excluded.offset_ms
                    WHERE offset_ms != excluded.offset_ms
                """,
                    (key, report.position_ms),
                ) as cursor:
                    changed |= bool(cursor.rowcount)
            if changed:
                await db.execute("UPDATE revisions SET value=value+1")

    async def set_output_episode(self, output: str, episode_id: str) -> None:
        async with self.connect() as db:
            await db.execute(
                "INSERT OR REPLACE INTO output_episodes(output,episode,session_id) "
                "VALUES (?,?,lower(hex(randomblob(16))))",
                (output, episode_id),
            )

    async def move_session(self, session: PlaybackSession, output: str) -> None:
        async with self.connect() as db:
            await db.execute(
                "UPDATE OR REPLACE output_episodes SET output=? WHERE session_id=?",
                (output, session.id),
            )

    async def sessions(self) -> list[PlaybackSession]:
        async with self.connect() as db:
            rows = await db.execute_fetchall(
                "SELECT session_id, output, payload FROM output_episodes "
                "JOIN items ON items.id=episode ORDER BY output"
            )
        return [
            PlaybackSession(key, output, Episode.model_validate_json(payload))
            for key, output, payload in rows
        ]

    async def revision(self) -> str:
        async with self.connect() as db:
            (row,) = await db.execute_fetchall("SELECT value FROM revisions")
            return str(row[0])


def _item(row: aiosqlite.Row) -> Item:
    key, payload, offset = row
    if key.startswith("ep:"):
        episode = Episode.model_validate_json(payload)
        return episode if offset is None else copy.replace(episode, position_ms=offset)
    return Folder.model_validate_json(payload)


class _MemberRow(NamedTuple):
    source: str
    parent: str
    ordinal: int
    child: str


def _member_rows(source: str, snapshot: Snapshot) -> Iterator[_MemberRow]:
    for parent, children in snapshot.members.items():
        for ordinal, child in enumerate(dict.fromkeys(children)):
            yield _MemberRow(source, parent, ordinal, child)
