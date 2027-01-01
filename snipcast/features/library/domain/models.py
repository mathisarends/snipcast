from collections.abc import Iterable
from datetime import datetime
from typing import Annotated

from pydantic import AnyHttpUrl, BaseModel, Field, NonNegativeInt

type Identifier = Annotated[str, Field(min_length=1, max_length=240)]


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

    @property
    def completed(self) -> bool:
        return bool(
            self.duration_seconds
            and (self.position_ms or 0) >= self.duration_seconds * 1000
        )

    @property
    def resume_ms(self) -> int:
        return 0 if self.completed else self.position_ms or 0


class Folder(BaseModel):
    id: str
    title: str
    podcast: bool = False
    image: AnyHttpUrl | None = None
    summary: str = ""


type Item = Folder | Episode


class Snapshot(BaseModel):
    folders: dict[str, Folder] = Field(default_factory=dict)
    episodes: dict[str, Episode] = Field(default_factory=dict)
    members: dict[str, list[str]] = Field(default_factory=dict)

    def folder(self, folder: Folder, parent: str | None = None) -> None:
        self.folders[folder.id] = folder
        if parent is not None:
            self.members.setdefault(parent, []).append(folder.id)

    def tracks(self, parent: str, episodes: Iterable[Episode]) -> None:
        members = self.members.setdefault(parent, [])
        for episode in episodes:
            key = f"ep:{episode.id}"
            self.episodes.setdefault(key, episode)
            members.append(key)
