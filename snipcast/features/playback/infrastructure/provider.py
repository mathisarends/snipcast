from dishka import Provider, Scope, provide

from snipcast.catalog import Catalog
from snipcast.config import Config
from snipcast.playback import PlaybackService


class PlaybackProvider(Provider):
    scope = Scope.REQUEST

    @provide
    def playback(self, catalog: Catalog, config: Config) -> PlaybackService:
        return PlaybackService(catalog, default_speed=config.default_speed)
