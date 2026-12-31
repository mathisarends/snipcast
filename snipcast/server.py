import argparse
from pathlib import Path

import uvicorn
from dishka import Provider, Scope
from fastapi import FastAPI
from fastapi_canon import Application, ErrorOptions
from fastapi_canon.integrations.mcp import Mcp

from .config import Config
from .features.account.feature import feature as account
from .features.library.feature import feature as library
from .features.library.presentation.background import background
from .features.playback.feature import feature as playback

application = Application(
    "Snipcast",
    features=[account, library, playback],
    integrations=[Mcp(stateless_http=True)],
    errors=ErrorOptions(
        include_validation_errors=False,
        include_http_exceptions=False,
        include_unhandled_errors=False,
    ),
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
    uvicorn.run(create_app(config), host=args.host, port=args.port)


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
