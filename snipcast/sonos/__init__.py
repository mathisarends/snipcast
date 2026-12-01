from functools import partial

from fastapi_canon import Feature

from ..catalog import Catalog
from ..config import Config
from .lifespan import lifespan
from .router import create_router


def sonos_feature(config: Config) -> Feature:
    catalog = Catalog(config.data_dir)
    return Feature(
        name="sonos",
        routers=[create_router(catalog, config)],
        lifespan=partial(lifespan, catalog=catalog, config=config),
    )
