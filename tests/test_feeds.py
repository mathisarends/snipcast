from unittest.mock import AsyncMock

import pytest
from sonosify import SpeakerClient

from snipcast.features.library.infrastructure.feeds import match_episode, parse_feed
from snipcast.features.playback.infrastructure.sonos import play_episode

RSS = b"""<rss><channel><title>Engineering</title>
<item><title>A &amp; B</title><guid>stable</guid>
<enclosure url="trailer.jpg" type="image/jpeg"/>
<enclosure url="audio.mp3" type="audio/mpeg"/></item>
<item><title>Other</title></item></channel></rss>"""


async def test_resolved_feed_is_played_and_resumed():
    show, feed = parse_feed(RSS, "show1", "https://example.org/rss")
    assert show.title == "Engineering"
    assert len(feed) == 1
    snipd = feed[0].model_copy(update={"audio": None, "id": "snipd-id"})
    resolved = match_episode(snipd, feed)
    assert resolved.id == "snipd-id"
    speaker = AsyncMock(spec=SpeakerClient)
    await play_episode(speaker, resolved, 3_661_999)
    speaker.play_uri.assert_awaited_once_with(
        "https://example.org/audio.mp3", title="A & B"
    )
    speaker.seek.assert_awaited_once_with("1:01:01")


async def test_ambiguous_title_never_starts_another_episode():
    _, feed = parse_feed(RSS, "show1", "https://example.org/rss")
    snipd = feed[0].model_copy(update={"audio": None, "guid": None})
    speaker = AsyncMock(spec=SpeakerClient)
    with pytest.raises(ValueError, match="No audio"):
        await play_episode(speaker, match_episode(snipd, [*feed, *feed]), 0)
    speaker.play_uri.assert_not_awaited()
