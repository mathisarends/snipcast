from typing import Annotated

from fastapi import Request
from fastapi_canon import Inject, Router
from pydantic import Field
from sonosify import SonosController

from snipcast.catalog import Catalog
from snipcast.config import Config
from snipcast.playback import PlaybackService, select_output

from .errors import playback_failed, unknown_episode
from .schemas import (
    Manifest,
    PlaybackReport,
    PlaybackReportResponse,
    ReportingEndpoint,
    ReportingPreferences,
)

router = Router(namespace="snipcast")


type OutputName = Annotated[str, Field(pattern=r"^(local|sonos:.+)$")]


@router.get("/manifest", operation_id="manifest")
def manifest(request: Request, config: Inject[Config]) -> Manifest:
    base = str(config.public_url or request.base_url).rstrip("/")
    return Manifest(endpoints=[ReportingEndpoint(uri=f"{base}/v2.3/report")])


@router.post("/v2.3/report/timePlayed", operation_id="time_played")
async def time_played(
    report: PlaybackReport, catalog: Inject[Catalog]
) -> PlaybackReportResponse:
    await catalog.save_positions(report.items)
    return PlaybackReportResponse(reports=ReportingPreferences())


@router.mcp.tool(
    description="Discover the names of visible Sonos rooms on the local network."
)
async def list_rooms() -> list[str]:
    async with SonosController() as controller:
        system = await controller.discover()
        return [room.room_name for room in system.speakers if not room.invisible]


@router.mcp.tool(
    name="play_episode",
    raises=[unknown_episode, playback_failed],
    description=(
        "Play a library episode, resuming unless from_start is true.\n\n"
        "Choose a Sonos room or an output (local on the server, or sonos:NAME).\n"
        "Omit both to use the configured default_output."
    ),
)
async def start_episode(
    playback: Inject[PlaybackService],
    config: Inject[Config],
    episode_id: str,
    *,
    room: str | None = None,
    from_start: bool = False,
    output: OutputName | None = None,
) -> str:
    target = select_output(output, room, config.default_output)
    title = await playback.play(episode_id, target, from_start=from_start)
    return f"Playing {title} on {target}."


@router.mcp.tool(
    raises=[playback_failed],
    description="Continue the current episode on another output. Use local or sonos:NAME for each.",
)
async def switch_output(
    playback: Inject[PlaybackService], source: OutputName, destination: OutputName
) -> str:
    title = await playback.switch(source, destination)
    return f"Playing {title} on {destination}."


@router.mcp.tool(
    raises=[playback_failed],
    description="Pause direct playback on local or sonos:NAME and save the episode position.",
)
async def pause_output(playback: Inject[PlaybackService], output: OutputName) -> str:
    title = await playback.pause(output)
    return f"Paused {title} on {output}."
