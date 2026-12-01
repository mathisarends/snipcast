from fastapi import FastAPI
from fastapi_canon import Composition, ErrorOptions

from .config import Config
from .sonos import sonos_feature


def create_app(config: Config) -> FastAPI:
    app = FastAPI(title="Snipcast", docs_url=None, redoc_url=None, openapi_url=None)
    return Composition(
        features=[sonos_feature(config)],
        # Preserve the existing HTTP and validation error bodies for Sonos clients.
        errors=ErrorOptions(
            include_validation_error=False,
            include_http_exceptions=False,
            include_unhandled_error=False,
        ),
    ).build(app)
