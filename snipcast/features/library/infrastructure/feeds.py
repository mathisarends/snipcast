import copy
import hashlib
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin
from xml.etree.ElementTree import Element

import httpx
from defusedxml.ElementTree import fromstring
from pydantic import AnyHttpUrl, ValidationError

from snipcast.features.library.domain.models import Audio, Episode, Show

_ITUNES = "{http://www.itunes.com/dtds/podcast-1.0.dtd}"


def _parse_feed(content: bytes, show_id: str, url: str) -> tuple[Show, list[Episode]]:
    root: Element = fromstring(content)
    channel: Element | None = root.find("channel")
    if channel is None:
        raise ValueError(f"No RSS channel for show {show_id}")
    channel_cover: Element | None = channel.find(f"{_ITUNES}image")
    cover_url = (
        channel_cover.get("href")
        if channel_cover is not None
        else channel.findtext("image/url")
    )
    show = Show(
        id=show_id,
        title=channel.findtext("title") or show_id,
        feed_url=AnyHttpUrl(url),
        summary=channel.findtext("description") or "",
        image=_http_url(url, cover_url),
    )
    episodes: dict[str, Episode] = {}
    for item in channel.findall("item"):
        for enclosure in item.findall("enclosure"):
            media: dict[str, str] = enclosure.attrib
            mime = media.get("type", "").lower().split(";")[0].strip()
            media_url = _http_url(url, media.get("url"))
            if mime.startswith("audio/") and media_url is not None:
                break
        else:
            continue
        guid = item.findtext("guid") or str(media_url)
        key = hashlib.sha256(f"{show.id}\0{guid}".encode()).hexdigest()
        cover: Element | None = item.find(f"{_ITUNES}image")
        episodes.setdefault(
            key,
            Episode(
                id=f"rss-{key}",
                title=item.findtext("title") or guid,
                guid=guid,
                show_id=show.id,
                show_title=show.title,
                audio=Audio(url=media_url, mime_type=mime),
                released=_date(item.findtext("pubDate")),
                duration_seconds=_seconds(item.findtext(f"{_ITUNES}duration")),
                summary=item.findtext("description") or "",
                image=(_http_url(url, cover.get("href")) if cover is not None else None)
                or show.image,
            ),
        )
    return show, list(episodes.values())


def _http_url(base: str, value: str | None) -> AnyHttpUrl | None:
    if not value:
        return None
    try:
        return AnyHttpUrl(urljoin(base, value))
    except ValidationError:
        return None


def _date(value: str | None) -> datetime | None:
    if value:
        try:
            date = parsedate_to_datetime(value)
            return (date if date.tzinfo else date.replace(tzinfo=UTC)).astimezone(UTC)
        except (ValueError, TypeError, OverflowError):
            pass
    return None


def _seconds(value: str | None) -> int | None:
    parts = (value or "").strip().split(":")
    if len(parts) > 3 or not all(p.isascii() and p.isdecimal() for p in parts):
        return None
    result = 0
    for part in parts:
        result = result * 60 + int(part)
    return result


async def fetch_feed(
    http: httpx.AsyncClient, show_id: str, url: AnyHttpUrl
) -> tuple[Show, list[Episode]]:
    async with http.stream("GET", str(url), follow_redirects=True) as response:
        response.raise_for_status()
        body = bytearray()
        async for chunk in response.aiter_bytes():
            body.extend(chunk)
            if len(body) > 32 * 1024 * 1024:
                raise ValueError(f"RSS feed for {show_id} exceeds 32 MiB")
    return _parse_feed(bytes(body), show_id, str(response.url))


def match_episode(episode: Episode, feed: list[Episode]) -> Episode:
    if episode.audio:
        return episode
    candidates = [e for e in feed if episode.guid and e.guid == episode.guid]
    if not candidates:
        title = " ".join(episode.title.casefold().split())
        candidates = [e for e in feed if " ".join(e.title.casefold().split()) == title]
        if len(candidates) > 1 and episode.released:
            candidates = [
                e
                for e in candidates
                if e.released and e.released.date() == episode.released.date()
            ]
    if len(candidates) != 1:
        return episode
    match = candidates[0]
    return copy.replace(
        episode,
        audio=match.audio,
        summary=episode.summary or match.summary,
        image=episode.image or match.image,
        released=episode.released or match.released,
        duration_seconds=episode.duration_seconds or match.duration_seconds,
    )
