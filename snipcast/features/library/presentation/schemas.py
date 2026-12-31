from pydantic import BaseModel


class EpisodeSummary(BaseModel):
    episode_id: str
    title: str
    show_title: str
    playable: bool
    resume_ms: int


class EpisodePage(BaseModel):
    total: int
    episodes: list[EpisodeSummary]


class MissingAudio(BaseModel):
    show_id: str
    show_title: str


class SyncResult(BaseModel):
    episodes: int
    playable: int
    missing_audio: list[MissingAudio]


class ShowSummary(BaseModel):
    collection: str
    title: str


class ShowPage(BaseModel):
    total: int
    shows: list[ShowSummary]
