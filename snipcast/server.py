from dishka import Provider, Scope
from fastapi import FastAPI
from fastapi_canon import Application, ErrorOptions
from fastapi_canon.integrations.mcp import Mcp

from .config import Config
from .features.library.feature import feature as library
from .features.library.presentation.background import background
from .features.playback.feature import feature as playback

application = Application(
    "Snipcast",
    features=[library, playback],
    integrations=[Mcp(stateless_http=True)],
    errors=ErrorOptions(
        include_validation_errors=False,
        include_http_exceptions=False,
        include_unhandled_errors=False,
    ),
    background=[background],
    grace_seconds=0,
)


def create_app(config: Config) -> FastAPI:
    settings = Provider(scope=Scope.APP)
    settings.provide(lambda: config, provides=Config)
    app = FastAPI(
        title="Snipcast",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    return application.override(settings).build(app)
