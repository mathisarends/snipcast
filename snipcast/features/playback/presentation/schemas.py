from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from pydantic.alias_generators import to_camel

from snipcast.features.playback.domain.models import PlaybackState, PlayedItem


class OutputSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    outputs: list[
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    ] = Field(min_length=1)


class StateChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    state: PlaybackState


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
