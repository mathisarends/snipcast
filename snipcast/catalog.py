import sqlite3
from collections.abc import Generator, Iterable
from contextlib import closing, contextmanager
from pathlib import Path

from pydantic import AnyHttpUrl, BaseModel, Field

from .models import Episode, PlayedItem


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
    def __init__(self, directory: Path) -> None:
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.path = directory / "catalog.sqlite3"
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS items (id TEXT PRIMARY KEY, payload TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS members (
                    source TEXT NOT NULL, parent TEXT NOT NULL, ordinal INTEGER NOT NULL,
                    child TEXT NOT NULL REFERENCES items(id), PRIMARY KEY(source, parent, ordinal)
                );
                CREATE TABLE IF NOT EXISTS progress (
                    id TEXT PRIMARY KEY REFERENCES items(id), offset_ms INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS playbacks (
                    sequence INTEGER PRIMARY KEY, episode TEXT NOT NULL REFERENCES items(id),
                    report TEXT NOT NULL, elapsed_ms INTEGER NOT NULL, UNIQUE(episode, report)
                );
                CREATE TABLE IF NOT EXISTS revisions (id INTEGER PRIMARY KEY CHECK(id=1), value INTEGER NOT NULL);
                INSERT OR IGNORE INTO revisions VALUES (1, 0);
            """)

    @contextmanager
    def connect(self) -> Generator[sqlite3.Connection]:
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            db.execute("PRAGMA foreign_keys=ON")
            yield db

    def replace(self, source: str, snapshot: Snapshot) -> None:
        with self.connect() as db:
            db.execute("DELETE FROM members WHERE source=?", (source,))
            db.executemany(
                "INSERT INTO items VALUES (?,?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload",
                (
                    (key, item.model_dump_json())
                    for key, item in (snapshot.folders | snapshot.episodes).items()
                ),
            )
            db.executemany(
                "INSERT INTO members VALUES (?,?,?,?)",
                (
                    (source, parent, n, child)
                    for parent, children in snapshot.members.items()
                    for n, child in enumerate(dict.fromkeys(children))
                ),
            )
            db.execute("UPDATE revisions SET value=value+1")

    @staticmethod
    def _item(row: tuple[str, str, int | None]) -> Item:
        key, payload, offset = row
        if key.startswith("ep:"):
            episode = Episode.model_validate_json(payload)
            return (
                episode
                if offset is None
                else episode.model_copy(update={"position_ms": offset})
            )
        return Folder.model_validate_json(payload)

    def get(self, key: str) -> Item:
        if key == "root":
            return Folder(id="root", title="Snipcast")
        with self.connect() as db:
            row = db.execute(
                "SELECT i.id, payload, offset_ms FROM items i LEFT JOIN progress USING(id) WHERE i.id=?",
                (key,),
            ).fetchone()
        if row is None:
            raise KeyError(key)
        return self._item(row)

    def browse(self, parent: str, index: int, count: int) -> tuple[int, list[Item]]:
        with self.connect() as db:
            db.execute("BEGIN")
            total = db.execute(
                "SELECT count(*) FROM members WHERE parent=?", (parent,)
            ).fetchone()[0]
            rows = db.execute(
                """
                SELECT i.id, i.payload, p.offset_ms FROM members m JOIN items i ON i.id=m.child
                LEFT JOIN progress p ON i.id=p.id WHERE parent=?
                ORDER BY source DESC, ordinal LIMIT ? OFFSET ?
            """,
                (parent, count, index),
            ).fetchall()
        return total, [self._item(row) for row in rows]

    def save_positions(self, updates: Iterable[PlayedItem]) -> None:
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            changed = False
            for report in updates:
                key = report.object_id
                if (
                    key is None
                    or not key.startswith("ep:")
                    or report.position_ms is None
                ):
                    continue
                if not db.execute("SELECT 1 FROM items WHERE id=?", (key,)).fetchone():
                    continue
                if report.report_id and report.elapsed_ms is not None:
                    accepted = db.execute(
                        """
                        INSERT INTO playbacks(episode,report,elapsed_ms) VALUES (?,?,?)
                        ON CONFLICT(episode,report) DO UPDATE SET elapsed_ms=excluded.elapsed_ms
                        WHERE excluded.elapsed_ms > elapsed_ms AND sequence=(
                            SELECT MAX(sequence) FROM playbacks WHERE episode=excluded.episode)
                    """,
                        (key, report.report_id, report.elapsed_ms),
                    ).rowcount
                    if not accepted:
                        continue
                updated = db.execute(
                    """
                    INSERT INTO progress VALUES (?,?) ON CONFLICT(id) DO UPDATE SET offset_ms=excluded.offset_ms
                    WHERE offset_ms != excluded.offset_ms
                """,
                    (key, report.position_ms),
                )
                changed |= bool(updated.rowcount)
            if changed:
                db.execute("UPDATE revisions SET value=value+1")

    def revision(self) -> str:
        with self.connect() as db:
            return str(db.execute("SELECT value FROM revisions").fetchone()[0])
