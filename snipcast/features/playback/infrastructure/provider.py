from dishka import Provider, Scope, provide

from snipcast.config import Config
from snipcast.features.playback.application.ports import PlaybackAdapters
from snipcast.features.playback.application.service import PlaybackService
from snipcast.storage.catalog import Catalog

from .outputs import Outputs


class PlaybackProvider(Provider):
    scope = Scope.REQUEST

    adapters = provide(Outputs, provides=PlaybackAdapters)

    @provide
    def playback(
        self, catalog: Catalog, config: Config, adapters: PlaybackAdapters
    ) -> PlaybackService:
        return PlaybackService(catalog, adapters, default_speed=config.default_speed)
