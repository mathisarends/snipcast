from fastapi_canon import Background, Inject

from snipcast.config import Config
from snipcast.features.library.application.service import LibrarySync

background = Background()


def _refresh_seconds(config: Inject[Config]) -> int | None:
    return config.refresh_minutes * 60 if config.refresh_minutes else None


@background.every(seconds=_refresh_seconds)
async def refresh_library(sync: Inject[LibrarySync]) -> None:
    await sync.try_refresh()
