from collections.abc import AsyncGenerator

from dishka import Provider, Scope, provide

from snipcast.config import Config
from snipcast.features.library.application.ports import SignInFlow
from snipcast.features.library.application.service import LibrarySync
from snipcast.storage.catalog import Catalog

from .auth import SignIn
from .sources import Sources


class LibraryProvider(Provider):
    scope = Scope.APP

    @provide
    def config(self) -> Config:
        return Config.load(None)

    @provide
    async def catalog(self, config: Config) -> Catalog:
        return await Catalog.open(config.data_dir)

    @provide
    async def sign_in(self, config: Config) -> AsyncGenerator[SignInFlow]:
        sign_in = SignIn(config.data_dir)
        yield sign_in
        await sign_in.cancel()

    @provide
    def sync(self, catalog: Catalog, config: Config) -> LibrarySync:
        sources = Sources(config)
        return LibrarySync(catalog, config, sources)
