import asyncio
import copy
import logging
from collections import defaultdict
from time import monotonic
from xml.etree.ElementTree import ParseError

import httpx
import httpx2
from filelock import FileLock, Timeout
from mcp import MCPError
from pydantic import AnyHttpUrl, BaseModel

from .auth import Credentials, session
from .catalog import Catalog, Folder, Snapshot
from .config import Config
from .feeds import fetch_feed, match_episode
from .models import Episode, Show, SignInRequiredError, SyncError
from .snipd import Snipd

logger = logging.getLogger(__name__)

_SYNC_FAILURES = (
    ValueError,
    OSError,
    ParseError,
    httpx.HTTPError,
    httpx2.HTTPError,
    MCPError,
    ExceptionGroup,
)

_LOOKUP_INTERVAL_SECONDS = 3.1


class DirectoryShow(BaseModel):
    collectionName: str = ""
    feedUrl: AnyHttpUrl | None = None


class SearchResults(BaseModel):
    results: list[DirectoryShow]


class FeedDirectory:
    def __init__(self, http: httpx.AsyncClient) -> None:
        self._http = http
        self._next_lookup = 0.0

    async def lookup(self, title: str) -> AnyHttpUrl | None:
        await asyncio.sleep(max(0, self._next_lookup - monotonic()))
        self._next_lookup = monotonic() + _LOOKUP_INTERVAL_SECONDS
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


async def try_refresh(catalog: Catalog, config: Config) -> None:
    try:
        if config.feeds or await Credentials(config.data_dir).get_tokens():
            await sync_library(catalog, config)
    except SignInRequiredError:
        logger.warning("The Snipd sign-in has expired. Open /login to renew it.")
    except SyncError as exc:
        logger.warning("Library sync failed: %s", exc)
    except Exception as exc:
        logger.warning("Library sync failed (%s).", type(exc).__name__)


async def sync_library(catalog: Catalog, config: Config) -> list[Episode]:
    try:
        return await _refresh(catalog, config)
    except Timeout:
        raise SyncError("Another sync or sign-in is still running.") from None
    except _SYNC_FAILURES as exc:
        raise SyncError(_describe(exc)) from exc


def _describe(exc: Exception) -> str:
    match exc:
        case ExceptionGroup():
            return "; ".join(dict.fromkeys(_describe(e) for e in exc.exceptions))
        case httpx.HTTPStatusError():
            return f"{exc.request.url.host} returned HTTP {exc.response.status_code}."
        case _:
            return str(exc) or type(exc).__name__


async def _refresh(catalog: Catalog, config: Config) -> list[Episode]:
    signed_in = await Credentials(config.data_dir).get_tokens() is not None
    if not signed_in and not config.feeds:
        raise SignInRequiredError
    library, feeds = Snapshot(), Snapshot()
    with FileLock(config.data_dir / "snipd.lock", timeout=0):
        async with httpx.AsyncClient(
            timeout=30, headers={"User-Agent": "Snipcast/0.1 (podcast RSS reader)"}
        ) as http:
            if signed_in:
                async with session(config.data_dir) as client:
                    snipd = await Snipd.connect(client)
                    library = await snipd_snapshot(snipd, http, config)
                await catalog.replace("snipd", library)
            unmapped = {
                show_id: url
                for show_id, url in config.feeds.items()
                if f"show:{show_id}" not in library.folders
            }
            if unmapped:
                standalone = copy.replace(config, feeds=unmapped)
                feeds = await rss_snapshot(http, standalone)
            await catalog.replace("rss", feeds)
    return [*library.episodes.values(), *feeds.episodes.values()]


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
                "shows_episodes", show=show, maximum=config.episodes_per_show
            )
            if show.id in followed
            else by_show[show.id]
        )
        folder_id = f"show:{show.id}"
        snapshot.tracks(folder_id, episodes)
        url = config.feeds.get(show.id) or show.feed_url
        if url is None and config.discover_feeds:
            url = await directory.lookup(show.title)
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
