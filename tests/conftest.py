from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from snipcast import playback
from snipcast.local import LocalOutput


@pytest.fixture
def local_player(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AsyncMock:
    local = AsyncMock(spec=LocalOutput)
    local.identity = "local"

    @asynccontextmanager
    async def open_local(
        directory: Path, *, launch: bool
    ) -> AsyncGenerator[LocalOutput]:
        assert directory == tmp_path
        yield local

    monkeypatch.setattr(playback, "open_local_output", open_local)
    return local
