import asyncio
import hashlib
import json
import math
import os
import subprocess
import sys
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from pydantic import JsonValue

from snipcast.features.playback.application.ports import PlaybackOutput
from snipcast.features.playback.domain.errors import (
    PlaybackError,
    PlayerNotRunningError,
)
from snipcast.features.playback.domain.models import PlayerState

_START_TIMEOUT_SECONDS = 8
_CONNECT_RETRY_SECONDS = 0.05
_MS_PER_SECOND = 1000


class LocalOutput(PlaybackOutput):
    identity = "local"

    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        self._reader = reader
        self._writer = writer

    async def _confirm(self, url: str, offset_ms: int) -> None:
        current_url, position = await self.position()
        if (
            current_url != url
            or position + 1000 < offset_ms
            or await self._command("get_property", "pause")
        ):
            raise PlaybackError(
                "mpv could not start the requested episode at its playback position."
            )

    async def _number(self, name: str) -> float:
        value = await self._command("get_property", name)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise PlaybackError(f"Invalid {name} from the local mpv player.")
        return value

    async def _command(
        self, *args: object, wait_for_playback: bool = False
    ) -> JsonValue:
        self._writer.write(json.dumps({"command": args}).encode() + b"\n")
        await self._writer.drain()
        acknowledged = started = restarted = False
        data = None
        async with asyncio.timeout(20 if wait_for_playback else 5):
            while not acknowledged or (wait_for_playback and not restarted):
                message = await self._message()
                if "error" in message:
                    if message["error"] != "success":
                        raise PlaybackError(f"Local mpv player: {message['error']}")
                    acknowledged = True
                    data = message.get("data")
                elif message.get("event") == "start-file":
                    started = True
                elif started and message.get("event") == "playback-restart":
                    restarted = True
                elif started and message.get("event") == "end-file":
                    raise PlaybackError(
                        f"mpv ended playback: {message.get('file_error') or message.get('reason')}"
                    )
        return data

    async def _message(self) -> dict[str, JsonValue]:
        line = await self._reader.readline()
        if not line:
            raise ConnectionError("The local mpv player disconnected.")
        message = json.loads(line)
        if not isinstance(message, dict):
            raise PlaybackError("Expected a JSON object from the local mpv player.")
        return message

    async def play(
        self, url: str, title: str, offset_ms: int, *, speed: float = 1.0
    ) -> None:
        options = {
            "start": str(offset_ms / _MS_PER_SECOND),
            "speed": str(speed),
            "force-media-title": title,
            "pause": "no",
        }
        try:
            await self._command(
                "loadfile", url, "replace", -1, options, wait_for_playback=True
            )
            await self._confirm(url, offset_ms)
        except (ValueError, TimeoutError):
            with suppress(OSError, TimeoutError, ValueError):
                await self._command("stop")
            raise

    async def position(self) -> tuple[str, int]:
        url = await self._command("get_property", "path")
        seconds = await self._command("get_property", "time-pos")
        if (
            not isinstance(url, str)
            or isinstance(seconds, bool)
            or not isinstance(seconds, (int, float))
        ):
            raise PlaybackError("Invalid playback position from the local mpv player.")
        milliseconds = seconds * _MS_PER_SECOND
        if isinstance(milliseconds, float) and not math.isfinite(milliseconds):
            raise PlaybackError("Invalid playback position from the local mpv player.")
        return url, int(milliseconds)

    async def state(self) -> PlayerState:
        if await self._command("get_property", "idle-active"):
            return PlayerState.STOPPED
        if await self._command("get_property", "pause"):
            return PlayerState.PAUSED
        return PlayerState.PLAYING

    async def duration(self) -> int | None:
        try:
            seconds = await self._number("duration")
        except PlaybackError:
            return None
        return int(seconds * _MS_PER_SECOND)

    async def pause(self) -> None:
        await self._command("set_property", "pause", True)

    async def resume(self) -> None:
        await self._command("set_property", "pause", False)

    async def seek(self, offset_ms: int) -> None:
        await self._command("seek", offset_ms / _MS_PER_SECOND, "absolute+exact")

    async def speed(self) -> float:
        return await self._number("speed")

    async def set_speed(self, speed: float) -> None:
        await self._command("set_property", "speed", speed)

    async def volume(self) -> int:
        volume = await self._number("volume")
        return round(volume)

    async def set_volume(self, level: int) -> None:
        await self._command("set_property", "volume", level)


async def _connect_or_launch(
    endpoint: str, *, launch: bool
) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
    try:
        return await _connect(endpoint)
    except (FileNotFoundError, ConnectionRefusedError):
        if not launch:
            raise PlayerNotRunningError(
                "No local Snipcast player is running."
            ) from None
    try:
        player = subprocess.Popen(
            [
                "mpv",
                "--no-config",
                "--idle=once",
                "--no-video",
                "--no-terminal",
                f"--input-ipc-server={endpoint}",
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=sys.platform != "win32",
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        )
    except FileNotFoundError:
        raise PlaybackError(
            "Install mpv 0.38 or newer on the Snipcast host for local playback."
        ) from None
    try:
        async with asyncio.timeout(_START_TIMEOUT_SECONDS):
            while True:
                if player.poll() is not None:
                    raise PlaybackError("mpv exited before opening its control socket.")
                try:
                    return await _connect(endpoint)
                except (FileNotFoundError, ConnectionRefusedError):
                    await asyncio.sleep(_CONNECT_RETRY_SECONDS)
    except BaseException:
        if player.poll() is None:
            player.terminate()
        raise


async def _connect(endpoint: str) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
    if sys.platform == "win32":
        loop = asyncio.get_running_loop()
        if not isinstance(loop, asyncio.ProactorEventLoop):
            raise PlaybackError(
                "Local playback on Windows requires the asyncio Proactor event loop."
            )
        reader = asyncio.StreamReader()
        protocol = asyncio.StreamReaderProtocol(reader)
        transport, _ = await loop.create_pipe_connection(lambda: protocol, endpoint)
        return reader, asyncio.StreamWriter(transport, protocol, reader, loop)
    return await asyncio.open_unix_connection(endpoint)


@asynccontextmanager
async def open_local_output(
    directory: Path, *, launch: bool
) -> AsyncGenerator[LocalOutput]:
    endpoint = str(directory.resolve() / "mpv.sock")
    if sys.platform == "win32":
        digest = hashlib.sha256(os.path.normcase(endpoint).encode()).hexdigest()[:24]
        endpoint = rf"\\.\pipe\snipcast-{digest}"
    reader, writer = await _connect_or_launch(endpoint, launch=launch)
    try:
        yield LocalOutput(reader, writer)
    finally:
        writer.close()
        await writer.wait_closed()
