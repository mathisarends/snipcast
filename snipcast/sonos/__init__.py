from dishka import Provider, Scope
from fastapi_canon import Feature

from ..catalog import Catalog
from ..config import Config
from .lifespan import lifespan
from .router import router


def sonos_feature(config: Config) -> Feature:
    catalog = Catalog(config.data_dir)
    provider = Provider(scope=Scope.APP)
    provider.provide(lambda: config, provides=Config)
    provider.provide(lambda: catalog, provides=Catalog)
    return Feature(
        name="sonos",
        routers=[router],
        providers=[provider],
        lifespan=lifespan,
    )
