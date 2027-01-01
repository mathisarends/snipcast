class PlaybackError(ValueError):
    pass


class PlayerNotRunningError(PlaybackError):
    pass


class UnknownSessionError(KeyError):
    pass


class SonosUnavailableError(Exception):
    pass
