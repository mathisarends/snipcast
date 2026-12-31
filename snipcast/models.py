from datetime import datetime
from enum import StrEnum
from typing import Annotated, NamedTuple

from pydantic import AnyHttpUrl, BaseModel, Field, NonNegativeInt

type Identifier = Annotated[str, Field(min_length=1, max_length=240)]


class PlaybackError(ValueError):
    pass


class PlayerNotRunningError(PlaybackError):
    pass


class UnknownSessionError(KeyError):
    pass


class SonosUnavailableError(Exception):
    pass


class SignInRequiredError(Exception):
    pass


class SignInError(Exception):
    pass


class SyncError(Exception):
    pass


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


class Show(BaseModel):
    id: Identifier
    title: str
    feed_url: AnyHttpUrl | None = None
    image: AnyHttpUrl | None = None
    summary: str = ""


class Audio(BaseModel):
    url: AnyHttpUrl
    mime_type: str


class Episode(BaseModel):
    id: Identifier
    title: str
    show_id: Identifier
    show_title: str
    guid: str | None = None
    released: datetime | None = None
    duration_seconds: NonNegativeInt | None = None
    position_ms: NonNegativeInt | None = None
    image: AnyHttpUrl | None = None
    summary: str = ""
    audio: Audio | None = None

    def require_audio_url(self) -> str:
        if self.audio is None:
            raise PlaybackError(
                f"No audio for {self.title!r}. Configure the RSS feed for {self.show_id} and sync again."
            )
        return str(self.audio.url)

    @property
    def completed(self) -> bool:
        return bool(
            self.duration_seconds
            and (self.position_ms or 0) >= self.duration_seconds * 1000
        )

    @property
    def resume_ms(self) -> int:
        return 0 if self.completed else self.position_ms or 0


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
