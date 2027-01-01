from collections.abc import AsyncGenerator, Mapping
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import httpx2
import pytest
from sonosify import NetworkError, SonosSystem, SpeakerInfo, client, controller

from snipcast.config import Config
from snipcast.features.library.domain import Episode, Snapshot
from snipcast.features.library.domain.models import Audio
from snipcast.features.playback.application.service import PlaybackService
from snipcast.features.playback.domain.errors import (
    PlaybackError,
    SonosUnavailableError,
)
from snipcast.features.playback.domain.models import PlayerState, PlayerStatus
from snipcast.features.playback.infrastructure.outputs import Outputs
from snipcast.server import create_app
from snipcast.storage.catalog import Catalog

URL = "https://example.org/pilot.mp3"


class Player:
    def __init__(self, number: int, name: str):
        self.ip = f"192.0.2.{number}"
        self.name = name
        self.uid = f"RINCON_{number}"
        self.leader = self.uid
        self.state = "STOPPED"
        self.uri = ""
        self.position = "0:00:00"
        self.volume = 20
        self.fail_on = ""
        self.ignore_join = False


class Household:
    def __init__(self):
        self.hall = Player(1, "Hall")
        self.kitchen = Player(2, "Kitchen")
        self.den = Player(3, "Den")
        self.players = [self.hall, self.kitchen, self.den]
        self.commands: list[tuple[str, str]] = []

    async def discover(self, **kwargs: object) -> SonosSystem:
        rooms = tuple(
            SpeakerInfo(ip=p.ip, room_name=p.name, uid=p.uid, coordinator_uid=p.leader)
            for p in self.players
        )
        return SonosSystem(rooms, ())

    async def soap(
        self,
        http: httpx2.AsyncClient,
        endpoint: str,
        urn: str,
        action: str,
        args: Mapping[str, object],
    ) -> dict[str, str]:
        ip = urlsplit(endpoint).hostname
        player = next(p for p in self.players if p.ip == ip)
        if player.fail_on == action:
            raise NetworkError("device unavailable")
        if action == "GetPositionInfo":
            return {
                "TrackURI": player.uri,
                "RelTime": player.position,
                "TrackDuration": "1:00:00",
            }
        if action == "GetGroupVolume":
            return {"CurrentVolume": str(player.volume)}
        if action == "GetTransportInfo":
            return {"CurrentTransportState": player.state}
        self.commands.append((player.name, action))
        match action:
            case "SetAVTransportURI":
                player.uri = str(args["CurrentURI"])
                if player.uri.startswith("x-rincon:") and not player.ignore_join:
                    player.leader = player.uri.removeprefix("x-rincon:")
            case "BecomeCoordinatorOfStandaloneGroup":
                player.leader = player.uid
                player.state = "STOPPED"
            case "Play":
                player.state = "PLAYING"
            case "Pause":
                player.state = "PAUSED_PLAYBACK"
            case "Seek":
                player.position = str(args["Target"])
            case "SetGroupVolume":
                player.volume = int(str(args["DesiredVolume"]))
            case _:
                raise AssertionError(action)
        return {}


@pytest.fixture
def home(monkeypatch: pytest.MonkeyPatch) -> Household:
    house = Household()
    monkeypatch.setattr(controller, "discover", house.discover)
    monkeypatch.setattr(client, "soap_call", house.soap)
    return house


async def test_speakers_are_discovered_without_opening_the_catalog(
    tmp_path: Path, home: Household
) -> None:
    data_dir = tmp_path / "snipcast"
    app = create_app(Config(data_dir=data_dir, refresh_minutes=0))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://bridge"
    ) as client:
        response = await client.get("/speakers")
    assert response.status_code == 200
    assert {room["name"] for room in response.json()} == {"Hall", "Kitchen", "Den"}
    assert not data_dir.exists()


@pytest.fixture
async def remote(tmp_path: Path, home: Household) -> AsyncGenerator[httpx.AsyncClient]:
    catalog = await Catalog.open(tmp_path)
    episode = Episode(
        id="pilot",
        show_id="lab",
        show_title="Lab",
        title="Pilot",
        audio=Audio(url=URL, mime_type="audio/mpeg"),
    )
    snapshot = Snapshot()
    snapshot.tracks("queue", [episode])
    await catalog.replace("snipd", snapshot)
    playback = PlaybackService(catalog, Outputs())
    await playback.play("ep:pilot", "sonos:Hall")
    home.hall.position = "0:23:17"
    home.commands.clear()
    app = create_app(Config(data_dir=tmp_path, refresh_minutes=0))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://bridge"
    ) as remote:
        yield remote


@pytest.fixture
async def path(remote: httpx.AsyncClient) -> str:
    (session,) = (await remote.get("/playback")).json()
    return f"/playback/{session['id']}"


async def test_live_group_membership(
    remote: httpx.AsyncClient, home: Household, path: str
):
    endpoint = f"{path}/outputs"
    response = await remote.put(endpoint, json={"outputs": ["Kitchen", "Hall"]})
    assert response.status_code == 200
    assert response.json() == {
        "id": path.split("/")[-1],
        "episode_id": "ep:pilot",
        "episode": "Pilot",
        "position_ms": 1397000,
        "outputs": ["Hall", "Kitchen"],
        "state": "playing",
    }
    assert (await remote.get("/speakers")).json() == [
        {"name": "Hall", "coordinator": "Hall"},
        {"name": "Kitchen", "coordinator": "Hall"},
        {"name": "Den", "coordinator": "Den"},
    ]
    retry = await remote.put(endpoint, json={"outputs": ["Hall", "Kitchen"]})
    assert retry.json() == response.json()
    assert home.commands == [("Kitchen", "SetAVTransportURI")]
    home.den.leader = home.hall.uid
    changed = await remote.put(endpoint, json={"outputs": ["Hall", "Den"]})
    assert changed.json()["outputs"] == ["Den", "Hall"]
    assert home.commands[-1] == ("Kitchen", "BecomeCoordinatorOfStandaloneGroup")


async def test_move_to_group_member_then_resume(
    remote: httpx.AsyncClient, home: Household, path: str, tmp_path: Path
):
    home.kitchen.leader = home.hall.uid
    response = await remote.put(f"{path}/outputs", json={"outputs": ["Kitchen"]})
    assert response.status_code == 200
    assert response.json()["outputs"] == ["Kitchen"]
    assert home.commands == [
        ("Kitchen", "BecomeCoordinatorOfStandaloneGroup"),
        ("Kitchen", "SetAVTransportURI"),
        ("Kitchen", "Play"),
        ("Kitchen", "Seek"),
        ("Hall", "Pause"),
    ]
    assert home.kitchen.position == "0:23:17"
    assert (await remote.get("/playback")).json() == [response.json()]
    home.kitchen.position = "0:24:09"
    paused = await remote.patch(path, json={"state": "paused"})
    assert paused.json()["state"] == "paused"
    catalog = await Catalog.open(tmp_path)
    item = await catalog.get("ep:pilot")
    assert isinstance(item, Episode) and item.resume_ms == 1449000
    resumed = await remote.patch(path, json={"state": "playing"})
    assert resumed.json()["state"] == "playing"
    assert home.commands[-2:] == [("Kitchen", "Pause"), ("Kitchen", "Play")]


async def test_move_to_two_new_rooms(
    remote: httpx.AsyncClient, home: Household, path: str
):
    response = await remote.put(f"{path}/outputs", json={"outputs": ["Kitchen", "Den"]})
    assert response.json()["outputs"] == ["Den", "Kitchen"]
    assert home.den.leader == home.kitchen.uid
    assert home.commands[-1] == ("Hall", "Pause")
    assert home.kitchen.uri == URL
    assert home.kitchen.position == "0:23:17"


async def test_source_keeps_playing_if_seek_fails(
    remote: httpx.AsyncClient, home: Household, path: str
):
    home.kitchen.fail_on = "Seek"
    response = await remote.put(f"{path}/outputs", json={"outputs": ["Kitchen"]})
    assert response.status_code == 503
    assert home.hall.state == "PLAYING"
    assert home.kitchen.state == "PAUSED_PLAYBACK"
    (session,) = (await remote.get("/playback")).json()
    assert session["outputs"] == ["Hall"]


async def test_switch_keeps_both_outputs_controllable_if_pause_fails(
    remote: httpx.AsyncClient, home: Household, path: str, tmp_path: Path
):
    catalog = await Catalog.open(tmp_path)
    playback = PlaybackService(catalog, Outputs())
    home.hall.fail_on = "Pause"
    with pytest.raises(SonosUnavailableError, match="Could not reach"):
        await playback.switch("sonos:Hall", "sonos:Kitchen")
    sessions = (await remote.get("/playback")).json()
    assert [s["outputs"] for s in sessions] == [["Hall"], ["Kitchen"]]
    home.hall.fail_on = ""
    await playback.switch("sonos:Hall", "sonos:Kitchen")
    (moved,) = (await remote.get("/playback")).json()
    assert moved["outputs"] == ["Kitchen"]
    assert path == f"/playback/{moved['id']}"


async def test_unconfirmed_join_keeps_existing_members(
    remote: httpx.AsyncClient, home: Household, path: str
):
    home.den.leader = home.hall.uid
    home.kitchen.ignore_join = True
    response = await remote.put(
        f"{path}/outputs", json={"outputs": ["Kitchen", "Hall"]}
    )
    assert response.status_code == 409
    assert home.commands == [("Kitchen", "SetAVTransportURI")]
    assert home.den.leader == home.hall.uid


async def test_paused_transfer_cannot_start_playback(
    remote: httpx.AsyncClient, home: Household, path: str
):
    home.hall.state = "PAUSED_PLAYBACK"
    response = await remote.put(f"{path}/outputs", json={"outputs": ["Kitchen"]})
    assert response.status_code == 409
    assert home.commands == []


async def test_another_group_cannot_be_taken_over(
    remote: httpx.AsyncClient, home: Household, path: str
):
    home.den.leader = home.kitchen.uid
    response = await remote.put(f"{path}/outputs", json={"outputs": ["Kitchen"]})
    assert response.status_code == 409
    assert home.commands == []


async def test_transfer_back_to_previous_room(
    remote: httpx.AsyncClient, home: Household, path: str
):
    endpoint = f"{path}/outputs"
    home.den.leader = home.hall.uid
    moved = await remote.put(endpoint, json={"outputs": ["Kitchen"]})
    assert moved.status_code == 200
    home.kitchen.position = "0:25:00"
    back = await remote.put(endpoint, json={"outputs": ["Hall", "Den"]})
    assert back.status_code == 200
    assert home.hall.position == "0:25:00"
    assert home.den.leader == home.hall.uid
    assert home.kitchen.state == "PAUSED_PLAYBACK"


async def test_paused_session_is_not_taken_over(
    remote: httpx.AsyncClient, home: Household, path: str, tmp_path: Path
):
    catalog = await Catalog.open(tmp_path)
    playback = PlaybackService(catalog, Outputs())
    await playback.play("ep:pilot", "sonos:Den")
    await playback.pause("sonos:Den")
    home.commands.clear()
    result = await remote.put(f"{path}/outputs", json={"outputs": ["Hall", "Den"]})
    assert result.status_code == 409
    assert home.commands == []
    assert len((await remote.get("/playback")).json()) == 2


@pytest.mark.parametrize(
    ("rooms", "status"),
    [
        pytest.param([], 422, id="empty"),
        pytest.param([" "], 422, id="blank"),
        pytest.param(["Kitchen", "kitchen"], 409, id="duplicate"),
        pytest.param(["Kitchen", "Hal"], 409, id="no-fuzzy-match"),
        pytest.param(["Kitchen", "Den"], 409, id="busy"),
    ],
)
async def test_invalid_selection_has_no_side_effects(
    remote: httpx.AsyncClient, home: Household, path: str, rooms: list[str], status: int
):
    home.den.state = "PLAYING"
    response = await remote.put(f"{path}/outputs", json={"outputs": rooms})
    assert response.status_code == status
    assert home.commands == []


async def test_stale_session_does_not_control_other_audio(
    remote: httpx.AsyncClient, home: Household, path: str
):
    home.hall.uri = "https://example.org/other.mp3"
    assert (await remote.get("/playback")).json() == []
    assert (await remote.patch(path, json={"state": "paused"})).status_code == 409
    assert (
        await remote.put(f"{path}/outputs", json={"outputs": ["Kitchen"]})
    ).status_code == 409
    assert home.commands == []


async def test_sessions_are_independent_and_expire_on_replay(
    remote: httpx.AsyncClient, home: Household, path: str, tmp_path: Path
):
    playback = PlaybackService(await Catalog.open(tmp_path), Outputs())
    await playback.play("ep:pilot", "sonos:Den")
    sessions = (await remote.get("/playback")).json()
    assert len({s["id"] for s in sessions}) == 2
    assert (await remote.patch(path, json={"state": "paused"})).status_code == 200
    assert home.den.state == "PLAYING"
    await playback.play("ep:pilot", "sonos:Hall")
    assert (await remote.patch(path, json={"state": "paused"})).status_code == 404
    assert home.hall.state == "PLAYING"


async def test_set_rooms_groups_moves_and_ungroups(
    remote: httpx.AsyncClient, home: Household, tmp_path: Path
):
    catalog = await Catalog.open(tmp_path)
    playback = PlaybackService(catalog, Outputs())
    grouped = await playback.set_rooms(["Hall", "Kitchen"])
    assert grouped.outputs == ["Hall", "Kitchen"]
    assert home.commands == [("Kitchen", "SetAVTransportURI")]
    moved = await playback.set_rooms(["Kitchen"], playing_in="kitchen")
    assert moved.outputs == ["Kitchen"]
    assert moved.position_ms == 1397000
    assert (home.hall.state, home.kitchen.state) == ("PAUSED_PLAYBACK", "PLAYING")
    episode = await catalog.get("ep:pilot")
    assert isinstance(episode, Episode) and episode.position_ms == 1397000


async def test_set_rooms_prefers_the_playing_episode(
    remote: httpx.AsyncClient, home: Household, tmp_path: Path
):
    playback = PlaybackService(await Catalog.open(tmp_path), Outputs())
    await playback.play("ep:pilot", "sonos:Den")
    home.commands.clear()
    with pytest.raises(
        PlaybackError, match="playing_in: Den, Hall|playing_in: Hall, Den"
    ):
        await playback.set_rooms(["Hall", "Kitchen"])
    assert home.commands == []
    home.den.state = "PAUSED_PLAYBACK"
    grouped = await playback.set_rooms(["Hall", "Kitchen"])
    assert grouped.outputs == ["Hall", "Kitchen"]
    assert home.den.leader == home.den.uid


async def test_set_rooms_needs_an_active_episode(
    remote: httpx.AsyncClient, home: Household, tmp_path: Path
):
    playback = PlaybackService(await Catalog.open(tmp_path), Outputs())
    with pytest.raises(PlaybackError, match="active in Den"):
        await playback.set_rooms(["Den", "Kitchen"], playing_in="Den")
    home.hall.state = "STOPPED"
    with pytest.raises(PlaybackError, match="Start an episode"):
        await playback.set_rooms(["Hall", "Kitchen"])
    assert home.commands == []


async def test_direct_controls_reach_the_group_coordinator(
    remote: httpx.AsyncClient, home: Household, tmp_path: Path
):
    home.kitchen.leader = home.hall.uid
    catalog = await Catalog.open(tmp_path)
    playback = PlaybackService(catalog, Outputs())
    assert await playback.seek("sonos:Kitchen", by_ms=-17000) == PlayerStatus(
        output="sonos:Kitchen",
        state=PlayerState.PLAYING,
        episode_id="ep:pilot",
        episode="Pilot",
        show="Lab",
        position_ms=1380000,
        duration_ms=3600000,
        speed=1.0,
        volume=20,
    )
    assert await playback.set_volume("sonos:Kitchen", delta=5) == 25
    await playback.pause("sonos:Kitchen")
    assert await playback.resume("sonos:Kitchen") == "Pilot"
    assert home.commands == [
        ("Hall", "Seek"),
        ("Hall", "SetGroupVolume"),
        ("Hall", "Pause"),
        ("Hall", "Play"),
    ]


async def test_resume_restarts_a_stopped_room_at_the_saved_position(
    remote: httpx.AsyncClient, home: Household, tmp_path: Path
):
    catalog = await Catalog.open(tmp_path)
    playback = PlaybackService(catalog, Outputs())
    await playback.pause("sonos:Hall")
    home.hall.state = "STOPPED"
    home.hall.position = "0:00:00"
    stopped = await playback.status("sonos:Hall")
    assert stopped.state == PlayerState.STOPPED
    assert stopped.episode is None
    await playback.resume("sonos:Hall")
    assert home.hall.state == "PLAYING"
    assert home.hall.position == "0:23:17"


async def test_sonos_rejects_other_speeds_before_changing_playback(
    remote: httpx.AsyncClient, home: Household, tmp_path: Path
):
    catalog = await Catalog.open(tmp_path)
    playback = PlaybackService(catalog, Outputs())
    with pytest.raises(PlaybackError, match="normal speed"):
        await playback.play("ep:pilot", "sonos:Hall", speed=1.5)
    with pytest.raises(PlaybackError, match="normal speed"):
        await playback.set_speed("sonos:Hall", 1.5)
    assert home.commands == []


async def test_default_speed_does_not_affect_sonos(
    remote: httpx.AsyncClient, home: Household, tmp_path: Path
):
    catalog = await Catalog.open(tmp_path)
    playback = PlaybackService(catalog, Outputs(), default_speed=1.5)
    await playback.play("ep:pilot", "sonos:Den")
    assert home.den.state == "PLAYING"


async def test_unknown_room_points_to_the_room_list(
    remote: httpx.AsyncClient, home: Household, tmp_path: Path
):
    catalog = await Catalog.open(tmp_path)
    playback = PlaybackService(catalog, Outputs())
    with pytest.raises(PlaybackError, match="list_rooms"):
        await playback.play("ep:pilot", "sonos:Garage")
