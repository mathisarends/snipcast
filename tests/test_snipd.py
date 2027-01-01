import json
from pathlib import Path

import pytest
from mcp import Client
from mcp.server.mcpserver import MCPServer
from mcp.shared.auth import OAuthToken
from mcp.types import CallToolResult, TextContent

from snipcast.features.library.domain.errors import SignInRequiredError
from snipcast.features.library.infrastructure.auth import Credentials, session
from snipcast.features.library.infrastructure.snipd import Page, Snipd


async def test_queue_pages_over_mcp_without_ai_enrichment():
    server = MCPServer("Test library")
    offsets = []

    @server.tool()
    def queue_list(
        limit: int, offset: int, include_ai_episode_details: bool = True
    ) -> dict:
        assert not include_ai_episode_details
        offsets.append(offset)
        return {
            "data": {
                "queue_length": 2,
                "items": [
                    {
                        "episode": {
                            "episode_id": f"ep-{offset}",
                            "title": "Field notes",
                            "show_id": "show",
                            "show_title": "The show",
                        },
                        "playback_position_seconds": 18.25,
                    }
                ],
            },
            "meta": {},
        }

    async with Client(server) as client:
        api = await Snipd.connect(client.session)
        episodes = await api.episodes("queue_list")
    assert offsets == [0, 1]
    assert [ep.id for ep in episodes] == ["ep-0", "ep-1"]
    assert episodes[0].position_ms == 18250


def test_text_result_and_unknown_data_shape():
    def response(data: dict) -> CallToolResult:
        return CallToolResult(content=[TextContent(type="text", text=json.dumps(data))])

    assert (
        Page.from_result("queue_list", response({"data": {"episodes": []}})).items == []
    )
    with pytest.raises(ValueError):
        Page.from_result("queue_list", response({"data": {"unexpected": []}}))


async def test_token_storage_and_unattended_sync(tmp_path: Path):
    with pytest.raises(SignInRequiredError):
        async with session(tmp_path):
            pytest.fail("Unauthenticated sync should fail before connecting")
    credentials = Credentials(tmp_path)
    await credentials.set_tokens(OAuthToken(access_token="first"))
    refreshed = OAuthToken(
        access_token="second", refresh_token="replacement", scope="snipd:read"
    )
    await credentials.set_tokens(refreshed)
    stored = await credentials.get_tokens()
    assert stored is not None
    assert stored.model_dump(exclude={"expires_at"}) == refreshed.model_dump()
    assert stored.expires_at is None
