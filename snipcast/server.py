from dishka import Provider, Scope
from fastapi import FastAPI
from fastapi_canon import Composition, ErrorOptions, Feature
from fastapi_canon.integrations.mcp import Mcp

from .catalog import Catalog
from .config import Config
from .mcp import mcp_feature
from .sonos import sonos_feature


async def _open_catalog(config: Config) -> Catalog:
    return await Catalog.open(config.data_dir)


def create_app(config: Config) -> FastAPI:
    provider = Provider(scope=Scope.APP)
    provider.provide(lambda: config, provides=Config)
    provider.provide(_open_catalog)
    library = Feature(name="library", providers=[provider])

    app = FastAPI(
        title="Snipcast",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    return Composition(
        features=[library, sonos_feature, mcp_feature],
        integrations=[Mcp(stateless_http=True)],
        # Preserve the existing HTTP and validation error bodies for Sonos clients.
        errors=ErrorOptions(
            include_validation_error=False,
            include_http_exceptions=False,
            include_unhandled_error=False,
        ),
    ).build(app)
