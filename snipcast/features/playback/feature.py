from fastapi_canon import Feature

from .infrastructure.provider import PlaybackProvider
from .presentation.router import router

feature = Feature(name="playback", providers=[PlaybackProvider], routers=[router])
