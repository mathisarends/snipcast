import asyncio
import re
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from sonosify import SonosController, SpeakerClient

from ..models import Episode, PlaybackError


async def _start(speaker: SpeakerClient, url: str, title: str, offset_ms: int) -> None:
    await speaker.play_uri(url, title=title)
    if seconds := offset_ms // 1000:
        minutes, seconds = divmod(seconds, 60)
        hours, minutes = divmod(minutes, 60)
        await speaker.seek(f"{hours}:{minutes:02}:{seconds:02}")


async def play_episode(
    speaker: SpeakerClient, episode: Episode, offset_ms: int
) -> None:
    """Play directly on an already resolved Sonos speaker."""
    await _start(speaker, episode.require_audio_url(), episode.title, offset_ms)


class SonosOutput:
    def __init__(self, speaker: SpeakerClient, identity: str) -> None:
        self.speaker = speaker
        self.identity = identity

    async def play(self, url: str, title: str, offset_ms: int) -> None:
        await _start(self.speaker, url, title, offset_ms)
        try:
            await self._confirm(url, offset_ms)
        except TimeoutError:
            raise PlaybackError(
                "Timed out confirming playback on the destination."
            ) from None

    async def position(self) -> tuple[str, int]:
        info = await self.speaker.get_position_info()
        match = re.fullmatch(r"(\d+):([0-5]\d):([0-5]\d)", info.relative_time)
        if not info.track_uri or not match:
            raise PlaybackError("No current episode position in this room.")
        hours, minutes, seconds = map(int, match.groups())
        return info.track_uri, ((hours * 60 + minutes) * 60 + seconds) * 1000

    async def _confirm(self, url: str, offset_ms: int) -> None:
        async with asyncio.timeout(12):
            while True:
                state = await self.speaker.get_transport_info()
                if state.state == "PLAYING":
                    try:
                        current_url, position = await self.position()
                    except ValueError:
                        pass  # The player can report PLAYING before the position is available.
                    else:
                        if current_url == url and position + 1000 >= offset_ms:
                            return
                await asyncio.sleep(0.2)

    async def pause(self) -> None:
        await self.speaker.pause()


@asynccontextmanager
async def open_sonos_output(kind: str, name: str) -> AsyncGenerator[SonosOutput]:
    async with SonosController() as controller:
        if kind == "sonos":
            speaker = await controller.speaker(name)
        else:
            speaker = await controller.speaker(ip=name)
        ip = speaker.ip
        if system := controller.system:
            ip = system.coordinator_for(system.find(name)).ip
        yield SonosOutput(speaker, f"sonos:{ip}")
