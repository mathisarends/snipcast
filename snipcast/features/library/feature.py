from fastapi_canon import Feature

from .infrastructure.provider import LibraryProvider
from .presentation.routers.library import router as library
from .presentation.routers.login import router as login

feature = Feature(name="library", providers=[LibraryProvider], routers=[login, library])
