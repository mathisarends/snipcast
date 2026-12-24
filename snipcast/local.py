"""Control the private mpv instance shared by CLI and server for one library."""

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

from .models import PlaybackError


class LocalOutput:
    identity = "local"

    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        self._reader = reader
        self._writer = writer

    async def _message(self) -> dict[str, JsonValue]:
        line = await self._reader.readline()
        if not line:
            raise ConnectionError("The local mpv player disconnected.")
        message = json.loads(line)
        if not isinstance(message, dict):
            raise PlaybackError("Expected a JSON object from the local mpv player.")
        return message

    async def _command(
        self, *args: object, wait_for_playback: bool = False
    ) -> JsonValue:
        self._writer.write(json.dumps({"command": args}).encode() + b"\n")
        await self._writer.drain()
        # mpv acknowledges loadfile independently of media loading. Events can
        # arrive on either side of the command reply on the same connection.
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

    async def play(self, url: str, title: str, offset_ms: int) -> None:
        options = {
            "start": str(offset_ms / 1000),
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

    async def position(self) -> tuple[str, int]:
        url = await self._command("get_property", "path")
        seconds = await self._command("get_property", "time-pos")
        if (
            not isinstance(url, str)
            or isinstance(seconds, bool)
            or not isinstance(seconds, (int, float))
        ):
            raise PlaybackError("Invalid playback position from the local mpv player.")
        milliseconds = seconds * 1000
        if isinstance(milliseconds, float) and not math.isfinite(milliseconds):
            raise PlaybackError("Invalid playback position from the local mpv player.")
        return url, int(milliseconds)

    async def pause(self) -> None:
        await self._command("set_property", "pause", True)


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
    try:
        reader, writer = await _connect(endpoint)
    except (FileNotFoundError, ConnectionRefusedError):
        if not launch:
            raise PlaybackError("No local Snipcast player is running.") from None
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
                creationflags=subprocess.CREATE_NO_WINDOW
                if sys.platform == "win32"
                else 0,
            )
        except FileNotFoundError:
            raise PlaybackError(
                "Install mpv 0.38 or newer on the Snipcast host for local playback."
            ) from None
        try:
            async with asyncio.timeout(8):
                while True:
                    if player.poll() is not None:
                        raise PlaybackError(
                            "mpv exited before opening its control socket."
                        )
                    try:
                        reader, writer = await _connect(endpoint)
                        break
                    except (FileNotFoundError, ConnectionRefusedError):
                        await asyncio.sleep(0.05)
        except BaseException:
            if player.poll() is None:
                player.terminate()
            raise
    try:
        yield LocalOutput(reader, writer)
    finally:
        writer.close()
        await writer.wait_closed()
