import asyncio
import json
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest
from sonosify import SonosController, SpeakerClient
from sonosify.models import PositionInfo, TransportInfo

from snipcast.catalog import Catalog, Snapshot
from snipcast.cli import arguments, run
from snipcast.config import Config
from snipcast.local import LocalOutput
from snipcast.models import Audio, Episode
from snipcast.playback import PlaybackService

URL = "https://example.org/episode.mp3"


async def test_switch_between_cli_and_service(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    config = Config(data_dir=tmp_path, default_output="local")
    catalog = await Catalog.open(tmp_path)
    episode = Episode(
        id="pilot",
        show_id="lab",
        show_title="Lab",
        title="Pilot",
        audio=Audio(url=URL, mime_type="audio/mpeg"),
        position_ms=42000,
    )
    snapshot = Snapshot()
    snapshot.tracks("queue", [episode])
    await catalog.replace("snipd", snapshot)

    local = AsyncMock(spec=LocalOutput)
    local.identity = "local"
    local.position.return_value = (URL, 61123)

    @asynccontextmanager
    async def open_local(
        directory: Path, *, launch: bool
    ) -> AsyncGenerator[LocalOutput]:
        assert directory == tmp_path
        yield local

    monkeypatch.setattr("snipcast.playback.open_local_output", open_local)
    speaker = AsyncMock(spec=SpeakerClient)
    speaker.ip = "192.0.2.1"
    speaker.get_transport_info.return_value = TransportInfo(state="PLAYING")
    speaker.get_position_info.return_value = PositionInfo(
        track_uri=URL, relative_time="0:01:01"
    )
    monkeypatch.setattr(SonosController, "speaker", AsyncMock(return_value=speaker))

    await run(arguments().parse_args(["play", "ep:pilot"]), config)
    local.play.assert_awaited_once_with(URL, "Pilot", 42000)
    playback = PlaybackService(catalog)
    with pytest.raises(ValueError, match="same output"):
        await playback.switch("local", "local")
    local.pause.assert_not_awaited()
    speaker.get_transport_info.side_effect = TimeoutError
    with pytest.raises(ValueError, match="confirming"):
        await playback.switch("local", "sonos:Kitchen")
    local.pause.assert_not_awaited()
    speaker.get_transport_info.side_effect = None
    await run(
        arguments().parse_args(["switch", "--from", "local", "--to", "sonos:Kitchen"]),
        config,
    )
    speaker.seek.assert_awaited_with("0:01:01")
    local.pause.assert_awaited_once()
    item = await catalog.get("ep:pilot")
    assert isinstance(item, Episode) and item.position_ms == 61123

    speaker.get_position_info.return_value = PositionInfo(
        track_uri="unrelated", relative_time="0:01:05"
    )
    with pytest.raises(ValueError, match="changed"):
        await playback.switch("sonos-ip:192.0.2.1", "local")
    speaker.pause.assert_not_awaited()
    speaker.get_position_info.return_value = PositionInfo(
        track_uri=URL, relative_time="0:01:05"
    )
    await playback.switch("sonos-ip:192.0.2.1", "local")
    local.play.assert_awaited_with(URL, "Pilot", 65000)
    speaker.pause.assert_awaited_once()


@pytest.mark.parametrize("reply_first", [True, False])
async def test_mpv_waits_for_playback_and_checks_seek(reply_first: bool):
    reader = asyncio.StreamReader()
    reply = b'{"error":"success"}\n'
    events = b'{"event":"start-file"}\n{"event":"playback-restart"}\n'
    reader.feed_data(reply + events if reply_first else events + reply)
    reader.feed_data(b'{"error":"success","data":"https://example.org/episode.mp3"}\n')
    reader.feed_data(b'{"error":"success","data":0}\n' + reply)
    writer = MagicMock(spec=asyncio.StreamWriter)
    local = LocalOutput(reader, writer)
    with pytest.raises(ValueError, match="playback position"):
        await local.play(URL, "Pilot", 42000)
    assert b'"stop"' in writer.write.call_args.args[0]


async def test_mpv_reads_fractional_seconds_as_milliseconds():
    reader = asyncio.StreamReader()
    reader.feed_data(b'{"error":"success","data":"https://example.org/episode.mp3"}\n')
    reader.feed_data(b'{"error":"success","data":18.25}\n')
    local = LocalOutput(reader, MagicMock(spec=asyncio.StreamWriter))
    assert await local.position() == (URL, 18250)


@pytest.mark.parametrize("seconds", [None, False, "12", 1e308])
async def test_mpv_rejects_invalid_positions(seconds):
    reader = asyncio.StreamReader()
    reader.feed_data(b'{"error":"success","data":"https://example.org/episode.mp3"}\n')
    reader.feed_data(json.dumps({"error": "success", "data": seconds}).encode() + b"\n")
    local = LocalOutput(reader, MagicMock(spec=asyncio.StreamWriter))
    with pytest.raises(ValueError, match="Invalid playback position"):
        await local.position()


async def test_mpv_rejects_non_object_messages():
    reader = asyncio.StreamReader()
    reader.feed_data(b"[]\n")
    local = LocalOutput(reader, MagicMock(spec=asyncio.StreamWriter))
    with pytest.raises(ValueError, match="JSON object"):
        await local.pause()
