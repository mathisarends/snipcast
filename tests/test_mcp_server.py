import copy
import json
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import AsyncMock

import httpx2
import pytest
from conftest import Mpv
from fastapi import FastAPI
from fastapi_canon.testing import running
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.types import CallToolResult, TextContent
from sonosify import SonosController, SpeakerClient
from sonosify.models import PositionInfo, SpeakerInfo, TransportInfo
from sonosify.topology import SonosSystem

from snipcast.config import Config
from snipcast.features.library.application.service import LibrarySync
from snipcast.features.library.domain import Episode, Folder, Snapshot
from snipcast.features.library.domain.models import Audio
from snipcast.server import create_app
from snipcast.storage.catalog import Catalog


@asynccontextmanager
async def connect(app: FastAPI, snapshot: Snapshot) -> AsyncGenerator[ClientSession]:
    async with (
        running(app) as services,
        httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app)) as http,
        streamable_http_client("http://localhost/mcp", http_client=http) as streams,
        ClientSession(*streams) as client,
    ):
        catalog = await services.get(Catalog)
        await catalog.replace("snipd", snapshot)
        await client.initialize()
        yield client


def problem(result: CallToolResult) -> dict[str, str]:
    assert result.is_error
    (content,) = result.content
    assert isinstance(content, TextContent)
    return json.loads(content.text)


async def test_browse_search_and_control_an_episode(tmp_path: Path, mpv: Mpv):
    episode = Episode(
        id="pilot",
        title="Pilot",
        show_id="lab",
        show_title="The Lab",
        audio=Audio(url="https://lab.example/pilot.mp3", mime_type="audio/mpeg"),
    )
    snapshot = Snapshot()
    snapshot.folder(Folder(id="shows", title="Followed podcasts"), "root")
    snapshot.folder(Folder(id="show:lab", title="The Lab"), "shows")
    snapshot.tracks("show:lab", [episode])
    config = Config(data_dir=tmp_path, refresh_minutes=0, default_output="local")
    async with connect(create_app(config), snapshot) as client:
        shows = await client.call_tool("snipcast_list_shows", {})
        assert shows.structured_content == {
            "total": 1,
            "shows": [{"collection": "show:lab", "title": "The Lab"}],
        }
        page = await client.call_tool(
            "snipcast_browse_episodes", {"collection": "show:lab"}
        )
        assert page.structured_content == {
            "total": 1,
            "episodes": [
                {
                    "episode_id": "ep:pilot",
                    "title": "Pilot",
                    "show_title": "The Lab",
                    "playable": True,
                    "resume_ms": 0,
                }
            ],
        }
        found = await client.call_tool("snipcast_search_episodes", {"query": "lab"})
        assert found.structured_content == page.structured_content
        unknown = await client.call_tool(
            "snipcast_browse_episodes", {"collection": "show:gone"}
        )
        assert problem(unknown)["code"] == "unknown_collection"

        await client.call_tool(
            "snipcast_play_episode", {"episode_id": "ep:pilot", "speed": 1.5}
        )
        await client.call_tool("snipcast_seek", {"position_seconds": 90})
        volume = await client.call_tool("snipcast_set_volume", {"delta": -40})
        assert volume.structured_content == {"result": 60}
        await client.call_tool("snipcast_pause_output", {})
        await client.call_tool("snipcast_set_speed", {"speed": 2})
        status = await client.call_tool("snipcast_get_playback", {})
        assert status.structured_content == {
            "output": "local",
            "state": "paused",
            "episode_id": "ep:pilot",
            "episode": "Pilot",
            "show": "The Lab",
            "position_ms": 90000,
            "duration_ms": 600000,
            "speed": 2.0,
            "volume": 60,
        }
        await client.call_tool("snipcast_resume_output", {})
        assert mpv.properties["pause"] is False
        ambiguous = await client.call_tool(
            "snipcast_seek", {"position_seconds": 1, "delta_seconds": 1}
        )
        assert problem(ambiguous)["code"] == "playback_failed"


async def test_sync_tool_explains_how_to_sign_in(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    app = create_app(Config(data_dir=tmp_path, refresh_minutes=0))
    async with connect(app, Snapshot()) as client:
        result = await client.call_tool("snipcast_sync_library", {})
    error = problem(result)
    assert error["code"] == "sign_in_required"
    assert "/login" in error["detail"]
    records = [json.loads(line) for line in capsys.readouterr().err.splitlines()]
    (call,) = [row for row in records if row["event"] == "mcp.tool.completed"]
    assert call["operation"] == "snipcast_sync_library"
    assert call["problem_code"] == "sign_in_required"
    assert call["request_id"]


async def test_sync_tool_reports_missing_audio(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    silent = Episode(id="silent", title="Silent", show_id="lab", show_title="The Lab")
    audio = Audio(url="https://lab.example/pilot.mp3", mime_type="audio/mpeg")
    ready = copy.replace(silent, id="ready", audio=audio)
    imported = AsyncMock(spec=LibrarySync.sync_library, return_value=[silent, ready])
    monkeypatch.setattr(LibrarySync, "sync_library", imported)
    app = create_app(Config(data_dir=tmp_path, refresh_minutes=0))
    async with connect(app, Snapshot()) as client:
        result = await client.call_tool("snipcast_sync_library", {})
    assert result.structured_content == {
        "episodes": 2,
        "playable": 1,
        "missing_audio": [{"show_id": "lab", "show_title": "The Lab"}],
    }


async def test_voice_tools_over_http(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, local_player: AsyncMock
):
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

    local_player.position.return_value = ("https://lab.example/pilot.mp3", 52000)
    app = create_app(
        Config(data_dir=tmp_path, refresh_minutes=0, default_output="local")
    )
    async with connect(app, snapshot) as client:
        assert {tool.name for tool in (await client.list_tools()).tools} == {
            "snipcast_browse_episodes",
            "snipcast_get_playback",
            "snipcast_list_rooms",
            "snipcast_list_shows",
            "snipcast_resume_output",
            "snipcast_search_episodes",
            "snipcast_seek",
            "snipcast_sync_library",
            "snipcast_set_rooms",
            "snipcast_set_speed",
            "snipcast_set_volume",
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
            error = problem(result)
            assert error["code"] == code
            assert error["detail"].startswith(detail)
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
        local_player.play.assert_awaited_once_with(
            "https://lab.example/pilot.mp3", "Pilot", 42000, speed=1.0
        )
        speaker.pause.assert_awaited_once()
        paused = await client.call_tool("snipcast_pause_output", {"output": "local"})
        assert not paused.is_error
        local_player.pause.assert_awaited_once()
        resumed = await client.call_tool(
            "snipcast_play_episode", {"episode_id": "ep:pilot"}
        )
        assert not resumed.is_error
        local_player.play.assert_awaited_with(
            "https://lab.example/pilot.mp3", "Pilot", 52000, speed=1.0
        )
        local_only = await client.call_tool(
            "snipcast_set_rooms", {"rooms": ["Kitchen"]}
        )
        error = problem(local_only)
        assert error["code"] == "playback_failed"
        assert error["detail"].startswith("Start an episode in a Sonos room")
