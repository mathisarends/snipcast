from dishka import Provider, Scope, provide

from ....catalog import Catalog
from ....config import Config
from ....playback import PlaybackService


class LibraryProvider(Provider):
    scope = Scope.APP

    @provide
    def config(self) -> Config:
        return Config.load(None)

    @provide
    async def catalog(self, config: Config) -> Catalog:
        return await Catalog.open(config.data_dir)

    # The file lock is reentrant per instance, so concurrent calls need their own.
    playback = provide(PlaybackService, scope=Scope.REQUEST)
