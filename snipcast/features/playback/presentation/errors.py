from fastapi_canon import Error

from snipcast.catalog import UnknownItemError
from snipcast.models import PlaybackError, SonosUnavailableError, UnknownSessionError

unknown_episode = Error(
    error=UnknownItemError,
    status=404,
    code="unknown_episode",
    detail="Unknown episode ID. Choose one from browse_episodes.",
)
playback_failed = Error(
    error=PlaybackError, status=409, code="playback_failed", detail=str
)
unknown_session = Error(
    error=UnknownSessionError,
    status=404,
    code="unknown_session",
    detail="Unknown Sonos playback session.",
)
sonos_unavailable = Error(
    error=SonosUnavailableError, status=503, code="sonos_unavailable", detail=str
)
