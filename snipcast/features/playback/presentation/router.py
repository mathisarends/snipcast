from typing import Annotated

from fastapi import Request
from fastapi_canon import Inject, Router
from pydantic import Field

from snipcast.catalog import Catalog
from snipcast.config import Config
from snipcast.groups import open_groups
from snipcast.models import PlaybackStatus, Room
from snipcast.playback import PlaybackService, select_output

from .errors import playback_failed, sonos_unavailable, unknown_episode, unknown_session
from .schemas import (
    Manifest,
    OutputSelection,
    PlaybackReport,
    PlaybackReportResponse,
    ReportingEndpoint,
    ReportingPreferences,
    StateChange,
)

router = Router(namespace="snipcast")


type OutputName = Annotated[str, Field(pattern=r"^(local|sonos:.+)$")]


@router.get("/speakers", operation_id="speakers", raises=[sonos_unavailable])
async def speakers() -> list[Room]:
    async with open_groups() as groups:
        return groups.rooms()


@router.get("/playback", operation_id="list_playback", raises=[sonos_unavailable])
async def list_playback(playback: Inject[PlaybackService]) -> list[PlaybackStatus]:
    return await playback.sessions()


@router.put(
    "/playback/{session_id}/outputs",
    operation_id="set_outputs",
    raises=[unknown_session, playback_failed, sonos_unavailable],
)
async def set_outputs(
    session_id: str, selection: OutputSelection, playback: Inject[PlaybackService]
) -> PlaybackStatus:
    return await playback.set_outputs(session_id, selection.outputs)


@router.patch(
    "/playback/{session_id}",
    operation_id="set_playback_state",
    raises=[unknown_session, playback_failed, sonos_unavailable],
)
async def set_playback_state(
    session_id: str, change: StateChange, playback: Inject[PlaybackService]
) -> PlaybackStatus:
    return await playback.set_state(session_id, change.state)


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
    raises=[sonos_unavailable],
    description="Discover the names of visible Sonos rooms on the local network.",
)
async def list_rooms() -> list[str]:
    async with open_groups() as groups:
        return [room.name for room in groups.rooms()]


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
