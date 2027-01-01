from pathlib import Path

import pytest
from pydantic import ValidationError

from snipcast.config import Config


def test_settings_sources(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("SNIPCAST_REFRESH_MINUTES", "10")
    monkeypatch.setenv("SNIPCAST_DATA_DIR", str(tmp_path / "env"))
    assert Config.load(None).refresh_minutes == 10

    Path("snipcast.toml").write_text("refresh_minutes = 0")
    assert Config.load(None).refresh_minutes == 0
    custom = tmp_path / "custom.toml"
    custom.write_text("episodes_per_show = 5")
    settings = Config.load(custom)
    assert settings.data_dir == tmp_path / "env"
    assert settings.episodes_per_show == 5
    assert settings.refresh_minutes == 10


def test_explicit_config_errors(tmp_path: Path):
    path = tmp_path / "custom.toml"
    with pytest.raises(FileNotFoundError):
        Config.load(path)
    path.write_text('_env_prefix = "OTHER_"')
    with pytest.raises(ValidationError, match="extra_forbidden"):
        Config.load(path)


def test_errors_hide_private_feed_urls(tmp_path: Path):
    path = tmp_path / "custom.toml"
    path.write_text('[feeds]\nprivate = "feed.example/rss?token=hidden"')
    with pytest.raises(ValidationError, match="feeds.private") as caught:
        Config.load(path)
    assert "hidden" not in str(caught.value)
