from pathlib import Path
from typing import Self

from platformdirs import user_data_path
from pydantic import AnyHttpUrl, Field
from pydantic_settings import (
    BaseSettings,
    EnvSettingsSource,
    SettingsConfigDict,
    TomlConfigSettingsSource,
)

from .models import Identifier


class Config(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="SNIPCAST_", env_ignore_empty=True, extra="forbid"
    )

    data_dir: Path = Field(
        default_factory=lambda: user_data_path("snipcast", appauthor=False)
    )
    feeds: dict[Identifier, AnyHttpUrl] = Field(default_factory=dict)
    episodes_per_show: int = Field(default=30, ge=1)
    default_output: str | None = None
    default_speed: float = Field(default=1.0, ge=0.5, le=3)
    discover_feeds: bool = False
    refresh_minutes: int = Field(default=30, ge=0)
    public_url: AnyHttpUrl | None = None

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
