import json
from collections.abc import AsyncIterator
from datetime import datetime
from typing import Self

from mcp import ClientSession
from mcp.types import CallToolResult, PaginatedRequestParams, TextContent, Tool
from pydantic import (
    AliasChoices,
    AnyHttpUrl,
    BaseModel,
    Field,
    JsonValue,
    NonNegativeFloat,
    NonNegativeInt,
)

from snipcast.features.library.domain.models import Audio, Episode, Identifier, Show


class RemoteEpisode(BaseModel):
    episode_id: Identifier
    title: str
    show_id: Identifier
    show_title: str
    publish_ts: datetime | None = None
    duration_seconds: NonNegativeFloat | None = None
    playback_position_seconds: NonNegativeFloat | None = None
    image_url: AnyHttpUrl | None = None
    guid: str | None = None
    audio_url: AnyHttpUrl | None = None
    mime_type: str | None = None

    def episode(self) -> Episode:
        audio = None
        if self.audio_url and self.mime_type and self.mime_type.startswith("audio/"):
            audio = Audio(url=self.audio_url, mime_type=self.mime_type)
        duration = (
            int(self.duration_seconds) if self.duration_seconds is not None else None
        )
        position_ms = (
            round(self.playback_position_seconds * 1000)
            if self.playback_position_seconds is not None
            else None
        )
        return Episode(
            id=self.episode_id,
            title=self.title,
            show_id=self.show_id,
            show_title=self.show_title,
            released=self.publish_ts,
            duration_seconds=duration,
            position_ms=position_ms,
            guid=self.guid,
            image=self.image_url,
            audio=audio,
        )


class RemoteShow(BaseModel):
    show_id: Identifier
    title: str = Field(validation_alias=AliasChoices("title", "show_title"))
    feed_url: AnyHttpUrl | None = Field(
        default=None,
        validation_alias=AliasChoices("rss_url", "feed_url", "rss_feed_url"),
    )
    image_url: AnyHttpUrl | None = None

    def show(self) -> Show:
        return Show(
            id=self.show_id,
            title=self.title,
            feed_url=self.feed_url,
            image=self.image_url,
        )


class Page(BaseModel):
    items: list[dict[str, JsonValue]] = Field(
        validation_alias=AliasChoices(
            "items",
            "episodes",
            "shows",
            "queue",
            "favorites",
            "followed_shows",
            "favorite_episodes",
            "queue_items",
        )
    )
    next_offset: NonNegativeInt | None = None
    total: NonNegativeInt | None = Field(
        default=None,
        validation_alias=AliasChoices("total", "queue_length", "total_count"),
    )

    @classmethod
    def from_result(cls, tool: str, result: CallToolResult) -> Self:
        if result.is_error:
            raise ValueError(
                f"Snipd rejected {tool}. Open /login to check account access."
            )
        raw = result.structured_content
        if raw is None:
            blocks = [b.text for b in result.content if isinstance(b, TextContent)]
            if len(blocks) != 1:
                raise ValueError(f"{tool} returned no JSON document")
            raw = json.loads(blocks[0])
        if not isinstance(raw, dict) or "data" not in raw:
            raise ValueError(f"{tool} returned an unrecognized Snipd response")
        data = raw["data"]
        if isinstance(data, list):
            data = {"items": data}
        meta = raw.get("meta")
        if isinstance(data, dict) and isinstance(meta, dict) and "next_offset" in meta:
            data = {"next_offset": meta["next_offset"], **data}
        return cls.model_validate(data)


class Snipd:
    def __init__(self, client: ClientSession, tools: dict[str, Tool]) -> None:
        self._client = client
        self.tools = tools

    @classmethod
    async def connect(cls, client: ClientSession) -> Self:
        page = await client.list_tools()
        tools = {tool.name: tool for tool in page.tools}
        while page.next_cursor:
            page = await client.list_tools(
                params=PaginatedRequestParams(cursor=page.next_cursor)
            )
            tools.update((tool.name, tool) for tool in page.tools)
        return cls(client, tools)

    async def _rows(
        self, name: str, *, maximum: int | None = None, show_id: str | None = None
    ) -> AsyncIterator[dict[str, JsonValue]]:
        tool = self.tools.get(name)
        if tool is None:
            raise ValueError(f"Snipd does not advertise {name}")
        fields = tool.input_schema.get("properties", {})
        args: dict[str, object] = {}
        if show_id is not None:
            args["show_id"] = show_id
        if name != "followed_shows_list":
            args["include_ai_episode_details"] = False
        offset, returned = 0, 0
        while True:
            size = min(50, maximum - returned) if maximum is not None else 50
            if "limit" in fields:
                limit: dict[str, int] = fields["limit"]
                size = min(size, limit.get("maximum") or size)
                args["limit"] = size
            if "offset" in fields:
                args["offset"] = offset
            result = await self._client.call_tool(name, args)
            page = Page.from_result(name, result)
            for row in page.items:
                yield row
                returned += 1
                if maximum is not None and returned >= maximum:
                    return
            next_offset = page.next_offset
            if next_offset is None:
                if "next_offset" in page.model_fields_set:
                    return
                if page.total is not None:
                    if offset + len(page.items) >= page.total:
                        return
                elif "offset" not in fields or len(page.items) < size:
                    return
                next_offset = offset + len(page.items)
            if not page.items or next_offset <= offset or "offset" not in fields:
                raise ValueError(f"{name} returned inconsistent pagination")
            offset = next_offset

    async def episodes(
        self, name: str, *, maximum: int | None = None, show: Show | None = None
    ) -> list[Episode]:
        show_id = show.id if show else None
        episodes = []
        async for row in self._rows(name, maximum=maximum, show_id=show_id):
            match row:
                case {"episode": dict(nested)}:
                    fields = {**nested, **row}
                case _:
                    fields = {**row}
            if show is not None:
                fields.setdefault("show_id", show.id)
                fields.setdefault("show_title", show.title)
            remote: RemoteEpisode = RemoteEpisode.model_validate(fields)
            episodes.append(remote.episode())
        return episodes

    async def shows(self) -> list[Show]:
        shows = []
        async for row in self._rows("followed_shows_list"):
            remote: RemoteShow = RemoteShow.model_validate(row)
            shows.append(remote.show())
        return shows
