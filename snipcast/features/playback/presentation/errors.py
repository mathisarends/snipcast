from fastapi_canon.error import Conflict, NotFound, Unavailable

from snipcast.features.playback.domain.errors import (
    PlaybackError,
    SonosUnavailableError,
    UnknownSessionError,
)
from snipcast.storage.catalog import UnknownItemError

UNKNOWN_EPISODE = NotFound(
    UnknownItemError,
    code="unknown_episode",
    detail="Unknown episode ID. Choose one from browse_episodes.",
)
PLAYBACK_FAILED = Conflict(PlaybackError, code="playback_failed", detail=str)
UNKNOWN_SESSION = NotFound(
    UnknownSessionError,
    code="unknown_session",
    detail="Unknown Sonos playback session.",
)
SONOS_UNAVAILABLE = Unavailable(
    SonosUnavailableError, code="sonos_unavailable", detail=str
)
