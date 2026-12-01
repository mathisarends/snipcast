from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from dishka import make_async_container
from dishka.integrations.fastapi import setup_dishka
from fastapi import FastAPI
from fastapi_canon import Composition, ErrorOptions

from .catalog import Catalog
from .config import Config
from .sonos import sonos_feature


def create_app(config: Config) -> FastAPI:
    container = make_async_container(
        context={Config: config, Catalog: Catalog(config.data_dir)}
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncGenerator[None]:
        async with container:
            yield

    app = FastAPI(
        title="Snipcast",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )
    setup_dishka(container, app)
    return Composition(
        features=[sonos_feature],
        # Preserve the existing HTTP and validation error bodies for Sonos clients.
        errors=ErrorOptions(
            include_validation_error=False,
            include_http_exceptions=False,
            include_unhandled_error=False,
        ),
    ).build(app)
