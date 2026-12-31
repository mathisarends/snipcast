import sqlite3
from typing import NamedTuple
from xml.etree import ElementTree as ET

from defusedxml.common import DefusedXmlException
from defusedxml.ElementTree import fromstring
from pydantic import BaseModel, Field

from .catalog import Catalog, Folder, Item
from .models import Episode

SOAP = "http://schemas.xmlsoap.org/soap/envelope/"
SONOS = "http://www.sonos.com/Services/1.1"
ET.register_namespace("s", SOAP)
ET.register_namespace("ns", SONOS)


class BrowseRange(BaseModel):
    index: int = Field(ge=0, le=2**31 - 1)
    count: int = Field(ge=0, le=2**31 - 1)


async def _dispatch(
    catalog: Catalog,
    method: str,
    params: ET.Element,
    *,
    response: ET.Element,
    language: str,
) -> None:
    if method == "getLastUpdate":
        rev = await catalog.revision()
        result = _element(response, "getLastUpdateResult")
        _element(result, "catalog", rev)
        _element(result, "favorites", rev)
        _element(result, "pollInterval", 60)
        return
    key = params.findtext(f"{{{SONOS}}}id")
    if not key:
        raise ValueError("Missing item ID")
    item = await catalog.get(key)
    result = _element(response, f"{method}Result")
    match method:
        case "getMetadata":
            fields = {c.tag.removeprefix(f"{{{SONOS}}}"): c.text for c in params}
            page = BrowseRange.model_validate(fields)
            if isinstance(item, Folder):
                total, items = await catalog.browse(key, page.index, page.count)
            else:
                total, items = 1, [item] if page.index == 0 and page.count else []
            _element(result, "index", page.index)
            _element(result, "count", len(items))
            _element(result, "total", total)
            for entry in items:
                _write_item(result, entry, language)
        case "getExtendedMetadata":
            _write_item(result, item, language)
            if isinstance(item, Episode) and item.summary:
                related = _element(result, "relatedText")
                _element(related, "id", key)
                _element(related, "type", "EPISODE_NOTES")
        case "getExtendedMetadataText":
            if (
                not isinstance(item, Episode)
                or params.findtext(f"{{{SONOS}}}type") != "EPISODE_NOTES"
            ):
                raise KeyError(key)
            result.text = item.summary
        case "getMediaMetadata" if isinstance(item, Episode):
            _write_item(result, item, language, wrapped=False)
        case "getMediaURI" if isinstance(item, Episode) and item.audio:
            result.text = str(item.audio.url)
            if item.resume_ms:
                _position(response, item, item.resume_ms)
        case "getMediaURI" | "getMediaMetadata":
            raise KeyError(key)
        case _:
            raise ValueError("Unknown SOAP operation")


def _write_item(
    parent: ET.Element, item: Item, language: str, *, wrapped: bool = True
) -> None:
    if isinstance(item, Folder):
        node = _element(parent, "mediaCollection") if wrapped else parent
        _write_folder(node, item, language)
        return
    node = _element(parent, "mediaMetadata") if wrapped else parent
    _element(node, "id", f"ep:{item.id}")
    _element(node, "itemType", "track")
    _element(node, "semanticType", "episode.podcast")
    _element(node, "title", item.title)
    if item.summary:
        _element(node, "summary", item.summary[:4096])
    _position(node, item, item.position_ms or 0)
    if item.released:
        _element(node, "releaseDate", item.released.isoformat())
    _element(
        node,
        "mimeType",
        item.audio.mime_type if item.audio else "application/octet-stream",
    )
    track = _element(node, "trackMetadata")
    prefix = "feed" if item.id.startswith("rss-") else "show"
    _element(track, "podcastId", f"{prefix}:{item.show_id}")
    _element(track, "podcast", item.show_title)
    if item.duration_seconds is not None:
        _element(track, "duration", item.duration_seconds)
    if item.image:
        _element(track, "albumArtURI", str(item.image))
    _element(track, "canPlay", "true" if item.audio else "false")
    _element(track, "canResume", "true")
    _element(track, "canSeek", "true")


def _position(parent: ET.Element, episode: Episode, offset: int) -> None:
    node = _element(parent, "positionInformation")
    _element(node, "id", f"ep:{episode.id}")
    _element(node, "index", 0)
    _element(node, "offsetMillis", min(offset, 2**31 - 1))
    _element(node, "isCompleted", "true" if episode.completed else "false")


def _write_folder(node: ET.Element, item: Folder, language: str) -> None:
    _element(node, "id", item.id)
    _element(node, "itemType", "show" if item.podcast else "container")
    if item.podcast:
        _element(node, "semanticType", "podcast")
    title = _GERMAN_TITLES.get(item.id, item.title) if language == "de" else item.title
    _element(node, "title", title)
    if item.summary:
        _element(node, "summary", item.summary[:4096])
    _element(node, "canPlay", "false")
    _element(node, "canEnumerate", "true")
    if item.image:
        _element(node, "albumArtURI", str(item.image))


def _element(
    parent: ET.Element, tag: str, value: str | int | None = None
) -> ET.Element:
    child = ET.SubElement(parent, f"{{{SONOS}}}{tag}")
    if value is not None:
        child.text = str(value)
    return child


_GERMAN_TITLES = {
    "queue": "Warteschlange",
    "favorites": "Favoriten",
    "shows": "Abonnierte Podcasts",
    "feeds": "RSS-Podcasts",
}


class _Envelope(NamedTuple):
    root: ET.Element
    body: ET.Element


async def handle(
    catalog: Catalog, body: bytes, action: str, *, language: str = "en"
) -> tuple[int, bytes]:
    try:
        request: ET.Element = fromstring(body, forbid_dtd=True)
        payload = request.find(f"{{{SOAP}}}Body")
        if request.tag != f"{{{SOAP}}}Envelope" or payload is None or len(payload) != 1:
            raise ValueError("Invalid SOAP envelope")
        params = payload[0]
        prefix = f"{SONOS}#"
        action = action.strip().strip('"')
        method = action.removeprefix(prefix)
        if not action.startswith(prefix) or params.tag != f"{{{SONOS}}}{method}":
            raise ValueError("SOAPAction must match the request")
        root, reply = _envelope()
        await _dispatch(
            catalog,
            method,
            params,
            response=_element(reply, f"{method}Response"),
            language=language,
        )
        return 200, ET.tostring(root, encoding="utf-8", xml_declaration=True)
    except KeyError:
        return 500, fault(
            "Client.ItemNotFound", "This item or its audio is unavailable."
        )
    except (ValueError, ET.ParseError, DefusedXmlException):
        return 500, fault("Client", "Invalid or unsupported SMAPI request.")
    except sqlite3.Error:
        return 500, fault(
            "Server.ServiceUnavailable", "The catalog is temporarily unavailable."
        )


def fault(code: str, message: str) -> bytes:
    root, body = _envelope()
    node = ET.SubElement(body, f"{{{SOAP}}}Fault")
    ET.SubElement(node, "faultcode").text = code
    ET.SubElement(node, "faultstring").text = message
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _envelope() -> _Envelope:
    root = ET.Element(f"{{{SOAP}}}Envelope")
    return _Envelope(root, ET.SubElement(root, f"{{{SOAP}}}Body"))
