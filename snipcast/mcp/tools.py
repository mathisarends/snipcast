from typing import Annotated, Literal

from fastapi_canon import Inject
from fastapi_canon.integrations.mcp import McpServer
from fastmcp.exceptions import ToolError
from pydantic import Field, NonNegativeInt
from sonosify import SonosController

from ..catalog import Catalog
from ..config import Config
from ..models import Episode
from ..playback import PlaybackService, select_output
from .schemas import EpisodePage, EpisodeSummary

server = McpServer("Snipcast")


type OutputName = Annotated[str, Field(pattern=r"^(local|sonos:.+)$")]


@server.tool
async def browse_episodes(
    catalog: Inject[Catalog],
    collection: Literal["queue", "favorites"] = "queue",
    offset: NonNegativeInt = 0,
    limit: Annotated[int, Field(ge=1, le=100)] = 20,
) -> EpisodePage:
    """List episodes in saved order from the synced Snipd queue or favorites."""
    total, items = await catalog.browse(collection, offset, limit)
    return EpisodePage(
        total=total,
        episodes=[
            EpisodeSummary(
                episode_id=f"ep:{item.id}",
                title=item.title,
                show_title=item.show_title,
                playable=item.audio is not None,
                resume_ms=item.resume_ms,
            )
            for item in items
            if isinstance(item, Episode)
        ],
    )


@server.tool
async def list_rooms() -> list[str]:
    """Discover the names of visible Sonos rooms on the local network."""
    async with SonosController() as controller:
        system = await controller.discover()
        return [room.room_name for room in system.speakers if not room.invisible]


@server.tool(name="play_episode")
async def start_episode(
    catalog: Inject[Catalog],
    config: Inject[Config],
    episode_id: str,
    room: str | None = None,
    from_start: bool = False,
    output: OutputName | None = None,
) -> str:
    """Play a library episode, resuming unless from_start is true.

    Choose a Sonos room or an output (local on the server, or sonos:NAME).
    Omit both to use the configured default_output.
    """
    try:
        target = select_output(output, room, config.default_output)
        title = await PlaybackService(catalog).play(
            episode_id, target, from_start=from_start
        )
    except KeyError:
        raise ToolError(
            "Unknown episode ID. Choose one from browse_episodes."
        ) from None
    except ValueError as exc:
        raise ToolError(str(exc)) from exc
    return f"Playing {title} on {target}."


@server.tool
async def switch_output(
    catalog: Inject[Catalog], source: OutputName, destination: OutputName
) -> str:
    """Continue the current episode on another output. Use local or sonos:NAME for each."""
    try:
        title = await PlaybackService(catalog).switch(source, destination)
    except ValueError as exc:
        raise ToolError(str(exc)) from exc
    return f"Playing {title} on {destination}."


@server.tool
async def pause_output(catalog: Inject[Catalog], output: OutputName) -> str:
    """Pause direct playback on local or sonos:NAME and save the episode position."""
    try:
        title = await PlaybackService(catalog).pause(output)
    except ValueError as exc:
        raise ToolError(str(exc)) from exc
    return f"Paused {title} on {output}."
