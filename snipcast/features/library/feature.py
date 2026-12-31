from fastapi_canon import Feature

from .infrastructure.provider import LibraryProvider

feature = Feature(name="library", providers=[LibraryProvider])
