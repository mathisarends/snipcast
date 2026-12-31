from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import NamedTuple, Protocol

from filelock import AsyncFileLock

from .catalog import Catalog
from .groups import open_groups
from .local import open_local_output
from .models import (
    Episode,
    PlaybackError,
    PlaybackSession,
    PlaybackState,
    PlaybackStatus,
    PlayedItem,
    UnknownSessionError,
)
from .sonos import open_sonos_output
from .sonos import play_episode as play_episode


class PlaybackOutput(Protocol):
    identity: str

    async def play(self, url: str, title: str, offset_ms: int) -> None: ...
    async def position(self) -> tuple[str, int]: ...
    async def pause(self) -> None: ...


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
    def __init__(self, catalog: Catalog):
        self._catalog = catalog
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
        self, episode_id: str, target: str, *, from_start: bool = False
    ) -> str:
        async with self._lock:
            item = await self._catalog.get(episode_id)
            if not isinstance(item, Episode):
                raise PlaybackError("Choose an episode ID from the library.")
            url = item.require_audio_url()
            async with self._open(target, launch=True) as output:
                await output.play(url, item.title, 0 if from_start else item.resume_ms)
                await self._catalog.set_output_episode(output.identity, episode_id)
        return item.title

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
                await destination.play(url, episode.title, position)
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
                active = []
                for session in sonos:
                    try:
                        status = await groups.status(session)
                    except PlaybackError:
                        continue
                    active.append(status)
                return active

    async def set_outputs(self, session_id: str, outputs: list[str]) -> PlaybackStatus:
        async with self._lock:
            sessions = await self._catalog.sessions()
            session = _sonos_session(sessions, session_id)
            occupied = {s.output for s in sessions}
            async with open_groups() as groups:
                target, status = await groups.set_outputs(session, outputs, occupied)
            if target != session.output:
                await self._catalog.move_session(session, target)
            await self._save(session.episode, status.position_ms)
            return status

    async def set_state(self, session_id: str, state: PlaybackState) -> PlaybackStatus:
        async with self._lock:
            sessions = await self._catalog.sessions()
            session = _sonos_session(sessions, session_id)
            async with open_groups() as groups:
                status = await groups.set_state(session, state)
            await self._save(session.episode, status.position_ms)
            return status

    async def _current(self, output: PlaybackOutput) -> _CurrentTrack:
        for session in await self._catalog.sessions():
            if session.output == output.identity:
                url, position = await output.position()
                if url != session.episode.require_audio_url():
                    raise PlaybackError("The source has changed to another track.")
                return _CurrentTrack(session, url, position)
        raise PlaybackError("Start an episode on this output with Snipcast first.")

    async def _save(self, episode: Episode, position: int) -> None:
        await self._catalog.save_positions(
            [PlayedItem(objectId=f"ep:{episode.id}", positionMillis=position)]
        )


def _sonos_session(sessions: list[PlaybackSession], session_id: str) -> PlaybackSession:
    for session in sessions:
        if session.id == session_id and session.output.startswith("sonos:"):
            return session
    raise UnknownSessionError(session_id)
