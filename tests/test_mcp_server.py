from pathlib import Path
from unittest.mock import AsyncMock

import httpx2
import pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sonosify import SonosController, SpeakerClient
from sonosify.models import SpeakerInfo
from sonosify.topology import SonosSystem

from snipcast.catalog import Catalog, Snapshot
from snipcast.config import Config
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
    catalog = await Catalog.open(tmp_path)
    await catalog.replace("snipd", snapshot)

    rooms = SonosSystem(
        groups=(),
        speakers=(
            SpeakerInfo(ip="127.0.0.1", room_name="Kitchen"),
            SpeakerInfo(ip="127.0.0.2", room_name="Surround", invisible=True),
        ),
    )
    speaker = AsyncMock(spec=SpeakerClient)
    resolve_room = AsyncMock(return_value=speaker)
    monkeypatch.setattr(SonosController, "discover", AsyncMock(return_value=rooms))
    monkeypatch.setattr(SonosController, "speaker", resolve_room)

    app = create_app(Config(data_dir=tmp_path, refresh_minutes=0))
    async with (
        app.router.lifespan_context(app),
        httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app)) as http,
        streamable_http_client("http://localhost/mcp", http_client=http) as streams,
        ClientSession(*streams) as client,
    ):
        await client.initialize()
        assert {tool.name for tool in (await client.list_tools()).tools} == {
            "snipcast_browse_episodes",
            "snipcast_list_rooms",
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
        for episode_id in ("ep:missing", "ep:unknown"):
            result = await client.call_tool(
                "snipcast_play_episode", {"episode_id": episode_id, "room": "Kitchen"}
            )
            assert result.is_error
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
