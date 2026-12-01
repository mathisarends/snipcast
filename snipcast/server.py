import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi_canon import APIRouter, Composition, ErrorOptions, Feature
from pydantic import BaseModel

from . import smapi
from .catalog import Catalog
from .config import Config
from .models import PlayedItem
from .sync import refresh_periodically


class ReportingEndpoint(BaseModel):
    type: str = "reporting"
    uri: str


class Manifest(BaseModel):
    schemaVersion: str = "1.0"
    endpoints: list[ReportingEndpoint]


class PlaybackReport(BaseModel):
    items: list[PlayedItem]


class ReportingPreferences(BaseModel):
    periodicIntervalMillis: int = 60_000
    sendPlaybackActions: bool = True


class PlaybackReportResponse(BaseModel):
    reports: ReportingPreferences


class SoapResponse(Response):
    media_type = "text/xml"


def sonos_feature(config: Config) -> Feature:
    router = APIRouter()
    catalog = Catalog(config.data_dir)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncGenerator[None]:
        async with asyncio.TaskGroup() as tasks:
            task = (
                tasks.create_task(refresh_periodically(catalog, config))
                if config.refresh_minutes
                else None
            )
            try:
                yield
            finally:
                if task:
                    task.cancel()

    @router.get("/manifest")
    def manifest(request: Request) -> Manifest:
        base = str(config.public_url or request.base_url).rstrip("/")
        return Manifest(endpoints=[ReportingEndpoint(uri=f"{base}/v2.3/report")])

    @router.post("/v2.3/report/timePlayed")
    def time_played(report: PlaybackReport) -> PlaybackReportResponse:
        catalog.save_positions(report.items)
        return PlaybackReportResponse(reports=ReportingPreferences())

    xml_content = {"text/xml": {"schema": {"type": "string"}}}

    @router.post(
        "/smapi",
        response_class=SoapResponse,
        openapi_extra={
            "parameters": [
                {
                    "in": "header",
                    "name": "SOAPAction",
                    "required": True,
                    "schema": {"type": "string"},
                }
            ],
            "requestBody": {"required": True, "content": xml_content},
        },
        responses={500: {"description": "SOAP fault", "content": xml_content}},
    )
    async def soap(request: Request) -> SoapResponse:
        body = bytearray()
        async for chunk in request.stream():
            body.extend(chunk)
            if len(body) > 65536:
                status, xml = 500, smapi.fault("Client", "SMAPI request is too large.")
                break
        else:
            language = (
                request.headers.get("Accept-Language", "en")
                .split(",")[0]
                .split(";")[0]
                .split("-")[0]
                .strip()
                .lower()
            )
            status, xml = await run_in_threadpool(
                smapi.handle,
                catalog,
                bytes(body),
                request.headers.get("SOAPAction", ""),
                language,
            )
        return SoapResponse(content=xml, status_code=status)

    return Feature(name="sonos", routers=[router], lifespan=lifespan)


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
