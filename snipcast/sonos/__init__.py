from fastapi_canon import Feature

from .lifespan import lifespan
from .router import router

sonos_feature = Feature(name="sonos", routers=[router], lifespan=lifespan)
