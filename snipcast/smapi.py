import sqlite3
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


def element(parent: ET.Element, tag: str, value: str | int | None = None) -> ET.Element:
    child = ET.SubElement(parent, f"{{{SONOS}}}{tag}")
    if value is not None:
        child.text = str(value)
    return child


def position(parent: ET.Element, episode: Episode, offset: int) -> None:
    node = element(parent, "positionInformation")
    element(node, "id", f"ep:{episode.id}")
    element(node, "index", 0)
    element(node, "offsetMillis", min(offset, 2**31 - 1))
    element(node, "isCompleted", "true" if episode.completed else "false")


GERMAN_TITLES = {
    "queue": "Warteschlange",
    "favorites": "Favoriten",
    "shows": "Abonnierte Podcasts",
    "feeds": "RSS-Podcasts",
}


def write_item(
    parent: ET.Element, item: Item, language: str, *, wrapped: bool = True
) -> None:
    if isinstance(item, Folder):
        node = element(parent, "mediaCollection") if wrapped else parent
        element(node, "id", item.id)
        element(node, "itemType", "show" if item.podcast else "container")
        if item.podcast:
            element(node, "semanticType", "podcast")
        title = (
            GERMAN_TITLES.get(item.id, item.title) if language == "de" else item.title
        )
        element(node, "title", title)
        if item.summary:
            element(node, "summary", item.summary[:4096])
        element(node, "canPlay", "false")
        element(node, "canEnumerate", "true")
        if item.image:
            element(node, "albumArtURI", str(item.image))
        return
    node = element(parent, "mediaMetadata") if wrapped else parent
    element(node, "id", f"ep:{item.id}")
    element(node, "itemType", "track")
    element(node, "semanticType", "episode.podcast")
    element(node, "title", item.title)
    if item.summary:
        element(node, "summary", item.summary[:4096])
    position(node, item, item.position_ms or 0)
    if item.released:
        element(node, "releaseDate", item.released.isoformat())
    element(
        node,
        "mimeType",
        item.audio.mime_type if item.audio else "application/octet-stream",
    )
    track = element(node, "trackMetadata")
    prefix = "feed" if item.id.startswith("rss-") else "show"
    element(track, "podcastId", f"{prefix}:{item.show_id}")
    element(track, "podcast", item.show_title)
    if item.duration_seconds is not None:
        element(track, "duration", item.duration_seconds)
    if item.image:
        element(track, "albumArtURI", str(item.image))
    element(track, "canPlay", "true" if item.audio else "false")
    element(track, "canResume", "true")
    element(track, "canSeek", "true")


def envelope() -> tuple[ET.Element, ET.Element]:
    root = ET.Element(f"{{{SOAP}}}Envelope")
    return root, ET.SubElement(root, f"{{{SOAP}}}Body")


def fault(code: str, message: str) -> bytes:
    root, body = envelope()
    node = ET.SubElement(body, f"{{{SOAP}}}Fault")
    ET.SubElement(node, "faultcode").text = code
    ET.SubElement(node, "faultstring").text = message
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


async def dispatch(
    catalog: Catalog,
    method: str,
    params: ET.Element,
    response: ET.Element,
    language: str,
) -> None:
    if method == "getLastUpdate":
        rev = await catalog.revision()
        result = element(response, "getLastUpdateResult")
        element(result, "catalog", rev)
        element(result, "favorites", rev)
        element(result, "pollInterval", 60)
        return
    key = params.findtext(f"{{{SONOS}}}id")
    if not key:
        raise ValueError("Missing item ID")
    item = await catalog.get(key)
    result = element(response, f"{method}Result")
    match method:
        case "getMetadata":
            page = BrowseRange.model_validate(
                {c.tag.removeprefix(f"{{{SONOS}}}"): c.text for c in params}
            )
            if isinstance(item, Folder):
                total, items = await catalog.browse(key, page.index, page.count)
            else:
                total, items = 1, [item] if page.index == 0 and page.count else []
            element(result, "index", page.index)
            element(result, "count", len(items))
            element(result, "total", total)
            for entry in items:
                write_item(result, entry, language)
        case "getExtendedMetadata":
            write_item(result, item, language)
            if isinstance(item, Episode) and item.summary:
                related = element(result, "relatedText")
                element(related, "id", key)
                element(related, "type", "EPISODE_NOTES")
        case "getExtendedMetadataText":
            if (
                not isinstance(item, Episode)
                or params.findtext(f"{{{SONOS}}}type") != "EPISODE_NOTES"
            ):
                raise KeyError(key)
            result.text = item.summary
        case "getMediaMetadata" if isinstance(item, Episode):
            write_item(result, item, language, wrapped=False)
        case "getMediaURI" if isinstance(item, Episode) and item.audio:
            result.text = str(item.audio.url)
            if item.resume_ms:
                position(response, item, item.resume_ms)
        case "getMediaURI" | "getMediaMetadata":
            raise KeyError(key)
        case _:
            raise ValueError("Unknown SOAP operation")


async def handle(
    catalog: Catalog, body: bytes, action: str, language: str = "en"
) -> tuple[int, bytes]:
    try:
        request = fromstring(body, forbid_dtd=True)
        payload = request.find(f"{{{SOAP}}}Body")
        if request.tag != f"{{{SOAP}}}Envelope" or payload is None or len(payload) != 1:
            raise ValueError("Invalid SOAP envelope")
        params = payload[0]
        prefix = f"{SONOS}#"
        action = action.strip().strip('"')
        method = action.removeprefix(prefix)
        if not action.startswith(prefix) or params.tag != f"{{{SONOS}}}{method}":
            raise ValueError("SOAPAction must match the request")
        root, reply = envelope()
        await dispatch(
            catalog, method, params, element(reply, f"{method}Response"), language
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
