import asyncio
import json
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from snipcast.features.playback.domain.errors import PlayerNotRunningError
from snipcast.features.playback.infrastructure import outputs
from snipcast.features.playback.infrastructure.local import LocalOutput


class Mpv:
    def __init__(self) -> None:
        self.running = False
        self.properties: dict[str, object] = {}

    def start(self) -> None:
        self.running = True
        self.properties = {"idle-active": True, "volume": 100.0}

    def quit(self) -> None:
        self.running = False

    def connect(self) -> LocalOutput:
        reader = asyncio.StreamReader()
        writer = MagicMock(spec=asyncio.StreamWriter)

        def write(line: bytes) -> None:
            for reply in self._replies(*json.loads(line)["command"]):
                reader.feed_data(json.dumps(reply).encode() + b"\n")

        writer.write.side_effect = write
        return LocalOutput(reader, writer)

    def _replies(self, command: str, *args: object) -> list[dict[str, object]]:
        match command, args:
            case "get_property", (str(name),) if name in self.properties:
                return [{"error": "success", "data": self.properties[name]}]
            case "get_property", _:
                return [{"error": "property unavailable"}]
            case "set_property", (str(name), value):
                self.properties[name] = value
            case "seek", (position, "absolute+exact"):
                self.properties["time-pos"] = position
            case "loadfile", (url, "replace", -1, dict(options)):
                self.properties |= {
                    "idle-active": False,
                    "path": url,
                    "time-pos": float(options["start"]),
                    "speed": float(options["speed"]),
                    "pause": options["pause"] == "yes",
                    "duration": 600.0,
                }
                return [
                    {"error": "success"},
                    {"event": "start-file"},
                    {"event": "playback-restart"},
                ]
            case _:
                raise AssertionError(command)
        return [{"error": "success"}]


@pytest.fixture
def mpv(monkeypatch: pytest.MonkeyPatch) -> Mpv:
    player = Mpv()

    @asynccontextmanager
    async def open_local(
        directory: Path, *, launch: bool
    ) -> AsyncGenerator[LocalOutput]:
        if not player.running:
            if not launch:
                raise PlayerNotRunningError("No local Snipcast player is running.")
            player.start()
        yield player.connect()

    monkeypatch.setattr(outputs, "open_local_output", open_local)
    return player


@pytest.fixture
def local_player(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AsyncMock:
    local = AsyncMock(spec=LocalOutput)
    local.identity = "local"

    @asynccontextmanager
    async def open_local(
        directory: Path, *, launch: bool
    ) -> AsyncGenerator[LocalOutput]:
        assert directory == tmp_path
        yield local

    monkeypatch.setattr(outputs, "open_local_output", open_local)
    return local
