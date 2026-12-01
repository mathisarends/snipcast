from pydantic import BaseModel

from ..models import PlayedItem


class ReportingEndpoint(BaseModel):
    type: str = "reporting"
    uri: str


class Manifest(BaseModel):
    schemaVersion: str = "1.0"
    endpoints: list[ReportingEndpoint]


class PlaybackReport(BaseModel):
    items: list[PlayedItem]


class ReportingPreferences(BaseModel):
    periodicIntervalMillis: int = 60_000
    sendPlaybackActions: bool = True


class PlaybackReportResponse(BaseModel):
    reports: ReportingPreferences
