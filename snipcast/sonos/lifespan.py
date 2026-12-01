import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from ..catalog import Catalog
from ..config import Config
from ..sync import refresh_periodically


@asynccontextmanager
async def lifespan(
    _: FastAPI, *, catalog: Catalog, config: Config
) -> AsyncGenerator[None]:
    if not config.refresh_minutes:
        yield
        return

    async with asyncio.TaskGroup() as tasks:
        refresh = tasks.create_task(refresh_periodically(catalog, config))
        try:
            yield
        finally:
            refresh.cancel()
