from unittest.mock import AsyncMock

import httpx
import pytest
from pydantic import AnyHttpUrl
from sonosify import PositionInfo, SpeakerClient, TransportInfo

from snipcast.features.library.domain.models import Episode, Show
from snipcast.features.library.infrastructure.feeds import fetch_feed, match_episode
from snipcast.features.playback.domain.models import require_audio_url
from snipcast.features.playback.infrastructure.sonos import SonosOutput

RSS = b"""<rss><channel><title>Engineering</title>
<item><title>A &amp; B</title><guid>stable</guid>
<enclosure url="trailer.jpg" type="image/jpeg"/>
<enclosure url="audio.mp3" type="audio/mpeg"/></item>
<item><title>Other</title></item></channel></rss>"""


async def fetch_engineering() -> tuple[Show, list[Episode]]:
    transport = httpx.MockTransport(lambda _request: httpx.Response(200, content=RSS))
    async with httpx.AsyncClient(transport=transport) as http:
        return await fetch_feed(http, "show1", AnyHttpUrl("https://example.org/rss"))


async def test_resolved_feed_is_played_and_resumed():
    show, feed = await fetch_engineering()
    assert show.title == "Engineering"
    assert len(feed) == 1
    snipd = feed[0].model_copy(update={"audio": None, "id": "snipd-id"})
    resolved = match_episode(snipd, feed)
    assert resolved.id == "snipd-id"
    speaker = AsyncMock(spec=SpeakerClient)
    speaker.get_transport_info.return_value = TransportInfo(state="PLAYING")
    speaker.get_position_info.return_value = PositionInfo(
        track_uri="https://example.org/audio.mp3", relative_time="1:01:01"
    )
    output = SonosOutput(speaker, "sonos:192.0.2.1")
    await output.play(require_audio_url(resolved), resolved.title, 3_661_999)
    speaker.play_uri.assert_awaited_once_with(
        "https://example.org/audio.mp3", title="A & B"
    )
    speaker.seek.assert_awaited_once_with("1:01:01")


async def test_ambiguous_title_never_resolves_to_another_episode():
    _, feed = await fetch_engineering()
    snipd = feed[0].model_copy(update={"audio": None, "guid": None})
    with pytest.raises(ValueError, match="No audio"):
        require_audio_url(match_episode(snipd, [*feed, *feed]))
