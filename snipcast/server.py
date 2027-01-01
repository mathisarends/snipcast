import argparse
from pathlib import Path

import uvicorn
from dishka import Provider, Scope
from fastapi import FastAPI
from fastapi_canon import Application
from fastapi_canon.integrations.logging import Logging, Redaction, uvicorn_config
from fastapi_canon.integrations.mcp import Mcp

from .config import Config
from .features.library.feature import feature as library
from .features.library.presentation.background import background
from .features.playback.feature import feature as playback

_SERVICE_NAME = "Snipcast"
_LOGGING = Logging(redaction=Redaction(query_params=("code", "state")))

application = Application(
    _SERVICE_NAME,
    features=[library, playback],
    integrations=[_LOGGING, Mcp(stateless_http=True)],
    background=[background],
    grace_seconds=0,
)


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="snipcast", description="Serve your Snipd podcasts over MCP and to Sonos."
    )
    parser.add_argument(
        "--config",
        type=Path,
        help="TOML settings (default: ./snipcast.toml, if present)",
    )
    parser.add_argument("--host", default="127.0.0.1", help="Address to listen on")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    try:
        config = Config.load(args.config)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    log_config = uvicorn_config(_LOGGING, service=_SERVICE_NAME)
    uvicorn.run(
        create_app(config),
        host=args.host,
        port=args.port,
        log_config=log_config,
        access_log=False,
    )


# smelt: ignore[visibility/prefer-private-symbol] -- ASGI hosts and tests build the app with their own configuration.
def create_app(config: Config) -> FastAPI:
    settings = Provider(scope=Scope.APP)
    settings.provide(lambda: config, provides=Config)
    app = FastAPI(
        title=_SERVICE_NAME,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    return application.override(settings).build(app)
