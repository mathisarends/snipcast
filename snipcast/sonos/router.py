from fastapi import Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi_canon import APIRouter

from .. import smapi
from ..catalog import Catalog
from ..config import Config
from .schemas import (
    Manifest,
    PlaybackReport,
    PlaybackReportResponse,
    ReportingEndpoint,
    ReportingPreferences,
)


class SoapResponse(Response):
    media_type = "text/xml"


def create_router(catalog: Catalog, config: Config) -> APIRouter:
    router = APIRouter()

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

    return router
