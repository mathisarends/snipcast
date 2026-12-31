from typing import Annotated, Literal

from fastapi_canon import Inject, Router
from pydantic import Field, NonNegativeInt
from sonosify import SonosController

from ....catalog import Catalog
from ....config import Config
from ....models import Episode
from ....playback import PlaybackService, select_output
from .errors import playback_failed, unknown_episode
from .schemas import EpisodePage, EpisodeSummary

router = Router(namespace="snipcast")


type OutputName = Annotated[str, Field(pattern=r"^(local|sonos:.+)$")]


@router.mcp.tool()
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


@router.mcp.tool()
async def list_rooms() -> list[str]:
    """Discover the names of visible Sonos rooms on the local network."""
    async with SonosController() as controller:
        system = await controller.discover()
        return [room.room_name for room in system.speakers if not room.invisible]


@router.mcp.tool(name="play_episode", raises=[unknown_episode, playback_failed])
async def start_episode(
    playback: Inject[PlaybackService],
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
    target = select_output(output, room, config.default_output)
    title = await playback.play(episode_id, target, from_start=from_start)
    return f"Playing {title} on {target}."


@router.mcp.tool(raises=[playback_failed])
async def switch_output(
    playback: Inject[PlaybackService], source: OutputName, destination: OutputName
) -> str:
    """Continue the current episode on another output. Use local or sonos:NAME for each."""
    title = await playback.switch(source, destination)
    return f"Playing {title} on {destination}."


@router.mcp.tool(raises=[playback_failed])
async def pause_output(playback: Inject[PlaybackService], output: OutputName) -> str:
    """Pause direct playback on local or sonos:NAME and save the episode position."""
    title = await playback.pause(output)
    return f"Paused {title} on {output}."
