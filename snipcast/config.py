import os
import tomllib
from pathlib import Path
from typing import Self

from platformdirs import user_data_path
from pydantic import AnyHttpUrl, BaseModel, ConfigDict, Field

from .models import Identifier


class Config(BaseModel):
    model_config = ConfigDict(extra="forbid")

    data_dir: Path = Field(
        default_factory=lambda: Path(
            os.environ.get("SNIPCAST_DATA_DIR")
            or user_data_path("snipcast", appauthor=False)
        )
    )
    feeds: dict[Identifier, AnyHttpUrl] = Field(default_factory=dict)
    episodes_per_show: int = Field(default=30, ge=1)
    discover_feeds: bool = False
    refresh_minutes: int = Field(default=30, ge=0)
    public_url: AnyHttpUrl | None = None

    @classmethod
    def load(cls, path: Path | None) -> Self:
        if path is None:
            path = Path("snipcast.toml")
            if not path.exists():
                return cls()
        with path.open("rb") as file:
            return cls.model_validate(tomllib.load(file))
