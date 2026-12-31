from typing import Annotated, Literal

from fastapi import Request, Response
from fastapi_canon import Inject, Router
from pydantic import Field, NonNegativeInt, StringConstraints

from snipcast import smapi
from snipcast.catalog import Catalog, Folder, Item
from snipcast.config import Config
from snipcast.models import Episode
from snipcast.sync import sync_library

from .errors import sign_in_required, sync_failed, unknown_collection
from .schemas import (
    EpisodePage,
    EpisodeSummary,
    MissingAudio,
    ShowPage,
    ShowSummary,
    SyncResult,
)


class SoapResponse(Response):
    media_type = "text/xml"


router = Router(namespace="snipcast")
XML_CONTENT = {"text/xml": {"schema": {"type": "string"}}}

type Collection = Annotated[str, Field(pattern=r"^(queue|favorites|(show|feed):.+)$")]
type Limit = Annotated[int, Field(ge=1, le=100)]
type SearchQuery = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1)
]


@router.mcp.tool(
    raises=[unknown_collection],
    description=(
        "List episodes from the synced Snipd queue, the favorites or one podcast.\n\n"
        "For a podcast, pass its collection from list_shows."
    ),
)
async def browse_episodes(
    catalog: Inject[Catalog],
    *,
    collection: Collection = "queue",
    offset: NonNegativeInt = 0,
    limit: Limit = 20,
) -> EpisodePage:
    if ":" in collection:
        await catalog.get(collection)
    total, items = await catalog.browse(collection, offset, limit)
    return _episode_page(total, items)


@router.mcp.tool(
    description=(
        "Find synced episodes whose title or podcast name contains every word.\n\n"
        "Lists the newest first. It searches the local library, not all of Snipd."
    )
)
async def search_episodes(
    catalog: Inject[Catalog], query: SearchQuery, limit: Limit = 20
) -> EpisodePage:
    total, items = await catalog.search(query, limit)
    return _episode_page(total, items)


@router.mcp.tool(
    description=(
        "List followed Snipd podcasts, or the configured RSS feeds.\n\n"
        "Pass a returned collection to browse_episodes."
    )
)
async def list_shows(
    catalog: Inject[Catalog],
    *,
    source: Literal["shows", "feeds"] = "shows",
    offset: NonNegativeInt = 0,
    limit: Limit = 20,
) -> ShowPage:
    total, items = await catalog.browse(source, offset, limit)
    shows = [
        ShowSummary(collection=item.id, title=item.title)
        for item in items
        if isinstance(item, Folder)
    ]
    return ShowPage(total=total, shows=shows)


@router.mcp.tool(
    name="sync_library",
    raises=[sign_in_required, sync_failed],
    description=(
        "Import the latest Snipd library and RSS feeds. This can take a few minutes.\n\n"
        "The server also does this on its own. Podcasts in missing_audio need an RSS\n"
        "URL under [feeds] in snipcast.toml, with show_id as the key."
    ),
)
async def import_library(
    catalog: Inject[Catalog], config: Inject[Config]
) -> SyncResult:
    episodes = await sync_library(catalog, config)
    missing = [episode for episode in episodes if episode.audio is None]
    shows = {episode.show_id: episode.show_title for episode in missing}
    missing_audio = [
        MissingAudio(show_id=show_id, show_title=title)
        for show_id, title in shows.items()
    ]
    return SyncResult(
        episodes=len(episodes),
        playable=len(episodes) - len(missing),
        missing_audio=missing_audio,
    )


def _episode_page(total: int, items: list[Item]) -> EpisodePage:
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
