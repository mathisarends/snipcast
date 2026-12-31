from typing import Annotated, Literal

from fastapi import Request, Response
from fastapi_canon import Inject, Router
from pydantic import Field, NonNegativeInt

from snipcast import smapi
from snipcast.catalog import Catalog
from snipcast.models import Episode

from .schemas import EpisodePage, EpisodeSummary


class SoapResponse(Response):
    media_type = "text/xml"


router = Router(namespace="snipcast")
XML_CONTENT = {"text/xml": {"schema": {"type": "string"}}}


@router.mcp.tool(
    description="List episodes in saved order from the synced Snipd queue or favorites."
)
async def browse_episodes(
    catalog: Inject[Catalog],
    *,
    collection: Literal["queue", "favorites"] = "queue",
    offset: NonNegativeInt = 0,
    limit: Annotated[int, Field(ge=1, le=100)] = 20,
) -> EpisodePage:
    total, items = await catalog.browse(collection, offset, limit)
    episodes = [
        EpisodeSummary(
            episode_id=f"ep:{item.id}",
            title=item.title,
            show_title=item.show_title,
            playable=item.audio is not None,
            resume_ms=item.resume_ms,
        )
        for item in items
        if isinstance(item, Episode)
    ]
    return EpisodePage(total=total, episodes=episodes)


@router.post(
    "/smapi",
    operation_id="soap",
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
            language=language,
        )
    return SoapResponse(content=xml, status_code=status)
