from fastapi import Request, Response
from fastapi_canon import APIRouter, Inject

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


router = APIRouter()
XML_CONTENT = {"text/xml": {"schema": {"type": "string"}}}


@router.get(
    "/manifest", operation_id="manifest", status_code=200, response_model=Manifest
)
def manifest(request: Request, config: Inject[Config]) -> Manifest:
    base = str(config.public_url or request.base_url).rstrip("/")
    return Manifest(endpoints=[ReportingEndpoint(uri=f"{base}/v2.3/report")])


@router.post(
    "/v2.3/report/timePlayed",
    operation_id="time_played",
    status_code=200,
    response_model=PlaybackReportResponse,
)
async def time_played(
    report: PlaybackReport, catalog: Inject[Catalog]
) -> PlaybackReportResponse:
    await catalog.save_positions(report.items)
    return PlaybackReportResponse(reports=ReportingPreferences())


@router.post(
    "/smapi",
    operation_id="soap",
    status_code=200,
    response_model=None,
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
        "requestBody": {"required": True, "content": XML_CONTENT},
    },
    responses={500: {"description": "SOAP fault", "content": XML_CONTENT}},
)
async def soap(request: Request, catalog: Inject[Catalog]) -> SoapResponse:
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
        status, xml = await smapi.handle(
            catalog,
            bytes(body),
            request.headers.get("SOAPAction", ""),
            language,
        )
    return SoapResponse(content=xml, status_code=status)
