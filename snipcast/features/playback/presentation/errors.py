from fastapi_canon.error import Conflict, NotFound, Unavailable

from snipcast.catalog import UnknownItemError
from snipcast.models import PlaybackError, SonosUnavailableError, UnknownSessionError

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
