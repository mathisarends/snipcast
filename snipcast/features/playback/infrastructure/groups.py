from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager, suppress
from typing import NamedTuple
from xml.etree.ElementTree import ParseError

import httpx2
from sonosify import (
    SonosController,
    SonosifyError,
    SonosSystem,
    SpeakerInfo,
    TransportState,
)

from snipcast.features.playback.application.ports import RoomGroups
from snipcast.features.playback.domain.errors import (
    PlaybackError,
    SonosUnavailableError,
)
from snipcast.features.playback.domain.models import (
    PlaybackSession,
    PlaybackState,
    PlaybackStatus,
    Room,
    require_audio_url,
)

from .sonos import SonosOutput

_STATE_TIMEOUT_SECONDS = 5
_POLL_SECONDS = 0.2
_DEVICE_ERRORS = (SonosifyError, OSError, httpx2.HTTPError, ParseError)


@asynccontextmanager
async def open_groups() -> AsyncGenerator[Groups]:
    try:
        async with SonosController() as controller:
            system = await controller.discover()
            yield Groups(controller, system)
    except _DEVICE_ERRORS as exc:
        raise SonosUnavailableError("Could not reach or control Sonos.") from exc


class _GroupResult(NamedTuple):
    output: str
    status: PlaybackStatus


class Groups(RoomGroups):
    def __init__(self, controller: SonosController, system: SonosSystem) -> None:
        self._controller = controller
        self._system = system

    def rooms(self) -> list[Room]:
        return [
            Room(
                name=room.room_name,
                coordinator=self._system.coordinator_for(room).room_name,
            )
            for room in self._system.speakers
            if not room.invisible
        ]

    async def set_state(
        self, session: PlaybackSession, state: PlaybackState
    ) -> PlaybackStatus:
        current = await self.status(session)
        if current.state == state:
            return current
        output = await self._output(self._leader(session.output))
        if state == PlaybackState.PAUSED:
            await output.pause()
            wanted = TransportState.PAUSED_PLAYBACK
        else:
            await output.speaker.play()
            wanted = TransportState.PLAYING
        async with asyncio.timeout(_STATE_TIMEOUT_SECONDS):
            while True:
                info = await output.speaker.get_transport_info()
                if info.state == wanted:
                    return await self.status(session)
                await asyncio.sleep(_POLL_SECONDS)

    async def regroup(
        self, session: PlaybackSession, names: list[str], occupied: set[str]
    ) -> _GroupResult:
        current = await self.status(session)
        leader = self._leader(session.output)
        members = self._members(leader)
        desired = [self._resolve(name) for name in names]
        if not desired or len(set(desired)) != len(desired):
            raise PlaybackError("Choose one or more distinct Sonos rooms.")
        additions = [room for room in desired if room not in members]
        for room in additions:
            await self._check_available(
                room, require_audio_url(session.episode), occupied
            )
        if leader not in desired:
            if current.state != PlaybackState.PLAYING:
                raise PlaybackError(
                    "Resume playback before moving the group coordinator."
                )
            target = additions[0] if additions else desired[0]
            return await self._transfer(session, target, desired)

        removals = [room for room in members if room not in desired]
        if not additions and not removals:
            return _GroupResult(session.output, current)
        for room in additions:
            follower = await self._controller.speaker(ip=room.ip)
            await follower.join(leader)
        if additions and removals:
            self._system = await self._controller.discover()
            self._check_group(leader, members + additions)
            await self.status(session)
        await self._remove(removals)
        self._system = await self._controller.discover()
        self._check_group(leader, desired)
        status = await self.status(session)
        return _GroupResult(session.output, status)

    async def status(self, session: PlaybackSession) -> PlaybackStatus:
        leader = self._leader(session.output)
        output = await self._output(leader)
        transport = await output.speaker.get_transport_info()
        match transport.state:
            case TransportState.PLAYING:
                state = PlaybackState.PLAYING
            case TransportState.PAUSED_PLAYBACK:
                state = PlaybackState.PAUSED
            case _:
                raise PlaybackError("This episode is no longer playing or paused.")
        url, position = await output.position()
        if url != require_audio_url(session.episode):
            raise PlaybackError("The source has changed to another track.")
        names = [room.room_name for room in self._members(leader)]
        return PlaybackStatus(
            id=session.id,
            episode_id=f"ep:{session.episode.id}",
            episode=session.episode.title,
            position_ms=position,
            state=state,
            outputs=sorted(names),
        )

    async def _transfer(
        self, session: PlaybackSession, target: SpeakerInfo, desired: list[SpeakerInfo]
    ) -> _GroupResult:
        leader = self._leader(session.output)
        remaining = [
            room
            for room in self._members(leader)
            if room != leader and room not in desired
        ]
        if target.coordinator_uid != target.uid:
            await self._remove([target])
            self._system = await self._controller.discover()
            self._check_group(target, [target])
        origin = await self._output(leader)
        destination = await self._output(target)
        source = await self._playing(session)
        url = require_audio_url(session.episode)
        moved = PlaybackSession(session.id, destination.identity, session.episode)
        try:
            await destination.play(url, source.episode, source.position_ms)
            for room in desired:
                if room != target:
                    follower = await self._controller.speaker(ip=room.ip)
                    await follower.join(target)
            self._system = await self._controller.discover()
            if remaining:
                self._check_group(target, desired)
                self._check_group(leader, [leader, *remaining])
                await self._playing(session)
                await self._playing(moved)
                await self._remove(remaining)
                self._system = await self._controller.discover()
            self._check_group(leader, [leader])
            self._check_group(target, desired)
            status = await self._playing(moved)
            await self._playing(session)
            await origin.pause()
        except (PlaybackError, *_DEVICE_ERRORS):
            with suppress(PlaybackError, *_DEVICE_ERRORS):
                self._leader(destination.identity)
                if (await destination.position())[0] == url:
                    await destination.pause()
            raise
        return _GroupResult(destination.identity, status)

    async def _playing(self, session: PlaybackSession) -> PlaybackStatus:
        status = await self.status(session)
        if status.state != PlaybackState.PLAYING:
            raise PlaybackError("Playback changed during the transfer.")
        return status

    async def _remove(self, rooms: list[SpeakerInfo]) -> None:
        for room in rooms:
            follower = await self._controller.speaker(ip=room.ip)
            await follower.unjoin()

    async def _check_available(
        self, room: SpeakerInfo, url: str, occupied: set[str]
    ) -> None:
        if (
            not room.uid
            or room.coordinator_uid != room.uid
            or len(self._members(room)) != 1
        ):
            raise PlaybackError(f"{room.room_name} belongs to another group.")
        output = await self._output(room)
        transport = await output.speaker.get_transport_info()
        if transport.state in {TransportState.NO_MEDIA_PRESENT, TransportState.STOPPED}:
            return
        if (
            transport.state == TransportState.PAUSED_PLAYBACK
            and output.identity not in occupied
        ):
            if (await output.position())[0] == url:
                return
        raise PlaybackError(f"{room.room_name} is busy.")

    def _check_group(self, leader: SpeakerInfo, desired: list[SpeakerInfo]) -> None:
        actual = {room.uid for room in self._members(leader)}
        if actual != {room.uid for room in desired}:
            raise PlaybackError(
                "Sonos did not confirm the requested group. Refresh playback."
            )

    def _leader(self, output: str) -> SpeakerInfo:
        for room in self._system.speakers:
            if (
                f"sonos:{room.ip}" == output
                and room.uid
                and room.coordinator_uid == room.uid
            ):
                return room
        raise PlaybackError(
            "The Sonos group coordinator has changed or is unavailable."
        )

    def _members(self, leader: SpeakerInfo) -> list[SpeakerInfo]:
        return [
            room
            for room in self._system.speakers
            if not room.invisible and room.coordinator_uid == leader.uid
        ]

    def _resolve(self, name: str) -> SpeakerInfo:
        matches = [
            room
            for room in self._system.speakers
            if not room.invisible and room.room_name.casefold() == name.casefold()
        ]
        if len(matches) != 1:
            raise PlaybackError(f"Unknown or ambiguous Sonos room: {name}.")
        return matches[0]

    async def _output(self, room: SpeakerInfo) -> SonosOutput:
        speaker = await self._controller.speaker(ip=room.ip)
        return SonosOutput(speaker, f"sonos:{room.ip}")
