import copy
import logging

from filelock import FileLock, Timeout

from snipcast.config import Config
from snipcast.features.library.domain import Episode, Snapshot
from snipcast.features.library.domain.errors import SignInRequiredError, SyncError
from snipcast.storage.catalog import Catalog

from .ports import LibrarySources

logger = logging.getLogger(__name__)


class LibrarySync:
    def __init__(
        self, catalog: Catalog, config: Config, sources: LibrarySources
    ) -> None:
        self._catalog = catalog
        self._config = config
        self._sources = sources

    async def try_refresh(self) -> None:
        try:
            if self._config.feeds or await self._sources.signed_in():
                await self.sync_library()
        except SignInRequiredError:
            logger.warning("The Snipd sign-in has expired. Open /login to renew it.")
        except SyncError as exc:
            logger.warning("Library sync failed: %s", exc)
        except Exception as exc:
            logger.warning("Library sync failed (%s).", type(exc).__name__)

    async def sync_library(self) -> list[Episode]:
        try:
            return await self._refresh()
        except Timeout:
            raise SyncError("Another sync or sign-in is still running.") from None
        except (ValueError, OSError) as exc:
            raise SyncError(str(exc)) from exc

    async def _refresh(self) -> list[Episode]:
        config = self._config
        signed_in = await self._sources.signed_in()
        if not signed_in and not config.feeds:
            raise SignInRequiredError
        library, feeds = Snapshot(), Snapshot()
        with FileLock(config.data_dir / "snipd.lock", timeout=0):
            async with self._sources.open() as sources:
                if signed_in:
                    library = await sources.snipd()
                    await self._catalog.replace("snipd", library)
                unmapped = {
                    show_id: url
                    for show_id, url in config.feeds.items()
                    if f"show:{show_id}" not in library.folders
                }
                if unmapped:
                    standalone = copy.replace(config, feeds=unmapped)
                    feeds = await sources.rss(standalone)
                await self._catalog.replace("rss", feeds)
        return [*library.episodes.values(), *feeds.episodes.values()]
