from fastapi import FastAPI, Request, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from . import smapi
from .catalog import Catalog
from .config import Config
from .models import PlayedItem


class ReportingEndpoint(BaseModel):
    type: str = "reporting"
    uri: str


class Manifest(BaseModel):
    schemaVersion: str = "1.0"
    endpoints: list[ReportingEndpoint]


class PlaybackReport(BaseModel):
    items: list[PlayedItem]


def create_app(config: Config) -> FastAPI:
    catalog = Catalog(config.data_dir)
    app = FastAPI(title="Snipcast", docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/manifest")
    def manifest(request: Request) -> Manifest:
        base = str(config.public_url or request.base_url).rstrip("/")
        return Manifest(endpoints=[ReportingEndpoint(uri=f"{base}/v2.3/report")])

    @app.post("/v2.3/report/timePlayed")
    def time_played(report: PlaybackReport) -> dict[str, dict[str, int | bool]]:
        catalog.save_positions(report.items)
        return {
            "reports": {"periodicIntervalMillis": 60000, "sendPlaybackActions": True}
        }

    @app.post("/smapi")
    async def soap(request: Request) -> Response:
        body = bytearray()
        async for chunk in request.stream():
            body.extend(chunk)
            if len(body) > 65536:
                status, xml = 500, smapi.fault("Client", "SMAPI request is too large.")
                break
        else:
            status, xml = await run_in_threadpool(
                smapi.handle,
                catalog,
                bytes(body),
                request.headers.get("SOAPAction", ""),
            )
        return Response(
            content=xml, status_code=status, media_type="text/xml; charset=utf-8"
        )

    return app
