from enum import StrEnum
from typing import NamedTuple

from pydantic import BaseModel, Field, NonNegativeInt

from snipcast.features.library.domain import Episode

from .errors import PlaybackError


class PlaybackState(StrEnum):
    PLAYING = "playing"
    PAUSED = "paused"


class PlaybackStatus(BaseModel):
    id: str
    episode_id: str
    episode: str
    position_ms: int
    state: PlaybackState
    outputs: list[str]


class PlayerState(StrEnum):
    PLAYING = "playing"
    PAUSED = "paused"
    STOPPED = "stopped"


class PlayerStatus(BaseModel):
    output: str
    state: PlayerState
    episode_id: str | None = None
    episode: str | None = None
    show: str | None = None
    position_ms: int | None = None
    duration_ms: int | None = None
    speed: float | None = None
    volume: int | None = None


class Room(BaseModel):
    name: str
    coordinator: str


class PlaybackSession(NamedTuple):
    id: str
    output: str
    episode: Episode


class PlayedItem(BaseModel):
    object_id: str | None = Field(default=None, alias="objectId")
    position_ms: int | None = Field(
        default=None, alias="positionMillis", ge=0, le=2**31 - 1
    )
    report_id: str | None = Field(default=None, alias="reportId")
    elapsed_ms: NonNegativeInt | None = Field(
        default=None, alias="timeSincePlaybackMillis"
    )


def require_audio_url(episode: Episode) -> str:
    if episode.audio is None:
        raise PlaybackError(
            f"No audio for {episode.title!r}. Configure the RSS feed for {episode.show_id} and sync again."
        )
    return str(episode.audio.url)
