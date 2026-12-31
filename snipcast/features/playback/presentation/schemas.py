from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel

from snipcast.models import PlayedItem


class ReportingEndpoint(BaseModel):
    type: str = "reporting"
    uri: str


class Manifest(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, validate_by_name=True)

    schema_version: str = "1.0"
    endpoints: list[ReportingEndpoint]


class PlaybackReport(BaseModel):
    items: list[PlayedItem]


class ReportingPreferences(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, validate_by_name=True)

    periodic_interval_millis: int = 60_000
    send_playback_actions: bool = True


class PlaybackReportResponse(BaseModel):
    reports: ReportingPreferences
