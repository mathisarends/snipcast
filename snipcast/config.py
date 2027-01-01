from pathlib import Path
from typing import Self

from fastapi_canon.integrations.settings import Settings
from platformdirs import user_data_path
from pydantic import AnyHttpUrl, Field
from pydantic_settings import (
    EnvSettingsSource,
    SettingsConfigDict,
    TomlConfigSettingsSource,
)

from .features.library.domain import Identifier


class Config(Settings):
    model_config = SettingsConfigDict(
        env_prefix="SNIPCAST_", env_ignore_empty=True, extra="forbid"
    )

    data_dir: Path = Field(
        default_factory=lambda: user_data_path("snipcast", appauthor=False),
        description="Folder for the library and the Snipd sign-in",
    )
    feeds: dict[Identifier, AnyHttpUrl] = Field(
        default_factory=dict, description="RSS URLs by show ID, as a JSON object"
    )
    episodes_per_show: int = Field(
        default=30, ge=1, description="Latest episodes to include per podcast"
    )
    default_output: str | None = Field(
        default=None, description="Output for direct playback, local or sonos:NAME"
    )
    default_speed: float = Field(
        default=1.0, ge=0.5, le=3, description="Speed for local playback, 0.5 to 3"
    )
    discover_feeds: bool = Field(
        default=False, description="Find missing feeds in Apple's podcast directory"
    )
    refresh_minutes: int = Field(
        default=30, ge=0, description="Minutes between library syncs, 0 to disable"
    )
    public_url: AnyHttpUrl | None = Field(
        default=None, description="HTTPS address that Sonos can reach"
    )

    @classmethod
    def load(cls, path: Path | None) -> Self:
        if path is None:
            path = Path("snipcast.toml")
            if not path.exists():
                return cls()
        path = path.resolve(strict=True)
        if path.is_dir():
            raise IsADirectoryError(path)
        sources = (
            TomlConfigSettingsSource(cls, toml_file=path),
            EnvSettingsSource(cls),
        )
        return cls(_build_sources=(sources, {}))
