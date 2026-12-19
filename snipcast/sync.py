import asyncio
import logging
from collections import defaultdict
from time import monotonic

import httpx
from filelock import FileLock, Timeout
from pydantic import AnyHttpUrl, BaseModel

from .auth import Credentials, session
from .catalog import Catalog, Folder, Snapshot
from .config import Config
from .feeds import fetch_feed, match_episode
from .models import Episode, Show
from .snipd import Snipd

logger = logging.getLogger(__name__)


class DirectoryShow(BaseModel):
    collectionName: str = ""
    feedUrl: AnyHttpUrl | None = None


class SearchResults(BaseModel):
    results: list[DirectoryShow]


class FeedDirectory:
    def __init__(self, http: httpx.AsyncClient) -> None:
        self._http = http
        self._next_lookup = 0.0

    async def find(self, title: str) -> AnyHttpUrl | None:
        await asyncio.sleep(max(0, self._next_lookup - monotonic()))
        self._next_lookup = monotonic() + 3.1
        response = await self._http.get(
            "https://itunes.apple.com/search",
            params={
                "term": title,
                "media": "podcast",
                "entity": "podcast",
                "country": "US",
                "limit": 25,
            },
        )
        response.raise_for_status()
        results = SearchResults.model_validate_json(response.content)
        urls = {
            r.feedUrl
            for r in results.results
            if r.feedUrl
            and r.collectionName.casefold().strip() == title.casefold().strip()
        }
        return urls.pop() if len(urls) == 1 else None


async def snipd_snapshot(
    api: Snipd, http: httpx.AsyncClient, config: Config
) -> Snapshot:
    snapshot = Snapshot()
    shows = {s.id: s for s in await api.shows()}
    followed = set(shows)
    by_show: defaultdict[str, list[Episode]] = defaultdict(list)
    for folder_id, title, tool in (
        ("queue", "Queue", "queue_list"),
        ("favorites", "Favorites", "favorite_episodes_list"),
    ):
        snapshot.folder(Folder(id=folder_id, title=title), "root")
        rows = await api.episodes(tool)
        snapshot.tracks(folder_id, rows)
        for row in rows:
            shows.setdefault(row.show_id, Show(id=row.show_id, title=row.show_title))
            by_show[row.show_id].append(row)

    snapshot.folder(Folder(id="shows", title="Followed podcasts"), "root")
    directory = FeedDirectory(http)
    for show in shows.values():
        episodes = (
            await api.episodes(
                "shows_episodes", show_id=show.id, maximum=config.episodes_per_show
            )
            if show.id in followed
            else by_show[show.id]
        )
        folder_id = f"show:{show.id}"
        snapshot.tracks(folder_id, episodes)
        url = config.feeds.get(show.id) or show.feed_url
        if url is None and config.discover_feeds:
            url = await directory.find(show.title)
        feed: list[Episode] = []
        artwork = show.image
        summary = show.summary
        if url is not None:
            feed_show, feed = await fetch_feed(http, show.id, url)
            artwork = artwork or feed_show.image
            summary = summary or feed_show.summary
        for row in [*episodes, *by_show[show.id]]:
            key = f"ep:{row.id}"
            snapshot.episodes[key] = match_episode(snapshot.episodes[key], feed)
        snapshot.folder(
            Folder(
                id=folder_id,
                title=show.title,
                podcast=True,
                image=artwork,
                summary=summary,
            ),
            "shows" if show.id in followed else None,
        )
    return snapshot


async def rss_snapshot(http: httpx.AsyncClient, config: Config) -> Snapshot:
    if not config.feeds:
        raise ValueError(
            "Add at least one podcast RSS URL under [feeds] in snipcast.toml."
        )
    snapshot = Snapshot()
    snapshot.folder(Folder(id="feeds", title="RSS podcasts"), "root")
    for show_id, url in config.feeds.items():
        show, episodes = await fetch_feed(http, show_id, url)
        folder = Folder(
            id=f"feed:{show.id}",
            title=show.title,
            podcast=True,
            image=show.image,
            summary=show.summary,
        )
        snapshot.folder(folder, "feeds")
        snapshot.tracks(folder.id, episodes[: config.episodes_per_show])
    return snapshot


async def refresh(
    catalog: Catalog, config: Config, *, rss_only: bool = False
) -> Snapshot:
    source = "rss" if rss_only else "snipd"
    with FileLock(config.data_dir / f"{source}.lock", timeout=0):
        async with httpx.AsyncClient(
            timeout=30, headers={"User-Agent": "Snipcast/0.1 (podcast RSS reader)"}
        ) as http:
            if rss_only:
                snapshot = await rss_snapshot(http, config)
            else:
                async with session(config.data_dir) as client:
                    snapshot = await snipd_snapshot(
                        await Snipd.connect(client), http, config
                    )
        await catalog.replace(source, snapshot)
        return snapshot


async def refresh_periodically(catalog: Catalog, config: Config) -> None:
    while True:
        try:
            if await Credentials(config.data_dir).get_tokens():
                await refresh(catalog, config)
        except Timeout:
            logger.info("A library refresh is already running")
        except Exception as exc:
            logger.warning(
                "Snipd refresh failed (%s). Run 'snipcast sync' for details.",
                type(exc).__name__,
            )
        await asyncio.sleep(config.refresh_minutes * 60)
