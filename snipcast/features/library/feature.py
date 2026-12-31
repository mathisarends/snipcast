from fastapi_canon import Feature

from .infrastructure.provider import LibraryProvider
from .presentation.router import router

feature = Feature(name="library", providers=[LibraryProvider], routers=[router])
