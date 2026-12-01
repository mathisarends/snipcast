from datetime import datetime
from typing import Annotated

from pydantic import AnyHttpUrl, BaseModel, Field, NonNegativeInt

type Identifier = Annotated[str, Field(min_length=1, max_length=240)]


class Show(BaseModel):
    id: Identifier
    title: str
    feed_url: AnyHttpUrl | None = None
    image: AnyHttpUrl | None = None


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
