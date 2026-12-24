from datetime import datetime
from typing import Annotated

from pydantic import AnyHttpUrl, BaseModel, Field, NonNegativeInt

type Identifier = Annotated[str, Field(min_length=1, max_length=240)]


class PlaybackError(ValueError):
    """Playback cannot continue. The message tells the listener why."""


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


class PlayedItem(BaseModel):
    object_id: str | None = Field(default=None, alias="objectId")
    position_ms: int | None = Field(
        default=None, alias="positionMillis", ge=0, le=2**31 - 1
    )
    report_id: str | None = Field(default=None, alias="reportId")
    elapsed_ms: NonNegativeInt | None = Field(
        default=None, alias="timeSincePlaybackMillis"
    )
