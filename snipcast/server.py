import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.concurrency import run_in_threadpool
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


def create_app(config: Config) -> FastAPI:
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

    app = FastAPI(
        title="Snipcast",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )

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
        return Response(
            content=xml, status_code=status, media_type="text/xml; charset=utf-8"
        )

    return app
