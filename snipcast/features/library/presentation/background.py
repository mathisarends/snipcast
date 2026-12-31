from fastapi_canon import Background, Inject

from ....catalog import Catalog
from ....config import Config
from ....sync import try_refresh

background = Background()


def _refresh_seconds(config: Inject[Config]) -> int | None:
    return config.refresh_minutes * 60 if config.refresh_minutes else None


@background.every(seconds=_refresh_seconds)
async def refresh_library(catalog: Inject[Catalog], config: Inject[Config]) -> None:
    await try_refresh(catalog, config)
