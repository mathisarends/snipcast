from dishka import Provider, Scope, provide

from snipcast.catalog import Catalog
from snipcast.config import Config


class LibraryProvider(Provider):
    scope = Scope.APP

    @provide
    def config(self) -> Config:
        return Config.load(None)

    @provide
    async def catalog(self, config: Config) -> Catalog:
        return await Catalog.open(config.data_dir)
