from typing import Annotated, Literal

from fastapi.concurrency import run_in_threadpool
from fastapi_canon.integrations.mcp import McpServer
from fastmcp.exceptions import ToolError
from pydantic import BaseModel, Field, NonNegativeInt
from sonosify import SonosController

from .catalog import Catalog
from .models import Episode
from .playback import play_episode


class EpisodeSummary(BaseModel):
    episode_id: str
    title: str
    show_title: str
    playable: bool
    resume_ms: int


class EpisodePage(BaseModel):
    total: int
    episodes: list[EpisodeSummary]


def snipcast_mcp(catalog: Catalog) -> McpServer:
    server = McpServer("Snipcast")

    @server.tool
    def browse_episodes(
        collection: Literal["queue", "favorites"] = "queue",
        offset: NonNegativeInt = 0,
        limit: Annotated[int, Field(ge=1, le=100)] = 20,
    ) -> EpisodePage:
        """List episodes in saved order from the synced Snipd queue or favorites."""
        total, items = catalog.browse(collection, offset, limit)
        return EpisodePage(
            total=total,
            episodes=[
                EpisodeSummary(
                    episode_id=f"ep:{item.id}",
                    title=item.title,
                    show_title=item.show_title,
                    playable=item.audio is not None,
                    resume_ms=item.resume_ms,
                )
                for item in items
                if isinstance(item, Episode)
            ],
        )

    @server.tool
    async def list_rooms() -> list[str]:
        """Discover the names of visible Sonos rooms on the local network."""
        async with SonosController() as controller:
            system = await controller.discover()
            return [room.room_name for room in system.speakers if not room.invisible]

    @server.tool(name="play_episode")
    async def start_episode(
        episode_id: str, room: str, from_start: bool = False
    ) -> str:
        """Play an episode from browse_episodes in a named Sonos room.

        Resume at the saved position unless from_start is true.
        """
        try:
            episode = await run_in_threadpool(catalog.get, episode_id)
        except KeyError:
            raise ToolError(
                "Unknown episode ID. Choose one from browse_episodes."
            ) from None
        if not isinstance(episode, Episode):
            raise ToolError("Choose an episode ID from browse_episodes.")
        if episode.audio is None:
            raise ToolError(f"No audio is available for {episode.title}.")
        if not room.strip():
            raise ToolError("Choose a Sonos room from list_rooms.")
        async with SonosController() as controller:
            speaker = await controller.speaker(room.strip())
            await play_episode(speaker, episode, 0 if from_start else episode.resume_ms)
        return f"Playing {episode.title} in {room.strip()}."

    return server
