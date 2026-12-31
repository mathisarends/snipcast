from fastapi_canon import Feature

from .infrastructure.provider import AccountProvider
from .presentation.router import router

feature = Feature(name="account", providers=[AccountProvider], routers=[router])
