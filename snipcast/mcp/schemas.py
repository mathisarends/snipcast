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
