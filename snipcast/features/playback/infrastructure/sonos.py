import asyncio
import re
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from sonosify import (
    AmbiguousSpeakerError,
    SonosController,
    SonosifyError,
    SpeakerClient,
    SpeakerNotFoundError,
    TransportState,
)

from snipcast.features.library.domain import Episode
from snipcast.features.playback.application.ports import PlaybackOutput
from snipcast.features.playback.domain.errors import (
    PlaybackError,
    SonosUnavailableError,
)
from snipcast.features.playback.domain.models import PlayerState, require_audio_url

_PLAYBACK_TIMEOUT_SECONDS = 12
_POLL_INTERVAL_SECONDS = 0.2


async def play_episode(
    speaker: SpeakerClient, episode: Episode, offset_ms: int
) -> None:
    await _start(
        speaker, require_audio_url(episode), episode.title, offset_ms=offset_ms
    )


async def _start(
    speaker: SpeakerClient, url: str, title: str, *, offset_ms: int
) -> None:
    await speaker.play_uri(url, title=title)
    if offset_ms >= 1000:
        await _seek(speaker, offset_ms)


async def _seek(speaker: SpeakerClient, offset_ms: int) -> None:
    minutes, seconds = divmod(offset_ms // 1000, 60)
    hours, minutes = divmod(minutes, 60)
    await speaker.seek(f"{hours}:{minutes:02}:{seconds:02}")


def _milliseconds(clock: str) -> int | None:
    match = re.fullmatch(r"(\d+):([0-5]\d):([0-5]\d)", clock)
    if match is None:
        return None
    hours, minutes, seconds = map(int, match.groups())
    return ((hours * 60 + minutes) * 60 + seconds) * 1000


def _require_normal_speed(speed: float) -> None:
    if speed != 1.0:
        raise PlaybackError(
            "Sonos plays at normal speed only. Use the local output to change it."
        )


class SonosOutput(PlaybackOutput):
    def __init__(self, speaker: SpeakerClient, identity: str) -> None:
        self.speaker = speaker
        self.identity = identity

    async def play(
        self, url: str, title: str, offset_ms: int, *, speed: float = 1.0
    ) -> None:
        _require_normal_speed(speed)
        await _start(self.speaker, url, title, offset_ms=offset_ms)
        try:
            await self._confirm(url, offset_ms)
        except TimeoutError:
            raise PlaybackError(
                "Timed out confirming playback on the destination."
            ) from None

    async def position(self) -> tuple[str, int]:
        info = await self.speaker.get_position_info()
        position = _milliseconds(info.relative_time)
        if not info.track_uri or position is None:
            raise PlaybackError("No current episode position in this room.")
        return info.track_uri, position

    async def state(self) -> PlayerState:
        transport = await self.speaker.get_transport_info()
        match transport.state:
            case TransportState.PLAYING | TransportState.TRANSITIONING:
                return PlayerState.PLAYING
            case TransportState.PAUSED_PLAYBACK:
                return PlayerState.PAUSED
            case _:
                return PlayerState.STOPPED

    async def duration(self) -> int | None:
        info = await self.speaker.get_position_info()
        return _milliseconds(info.track_duration) or None

    async def pause(self) -> None:
        await self.speaker.pause()

    async def resume(self) -> None:
        await self.speaker.play()

    async def seek(self, offset_ms: int) -> None:
        await _seek(self.speaker, offset_ms)

    async def speed(self) -> float:
        return 1.0

    async def set_speed(self, speed: float) -> None:
        _require_normal_speed(speed)

    async def volume(self) -> int:
        return await self.speaker.get_group_volume()

    async def set_volume(self, level: int) -> None:
        await self.speaker.set_group_volume(level)

    async def _confirm(self, url: str, offset_ms: int) -> None:
        async with asyncio.timeout(_PLAYBACK_TIMEOUT_SECONDS):
            while True:
                state = await self.speaker.get_transport_info()
                if state.state == "PLAYING":
                    try:
                        current_url, position = await self.position()
                    except ValueError:
                        pass
                    else:
                        if current_url == url and position + 1000 >= offset_ms:
                            return
                await asyncio.sleep(_POLL_INTERVAL_SECONDS)


@asynccontextmanager
async def open_sonos_output(kind: str, name: str) -> AsyncGenerator[SonosOutput]:
    try:
        async with SonosController() as controller:
            if kind == "sonos":
                speaker = await controller.speaker(name)
            else:
                speaker = await controller.speaker(ip=name)
            ip = speaker.ip
            if system := controller.system:
                ip = system.coordinator_for(system.find(name)).ip
            yield SonosOutput(speaker, f"sonos:{ip}")
    except (SpeakerNotFoundError, AmbiguousSpeakerError) as exc:
        raise PlaybackError(f"Choose a room from list_rooms: {exc}.") from exc
    except SonosifyError as exc:
        raise SonosUnavailableError("Could not reach or control Sonos.") from exc
