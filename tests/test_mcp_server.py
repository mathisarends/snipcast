import json
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import AsyncMock

import httpx2
import pytest
from fastapi_canon.testing import running
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.types import TextContent
from sonosify import SonosController, SpeakerClient
from sonosify.models import PositionInfo, SpeakerInfo, TransportInfo
from sonosify.topology import SonosSystem

from snipcast.catalog import Catalog, Snapshot
from snipcast.config import Config
from snipcast.local import LocalOutput
from snipcast.models import Audio, Episode
from snipcast.server import create_app


async def test_voice_tools_over_http(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    episode = Episode(
        id="pilot",
        title="Pilot",
        show_id="lab",
        show_title="The Lab",
        audio=Audio(url="https://lab.example/pilot.mp3", mime_type="audio/mpeg"),
        position_ms=42000,
    )
    snapshot = Snapshot()
    snapshot.tracks(
        "queue", [episode, episode.model_copy(update={"id": "missing", "audio": None})]
    )

    rooms = SonosSystem(
        groups=(),
        speakers=(
            SpeakerInfo(ip="127.0.0.1", room_name="Kitchen"),
            SpeakerInfo(ip="127.0.0.2", room_name="Surround", invisible=True),
        ),
    )
    speaker = AsyncMock(spec=SpeakerClient)
    speaker.get_transport_info.return_value = TransportInfo(state="PLAYING")
    speaker.get_position_info.return_value = PositionInfo(
        track_uri="https://lab.example/pilot.mp3", relative_time="0:00:42"
    )
    resolve_room = AsyncMock(return_value=speaker)
    monkeypatch.setattr(SonosController, "discover", AsyncMock(return_value=rooms))
    monkeypatch.setattr(SonosController, "speaker", resolve_room)

    local = AsyncMock(spec=LocalOutput)
    local.identity = "local"
    local.position.return_value = ("https://lab.example/pilot.mp3", 52000)

    @asynccontextmanager
    async def open_local(
        directory: Path, *, launch: bool
    ) -> AsyncGenerator[LocalOutput]:
        yield local

    monkeypatch.setattr("snipcast.playback.open_local_output", open_local)
    app = create_app(
        Config(data_dir=tmp_path, refresh_minutes=0, default_output="local")
    )
    async with (
        running(app) as services,
        httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app)) as http,
        streamable_http_client("http://localhost/mcp", http_client=http) as streams,
        ClientSession(*streams) as client,
    ):
        catalog = await services.get(Catalog)
        await catalog.replace("snipd", snapshot)
        await client.initialize()
        assert {tool.name for tool in (await client.list_tools()).tools} == {
            "snipcast_browse_episodes",
            "snipcast_list_rooms",
            "snipcast_switch_output",
            "snipcast_pause_output",
            "snipcast_play_episode",
        }
        page = await client.call_tool("snipcast_browse_episodes", {"offset": 1})
        assert page.structured_content == {
            "total": 2,
            "episodes": [
                {
                    "episode_id": "ep:missing",
                    "title": "Pilot",
                    "show_title": "The Lab",
                    "playable": False,
                    "resume_ms": 42000,
                }
            ],
        }
        rooms_result = await client.call_tool("snipcast_list_rooms", {})
        assert rooms_result.structured_content == {"result": ["Kitchen"]}
        for episode_id, code, detail in (
            ("ep:missing", "playback_failed", "No audio for 'Pilot'."),
            ("ep:unknown", "unknown_episode", "Unknown episode ID."),
        ):
            result = await client.call_tool(
                "snipcast_play_episode", {"episode_id": episode_id, "room": "Kitchen"}
            )
            assert result.is_error
            (content,) = result.content
            assert isinstance(content, TextContent)
            problem = json.loads(content.text)
            assert problem["code"] == code
            assert problem["detail"].startswith(detail)
        resolve_room.assert_not_awaited()

        args = {"episode_id": "ep:pilot", "room": "Kitchen"}
        assert not (await client.call_tool("snipcast_play_episode", args)).is_error
        resolve_room.assert_awaited_once_with("Kitchen")
        speaker.play_uri.assert_awaited_once_with(
            "https://lab.example/pilot.mp3", title="Pilot"
        )
        speaker.seek.assert_awaited_once_with("0:00:42")
        assert not (
            await client.call_tool(
                "snipcast_play_episode", {**args, "from_start": True}
            )
        ).is_error
        assert speaker.play_uri.await_count == 2
        assert speaker.seek.await_count == 1

        switched = await client.call_tool(
            "snipcast_switch_output",
            {"source": "sonos:Kitchen", "destination": "local"},
        )
        assert not switched.is_error
        local.play.assert_awaited_once_with(
            "https://lab.example/pilot.mp3", "Pilot", 42000
        )
        speaker.pause.assert_awaited_once()
        paused = await client.call_tool("snipcast_pause_output", {"output": "local"})
        assert not paused.is_error
        local.pause.assert_awaited_once()
        resumed = await client.call_tool(
            "snipcast_play_episode", {"episode_id": "ep:pilot"}
        )
        assert not resumed.is_error
        local.play.assert_awaited_with("https://lab.example/pilot.mp3", "Pilot", 52000)
