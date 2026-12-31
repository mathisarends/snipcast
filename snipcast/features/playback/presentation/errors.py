from fastapi_canon import Error

from snipcast.catalog import UnknownItemError
from snipcast.models import PlaybackError

unknown_episode = Error(
    error=UnknownItemError,
    status=404,
    code="unknown_episode",
    detail="Unknown episode ID. Choose one from browse_episodes.",
)
playback_failed = Error(
    error=PlaybackError, status=409, code="playback_failed", detail=str
)
