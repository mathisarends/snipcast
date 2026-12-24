from fastapi_canon import Feature

from .background import background
from .router import router

sonos_feature = Feature(name="sonos", routers=[router], background=[background])
