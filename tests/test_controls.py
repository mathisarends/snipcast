from pathlib import Path

import pytest
from conftest import Mpv

from snipcast.features.library.domain import Episode, Snapshot
from snipcast.features.library.domain.models import Audio
from snipcast.features.playback.application.service import PlaybackService
from snipcast.features.playback.domain.errors import (
    PlaybackError,
    PlayerNotRunningError,
)
from snipcast.features.playback.domain.models import PlayerState, PlayerStatus
from snipcast.features.playback.infrastructure.outputs import Outputs
from snipcast.storage.catalog import Catalog

OTHER_URL = "https://example.org/other.mp3"


@pytest.fixture
async def catalog(tmp_path: Path) -> Catalog:
    episode = Episode(
        id="pilot",
        show_id="lab",
        show_title="Lab",
        title="Pilot",
        audio=Audio(url="https://example.org/pilot.mp3", mime_type="audio/mpeg"),
        position_ms=42000,
    )
    snapshot = Snapshot()
    snapshot.tracks("queue", [episode])
    catalog = await Catalog.open(tmp_path)
    await catalog.replace("snipd", snapshot)
    return catalog


@pytest.fixture
async def playback(catalog: Catalog, mpv: Mpv) -> PlaybackService:
    service = PlaybackService(catalog, Outputs(), default_speed=1.25)
    await service.play("ep:pilot", "local")
    return service


async def test_status_of_a_local_episode(playback: PlaybackService):
    assert await playback.status("local") == PlayerStatus(
        output="local",
        state=PlayerState.PLAYING,
        episode_id="ep:pilot",
        episode="Pilot",
        show="Lab",
        position_ms=42000,
        duration_ms=600000,
        speed=1.25,
        volume=100,
    )


async def test_status_without_a_player(playback: PlaybackService, mpv: Mpv):
    mpv.quit()
    stopped = PlayerStatus(output="local", state=PlayerState.STOPPED)
    assert await playback.status("local") == stopped


async def test_status_omits_unrelated_audio(playback: PlaybackService, mpv: Mpv):
    mpv.properties["path"] = OTHER_URL
    other = PlayerStatus(output="local", state=PlayerState.PLAYING, volume=100)
    assert await playback.status("local") == other


async def test_status_without_a_known_duration(playback: PlaybackService, mpv: Mpv):
    del mpv.properties["duration"]
    status = await playback.status("local")
    assert status.position_ms == 42000
    assert status.duration_ms is None


async def test_speed_changes_only_the_current_episode(playback: PlaybackService):
    status = await playback.set_speed("local", 2)
    assert status.speed == 2
    await playback.play("ep:pilot", "local")
    status = await playback.status("local")
    assert status.speed == 1.25


async def test_play_at_a_chosen_speed(playback: PlaybackService):
    await playback.play("ep:pilot", "local", speed=1.5)
    status = await playback.status("local")
    assert status.speed == 1.5


@pytest.mark.parametrize(
    ("to_ms", "by_ms", "expected"),
    [
        pytest.param(90000, None, 90000, id="exact"),
        pytest.param(0, None, 0, id="start"),
        pytest.param(None, 30000, 72000, id="forward"),
        pytest.param(None, -60000, 0, id="back-to-start"),
    ],
)
async def test_seek_moves_and_saves_the_position(
    playback: PlaybackService,
    catalog: Catalog,
    to_ms: int | None,
    by_ms: int | None,
    expected: int,
):
    moved = await playback.seek("local", to_ms=to_ms, by_ms=by_ms)
    assert moved.position_ms == expected
    assert await playback.status("local") == moved
    episode = await catalog.get("ep:pilot")
    assert isinstance(episode, Episode) and episode.position_ms == expected


@pytest.mark.parametrize(
    ("to_ms", "by_ms", "message"),
    [
        pytest.param(600000, None, "before the end", id="past-the-end"),
        pytest.param(None, None, "Choose either", id="neither"),
        pytest.param(1000, 1000, "Choose either", id="both"),
    ],
)
async def test_invalid_seek_keeps_the_position(
    playback: PlaybackService, to_ms: int | None, by_ms: int | None, message: str
):
    with pytest.raises(PlaybackError, match=message):
        await playback.seek("local", to_ms=to_ms, by_ms=by_ms)
    status = await playback.status("local")
    assert status.position_ms == 42000


@pytest.mark.parametrize(
    ("level", "delta", "expected"),
    [
        pytest.param(30, None, 30, id="exact"),
        pytest.param(None, -15, 85, id="quieter"),
        pytest.param(None, 10, 100, id="maximum"),
        pytest.param(0, None, 0, id="silent"),
    ],
)
async def test_volume(
    playback: PlaybackService, level: int | None, delta: int | None, expected: int
):
    assert await playback.set_volume("local", level=level, delta=delta) == expected
    status = await playback.status("local")
    assert status.volume == expected


async def test_resume_continues_a_paused_episode(playback: PlaybackService, mpv: Mpv):
    mpv.properties["time-pos"] = 61.5
    await playback.set_speed("local", 2)
    await playback.pause("local")
    paused = await playback.status("local")
    assert paused.state == PlayerState.PAUSED
    assert await playback.resume("local") == "Pilot"
    status = await playback.status("local")
    assert status.state == PlayerState.PLAYING
    assert (status.position_ms, status.speed) == (61500, 2)


async def test_resume_restarts_the_last_episode_after_the_player_quit(
    playback: PlaybackService, mpv: Mpv
):
    await playback.seek("local", to_ms=90000)
    mpv.quit()
    assert await playback.resume("local") == "Pilot"
    status = await playback.status("local")
    assert (status.position_ms, status.speed) == (90000, 1.25)


async def test_resume_leaves_unrelated_audio_alone(playback: PlaybackService, mpv: Mpv):
    mpv.properties |= {"path": OTHER_URL, "pause": True}
    with pytest.raises(PlaybackError, match="another track"):
        await playback.resume("local")
    assert mpv.properties["pause"] is True


async def test_resume_without_an_earlier_episode_starts_no_player(
    catalog: Catalog, mpv: Mpv
):
    with pytest.raises(PlayerNotRunningError, match="No local"):
        await PlaybackService(catalog, Outputs()).resume("local")
    assert not mpv.running
