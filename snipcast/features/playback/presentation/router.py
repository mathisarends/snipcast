from typing import Annotated

from fastapi import Request
from fastapi_canon import Inject, Router
from pydantic import Field, NonNegativeInt, StringConstraints

from snipcast.catalog import Catalog
from snipcast.config import Config
from snipcast.groups import open_groups
from snipcast.models import PlaybackStatus, PlayerStatus, Room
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


type OutputName = Annotated[str, Field(pattern=r"^(local|sonos:.+|sonos-ip:.+)$")]
type RoomName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
type Speed = Annotated[float, Field(ge=0.5, le=3)]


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
    raises=[unknown_episode, playback_failed, sonos_unavailable],
    description=(
        "Play a library episode, resuming unless from_start is true.\n\n"
        "Choose a Sonos room or an output: local on the server, sonos:NAME or\n"
        "sonos-ip:ADDRESS.\n"
        "Omit both to use the configured default_output.\n"
        "Only local plays at a speed other than 1.\n"
        "For several rooms, start in one and then call set_rooms."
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
    speed: Speed | None = None,
) -> str:
    target = select_output(output, room, config.default_output)
    title = await playback.play(episode_id, target, from_start=from_start, speed=speed)
    return f"Playing {title} on {target}."


@router.mcp.tool(
    raises=[playback_failed, sonos_unavailable],
    description=(
        "Show what an output is doing: state, episode, position, speed and volume.\n\n"
        "Omit output to use the configured default_output. The episode is null if\n"
        "Snipcast did not start the current audio."
    ),
)
async def get_playback(
    playback: Inject[PlaybackService],
    config: Inject[Config],
    output: OutputName | None = None,
) -> PlayerStatus:
    target = select_output(output, None, config.default_output)
    return await playback.status(target)


@router.mcp.tool(
    raises=[unknown_episode, playback_failed, sonos_unavailable],
    description=(
        "Continue the paused episode on an output, or its last episode if it stopped.\n\n"
        "Omit output to use the configured default_output."
    ),
)
async def resume_output(
    playback: Inject[PlaybackService],
    config: Inject[Config],
    output: OutputName | None = None,
) -> str:
    target = select_output(output, None, config.default_output)
    title = await playback.resume(target)
    return f"Playing {title} on {target}."


@router.mcp.tool(
    raises=[playback_failed, sonos_unavailable],
    description=(
        "Jump within the current episode.\n\n"
        "Pass either position_seconds from the start of the episode, or delta_seconds\n"
        "to skip forward or, if negative, back. Omit output to use default_output."
    ),
)
async def seek(
    playback: Inject[PlaybackService],
    config: Inject[Config],
    *,
    position_seconds: NonNegativeInt | None = None,
    delta_seconds: int | None = None,
    output: OutputName | None = None,
) -> PlayerStatus:
    target = select_output(output, None, config.default_output)
    to_ms = None if position_seconds is None else position_seconds * 1000
    by_ms = None if delta_seconds is None else delta_seconds * 1000
    return await playback.seek(target, to_ms=to_ms, by_ms=by_ms)


@router.mcp.tool(
    raises=[playback_failed, sonos_unavailable],
    description=(
        "Change the volume and return the new level from 0 to 100.\n\n"
        "Pass either level or a relative delta. A Sonos change applies to the whole\n"
        "group. Omit output to use the configured default_output."
    ),
)
async def set_volume(
    playback: Inject[PlaybackService],
    config: Inject[Config],
    *,
    level: Annotated[int, Field(ge=0, le=100)] | None = None,
    delta: Annotated[int, Field(ge=-100, le=100)] | None = None,
    output: OutputName | None = None,
) -> int:
    target = select_output(output, None, config.default_output)
    return await playback.set_volume(target, level=level, delta=delta)


@router.mcp.tool(
    raises=[playback_failed, sonos_unavailable],
    description=(
        "Change the speed of the current episode, keeping its pitch.\n\n"
        "Works on local. Sonos plays at normal speed only. Omit output to use the\n"
        "configured default_output."
    ),
)
async def set_speed(
    playback: Inject[PlaybackService],
    config: Inject[Config],
    speed: Speed,
    *,
    output: OutputName | None = None,
) -> PlayerStatus:
    target = select_output(output, None, config.default_output)
    return await playback.set_speed(target, speed)


@router.mcp.tool(
    raises=[playback_failed, sonos_unavailable],
    description="Continue the current episode on another output. Use local or sonos:NAME for each.",
)
async def switch_output(
    playback: Inject[PlaybackService], source: OutputName, destination: OutputName
) -> str:
    title = await playback.switch(source, destination)
    return f"Playing {title} on {destination}."


@router.mcp.tool(
    raises=[playback_failed, sonos_unavailable],
    description=(
        "Play the current Sonos episode in exactly these rooms, in sync.\n\n"
        "Pass the full set of room names from list_rooms. Rooms left out stop playing.\n"
        "Added rooms must be idle and ungrouped. If several episodes are active, set\n"
        "playing_in to a room that plays the one to change. An episode on local has to\n"
        "move to a room with switch_output first."
    ),
)
async def set_rooms(
    playback: Inject[PlaybackService],
    rooms: Annotated[list[RoomName], Field(min_length=1)],
    *,
    playing_in: RoomName | None = None,
) -> PlaybackStatus:
    return await playback.set_rooms(rooms, playing_in=playing_in)


@router.mcp.tool(
    raises=[playback_failed, sonos_unavailable],
    description=(
        "Pause direct playback on local or sonos:NAME and save the episode position.\n\n"
        "Omit output to use the configured default_output."
    ),
)
async def pause_output(
    playback: Inject[PlaybackService],
    config: Inject[Config],
    output: OutputName | None = None,
) -> str:
    target = select_output(output, None, config.default_output)
    title = await playback.pause(target)
    return f"Paused {title} on {target}."
