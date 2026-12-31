from dishka import Provider, Scope, provide

from snipcast.playback import PlaybackService


class PlaybackProvider(Provider):
    playback = provide(PlaybackService, scope=Scope.REQUEST)
