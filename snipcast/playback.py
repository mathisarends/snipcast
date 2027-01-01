import copy
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import NamedTuple, Protocol

from filelock import AsyncFileLock

from .catalog import Catalog
from .groups import Groups, open_groups
from .local import open_local_output
from .models import (
    Episode,
    PlaybackError,
    PlaybackSession,
    PlaybackState,
    PlaybackStatus,
    PlayedItem,
    PlayerNotRunningError,
    PlayerState,
    PlayerStatus,
    UnknownSessionError,
)
from .sonos import open_sonos_output
from .sonos import play_episode as play_episode


class PlaybackOutput(Protocol):
    identity: str

    async def play(
        self, url: str, title: str, offset_ms: int, *, speed: float = 1.0
    ) -> None: ...
    async def position(self) -> tuple[str, int]: ...
    async def state(self) -> PlayerState: ...
    async def duration(self) -> int | None: ...
    async def pause(self) -> None: ...
    async def resume(self) -> None: ...
    async def seek(self, offset_ms: int) -> None: ...
    async def speed(self) -> float: ...
    async def set_speed(self, speed: float) -> None: ...
    async def volume(self) -> int: ...
    async def set_volume(self, level: int) -> None: ...


def select_output(output: str | None, room: str | None, default: str | None) -> str:
    if room is not None:
        if output is not None:
            raise PlaybackError("Choose either a room or an output.")
        return f"sonos:{room}"
    if output is None:
        output = default
    if not output:
        raise PlaybackError("Choose an output, e.g. local or sonos:Kitchen.")
    return output


class _CurrentTrack(NamedTuple):
    session: PlaybackSession
    url: str
    position_ms: int


class PlaybackService:
    def __init__(self, catalog: Catalog, *, default_speed: float = 1.0):
        self._catalog = catalog
        self._default_speed = default_speed
        self.directory = catalog.path.parent
        self._lock = AsyncFileLock(self.directory / "playback.lock", timeout=45)

    @asynccontextmanager
    async def _open(
        self, target: str, *, launch: bool = False
    ) -> AsyncGenerator[PlaybackOutput]:
        if target == "local":
            async with open_local_output(self.directory, launch=launch) as local:
                yield local
            return
        kind, _, name = target.partition(":")
        if kind not in {"sonos", "sonos-ip"} or not name.strip():
            raise PlaybackError("Choose local, sonos:NAME or sonos-ip:ADDRESS.")
        async with open_sonos_output(kind, name.strip()) as sonos:
            yield sonos

    async def play(
        self,
        episode_id: str,
        target: str,
        *,
        from_start: bool = False,
        speed: float | None = None,
    ) -> str:
        async with self._lock:
            episode = await self._episode(episode_id)
            url = episode.require_audio_url()
            offset = 0 if from_start else episode.resume_ms
            if speed is None:
                speed = self._speed_for(target)
            async with self._open(target, launch=True) as output:
                await output.play(url, episode.title, offset, speed=speed)
                await self._catalog.set_output_episode(output.identity, episode_id)
        return episode.title

    async def resume(self, target: str) -> str:
        async with self._lock:
            sessions = await self._catalog.sessions()
            launch = any(session.output == target for session in sessions)
            async with self._open(target, launch=launch) as output:
                if await output.state() != PlayerState.STOPPED:
                    current = await self._current(output)
                    await output.resume()
                    return current.session.episode.title
                session = await self._session(output)
                episode = await self._episode(f"ep:{session.episode.id}")
                await output.play(
                    episode.require_audio_url(),
                    episode.title,
                    episode.resume_ms,
                    speed=self._speed_for(target),
                )
                return episode.title

    async def status(self, target: str) -> PlayerStatus:
        async with self._lock:
            try:
                async with self._open(target) as output:
                    return await self._status(output, target)
            except PlayerNotRunningError:
                return PlayerStatus(output=target, state=PlayerState.STOPPED)

    async def seek(
        self, target: str, *, to_ms: int | None = None, by_ms: int | None = None
    ) -> PlayerStatus:
        async with self._lock, self._open(target) as output:
            session, _, position = await self._current(output)
            position = _change(position, to=to_ms, by=by_ms)
            duration = await output.duration()
            if duration is not None and position >= duration:
                raise PlaybackError("Choose a position before the end of the episode.")
            await output.seek(position)
            await self._save(session.episode, position)
            status = await self._status(output, target)
            return copy.replace(status, position_ms=position)

    async def set_speed(self, target: str, speed: float) -> PlayerStatus:
        async with self._lock, self._open(target) as output:
            await self._current(output)
            await output.set_speed(speed)
            return await self._status(output, target)

    async def set_volume(
        self, target: str, *, level: int | None = None, delta: int | None = None
    ) -> int:
        async with self._lock, self._open(target) as output:
            current = await output.volume()
            volume = min(100, _change(current, to=level, by=delta))
            await output.set_volume(volume)
            return volume

    async def pause(self, target: str) -> str:
        async with self._lock, self._open(target) as output:
            session, _, position = await self._current(output)
            await output.pause()
            await self._save(session.episode, position)
            return session.episode.title

    async def switch(self, source: str, target: str) -> str:
        async with self._lock, self._open(source) as origin:
            session, url, position = await self._current(origin)
            episode = session.episode
            async with self._open(target, launch=True) as destination:
                if origin.identity == destination.identity:
                    raise PlaybackError("Both targets refer to the same output.")
                speed = self._speed_for(target)
                await destination.play(url, episode.title, position, speed=speed)
                await self._catalog.set_output_episode(
                    destination.identity, f"ep:{episode.id}"
                )
                if (await origin.position())[0] != url:
                    raise PlaybackError(
                        "The destination started, but the source track changed."
                    )
                await origin.pause()
                await self._catalog.move_session(session, destination.identity)
                await self._save(episode, position)
        return episode.title

    async def sessions(self) -> list[PlaybackStatus]:
        async with self._lock:
            sessions = await self._catalog.sessions()
            sonos = [s for s in sessions if s.output.startswith("sonos:")]
            if not sonos:
                return []
            async with open_groups() as groups:
                return await _active(groups, sonos)

    async def set_outputs(self, session_id: str, outputs: list[str]) -> PlaybackStatus:
        async with self._lock:
            sessions = await self._catalog.sessions()
            session = _sonos_session(sessions, session_id)
            occupied = {s.output for s in sessions}
            async with open_groups() as groups:
                target, status = await groups.set_outputs(session, outputs, occupied)
            return await self._regrouped(session, target, status)

    async def set_rooms(
        self, rooms: list[str], *, playing_in: str | None = None
    ) -> PlaybackStatus:
        async with self._lock:
            sessions = await self._catalog.sessions()
            sonos = [s for s in sessions if s.output.startswith("sonos:")]
            occupied = {s.output for s in sessions}
            async with open_groups() as groups:
                active = await _active(groups, sonos)
                chosen = _choose_group(active, playing_in)
                session = {s.id: s for s in sonos}[chosen.id]
                target, status = await groups.set_outputs(session, rooms, occupied)
            return await self._regrouped(session, target, status)

    async def set_state(self, session_id: str, state: PlaybackState) -> PlaybackStatus:
        async with self._lock:
            sessions = await self._catalog.sessions()
            session = _sonos_session(sessions, session_id)
            async with open_groups() as groups:
                status = await groups.set_state(session, state)
            await self._save(session.episode, status.position_ms)
            return status

    async def _regrouped(
        self, session: PlaybackSession, target: str, status: PlaybackStatus
    ) -> PlaybackStatus:
        if target != session.output:
            await self._catalog.move_session(session, target)
        await self._save(session.episode, status.position_ms)
        return status

    async def _status(self, output: PlaybackOutput, target: str) -> PlayerStatus:
        state = await output.state()
        volume = await output.volume()
        status = PlayerStatus(output=target, state=state, volume=volume)
        if state == PlayerState.STOPPED:
            return status
        try:
            session, _, position = await self._current(output)
        except PlaybackError:
            return status
        duration = await output.duration()
        speed = await output.speed()
        return PlayerStatus(
            output=target,
            state=state,
            episode_id=f"ep:{session.episode.id}",
            episode=session.episode.title,
            show=session.episode.show_title,
            position_ms=position,
            duration_ms=duration,
            speed=speed,
            volume=volume,
        )

    async def _current(self, output: PlaybackOutput) -> _CurrentTrack:
        session = await self._session(output)
        url, position = await output.position()
        if url != session.episode.require_audio_url():
            raise PlaybackError("The source has changed to another track.")
        return _CurrentTrack(session, url, position)

    async def _session(self, output: PlaybackOutput) -> PlaybackSession:
        for session in await self._catalog.sessions():
            if session.output == output.identity:
                return session
        raise PlaybackError("Start an episode on this output with Snipcast first.")

    async def _episode(self, episode_id: str) -> Episode:
        item = await self._catalog.get(episode_id)
        if not isinstance(item, Episode):
            raise PlaybackError("Choose an episode ID from the library.")
        return item

    def _speed_for(self, target: str) -> float:
        return self._default_speed if target == "local" else 1.0

    async def _save(self, episode: Episode, position: int) -> None:
        await self._catalog.save_positions(
            [PlayedItem(objectId=f"ep:{episode.id}", positionMillis=position)]
        )


def _change(current: int, *, to: int | None, by: int | None) -> int:
    if to is not None and by is None:
        return max(0, to)
    if by is not None and to is None:
        return max(0, current + by)
    raise PlaybackError("Choose either an exact value or a relative change.")


def _sonos_session(sessions: list[PlaybackSession], session_id: str) -> PlaybackSession:
    for session in sessions:
        if session.id == session_id and session.output.startswith("sonos:"):
            return session
    raise UnknownSessionError(session_id)


async def _active(
    groups: Groups, sessions: list[PlaybackSession]
) -> list[PlaybackStatus]:
    active = []
    for session in sessions:
        try:
            status = await groups.status(session)
        except PlaybackError:
            continue
        active.append(status)
    return active


def _choose_group(
    active: list[PlaybackStatus], playing_in: str | None
) -> PlaybackStatus:
    if playing_in is not None:
        wanted = playing_in.casefold()
        for status in active:
            if any(room.casefold() == wanted for room in status.outputs):
                return status
        raise PlaybackError(f"No Snipcast episode is active in {playing_in}.")
    if not active:
        raise PlaybackError("Start an episode in a Sonos room with Snipcast first.")
    playing = [s for s in active if s.state == PlaybackState.PLAYING]
    candidates = playing or active
    if len(candidates) > 1:
        rooms = ", ".join(status.outputs[0] for status in candidates)
        raise PlaybackError(f"Several episodes are active. Set playing_in: {rooms}.")
    return candidates[0]
