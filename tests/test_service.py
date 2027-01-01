import json
from pathlib import Path
from xml.etree import ElementTree as ET

import httpx
import httpx2
import pytest
from fastapi.testclient import TestClient
from fastapi_canon import check_app
from mcp import Client
from mcp.server.mcpserver import MCPServer
from sonosify import SpeakerClient

from snipcast.config import Config
from snipcast.features.library.domain import Episode
from snipcast.features.library.infrastructure.snipd import Snipd
from snipcast.features.library.infrastructure.sources import snipd_snapshot
from snipcast.features.library.presentation.smapi import SOAP, SONOS
from snipcast.features.playback.domain.models import require_audio_url
from snipcast.features.playback.infrastructure.sonos import SonosOutput
from snipcast.server import create_app
from snipcast.storage.catalog import Catalog


def test_sonos_http_contract(tmp_path: Path):
    app = create_app(Config(data_dir=tmp_path))
    report = check_app(app)
    assert report.complete and not report.issues
    paths = app.openapi()["paths"]
    manifest = paths["/manifest"]["get"]
    assert manifest["operationId"] == "manifest"
    assert manifest["responses"]["200"]["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/Manifest"
    }
    soap = paths["/smapi"]["post"]
    assert soap["operationId"] == "soap"
    assert "text/xml" in soap["requestBody"]["content"]
    assert set(soap["responses"]["200"]["content"]) == {"text/xml"}
    assert set(soap["responses"]["500"]["content"]) == {
        "text/xml",
        "application/problem+json",
    }
    reporting = paths["/v2.3/report/timePlayed"]["post"]
    assert reporting["operationId"] == "time_played"
    assert reporting["responses"]["200"]["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/PlaybackReportResponse"
    }


def test_login_validation_uses_canon_problem_and_request_log(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    app = create_app(Config(data_dir=tmp_path, refresh_minutes=0))
    operation = app.openapi()["paths"]["/login/callback"]["get"]
    assert "text/plain" in operation["responses"]["200"]["content"]
    assert "application/problem+json" in operation["responses"]["422"]["content"]
    oauth_code = "example-private-oauth-code"
    with TestClient(app) as client:
        response = client.get("/login/callback", params={"code": oauth_code})

    assert response.status_code == 422
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["code"] == "validation_error"
    assert response.json()["issues"][0]["path"] == ["query", "state"]

    stderr = capsys.readouterr().err
    assert oauth_code not in stderr
    records = [json.loads(line) for line in stderr.splitlines()]
    (request,) = [row for row in records if row["event"] == "http.request.completed"]
    assert request["request_id"] == response.headers["x-request-id"]
    assert request["operation"] == "finish_login"
    assert request["problem_code"] == "validation_error"
    assert request["status"] == 422


def test_canon_handles_routing_and_unexpected_errors(tmp_path: Path):
    data_file = tmp_path / "not-a-directory"
    data_file.touch()
    app = create_app(Config(data_dir=data_file, refresh_minutes=0))
    with TestClient(app, raise_server_exceptions=False) as client:
        wrong_method = client.post("/manifest")
        unavailable = client.post("/smapi", content="<bad/>")

    assert wrong_method.status_code == 405
    assert wrong_method.headers["allow"] == "GET"
    assert wrong_method.headers["content-type"] == "application/problem+json"
    assert wrong_method.json()["code"] == "http_405"
    assert unavailable.status_code == 500
    assert unavailable.headers["content-type"] == "application/problem+json"
    assert unavailable.json()["code"] == "internal_error"
    assert data_file.name not in unavailable.text


async def call(client: httpx.AsyncClient, method: str, **fields: str) -> ET.Element:
    root = ET.Element(f"{{{SOAP}}}Envelope")
    node = ET.SubElement(ET.SubElement(root, f"{{{SOAP}}}Body"), f"{{{SONOS}}}{method}")
    for name, value in fields.items():
        ET.SubElement(node, f"{{{SONOS}}}{name}").text = value
    response = await client.post(
        "/smapi",
        content=ET.tostring(root),
        headers={"SOAPAction": f'"{SONOS}#{method}"', "Content-Type": "text/xml"},
    )
    assert response.status_code == 200, response.text
    return ET.fromstring(response.content)


async def test_mcp_to_sonos_browse_playback_and_resume(tmp_path: Path):
    server = MCPServer("Podcast fixtures")
    episode = {
        "episode_id": "pilot",
        "show_id": "lab",
        "title": "Signal & noise",
        "show_title": "The Lab",
        "duration_seconds": 600,
        "publish_ts": "2026-01-02T00:00:00Z",
    }

    @server.tool()
    def followed_shows_list() -> dict:
        return {
            "data": {
                "shows": [
                    {
                        "show_id": "lab",
                        "title": "The Lab",
                        "rss_url": "https://lab.example/feed",
                    }
                ]
            }
        }

    @server.tool()
    def queue_list(include_ai_episode_details: bool) -> dict:
        assert not include_ai_episode_details
        return {"data": {"queue": [{**episode, "playback_position_seconds": 32.5}]}}

    @server.tool()
    def favorite_episodes_list(include_ai_episode_details: bool) -> dict:
        return {"data": {"episodes": [episode]}}

    @server.tool()
    def shows_episodes(show_id: str, include_ai_episode_details: bool) -> dict:
        assert show_id == "lab" and not include_ai_episode_details
        row = {k: v for k, v in episode.items() if not k.startswith("show_")}
        return {"data": {"episodes": [row]}}

    async def feed(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://lab.example/feed"
        return httpx.Response(
            200,
            text="""<rss><channel><title>The Lab</title><image><url>https://lab.example/cover.jpg</url></image>
          <item><guid>original</guid><title>Signal &amp; noise</title><description>Notes &amp; credits</description>
          <enclosure url="https://lab.example/audio.mp3?a=1&amp;b=2" type="audio/mpeg"/></item></channel></rss>""",
        )

    config = Config(data_dir=tmp_path)
    async with (
        Client(server) as mcp,
        httpx.AsyncClient(transport=httpx.MockTransport(feed)) as http,
    ):
        snapshot = await snipd_snapshot(await Snipd.connect(mcp.session), http, config)
    catalog = await Catalog.open(tmp_path)
    await catalog.replace("snipd", snapshot)
    transport = httpx.ASGITransport(app=create_app(config))
    async with httpx.AsyncClient(
        transport=transport, base_url="http://bridge"
    ) as client:
        manifest = (await client.get("/manifest")).json()
        assert manifest["schemaVersion"] == "1.0"
        endpoint = manifest["endpoints"][0]["uri"] + "/timePlayed"
        assert endpoint == "http://bridge/v2.3/report/timePlayed"
        root = await call(client, "getMetadata", id="root", index="1", count="2")
        assert root.findtext(".//{*}total") == "3"
        client.headers["Accept-Language"] = "de-DE"
        german = await call(client, "getMetadata", id="root", index="0", count="3")
        assert [
            node.text for node in german.findall(".//{*}mediaCollection/{*}title")
        ] == ["Warteschlange", "Favoriten", "Abonnierte Podcasts"]
        assert [node.text for node in root.findall(".//{*}mediaCollection/{*}id")] == [
            "favorites",
            "shows",
        ]
        details = await call(client, "getExtendedMetadata", id="ep:pilot")
        assert details.findtext(".//{*}type") == "EPISODE_NOTES"
        assert details.findtext(".//{*}albumArtURI") == "https://lab.example/cover.jpg"
        notes = await call(
            client, "getExtendedMetadataText", id="ep:pilot", type="EPISODE_NOTES"
        )
        assert (
            notes.findtext(".//{*}getExtendedMetadataTextResult") == "Notes & credits"
        )
        initial = await call(client, "getMediaURI", id="ep:pilot")
        assert initial.findtext(".//{*}offsetMillis") == "32500"
        assert (
            initial.findtext(".//{*}getMediaURIResult")
            == "https://lab.example/audio.mp3?a=1&b=2"
        )
        for play_id, elapsed, offset in [
            ("first", 10, 80000),
            ("first", 20, 20000),
            ("first", 15, 85000),
            ("second", 1, 12000),
            ("first", 50, 90000),
        ]:
            response = await client.post(
                endpoint,
                json={
                    "items": [
                        {
                            "objectId": "ep:pilot",
                            "positionMillis": offset,
                            "reportId": play_id,
                            "timeSincePlaybackMillis": elapsed,
                        }
                    ]
                },
            )
            assert response.status_code == 200
            assert response.json() == {
                "reports": {
                    "periodicIntervalMillis": 60000,
                    "sendPlaybackActions": True,
                }
            }
        resumed = await call(client, "getMediaURI", id="ep:pilot")
        assert resumed.findtext(".//{*}offsetMillis") == "12000"
        metadata = await call(client, "getMediaMetadata", id="ep:pilot")
        assert metadata.findtext(".//{*}semanticType") == "episode.podcast"

    commands = []

    def av_transport(req: httpx2.Request) -> httpx2.Response:
        command = ET.fromstring(req.content).find(f"{{{SOAP}}}Body")
        assert command is not None
        commands.append(command[0])
        return httpx2.Response(
            200,
            content=b"""<Envelope><Body><Response>
            <CurrentTransportState>PLAYING</CurrentTransportState>
            <TrackURI>https://lab.example/audio.mp3?a=1&amp;b=2</TrackURI>
            <RelTime>0:00:12</RelTime></Response></Body></Envelope>""",
        )

    item = await catalog.get("ep:pilot")
    assert isinstance(item, Episode)
    async with (
        httpx2.AsyncClient(transport=httpx2.MockTransport(av_transport)) as http2,
        SpeakerClient("127.0.0.1", http_client=http2) as speaker,
    ):
        output = SonosOutput(speaker, "sonos:127.0.0.1")
        await output.play(require_audio_url(item), item.title, item.resume_ms)
    assert [c.tag.rsplit("}", 1)[-1] for c in commands] == [
        "SetAVTransportURI",
        "Play",
        "Seek",
        "GetTransportInfo",
        "GetPositionInfo",
    ]
    assert commands[0].findtext("CurrentURI") == "https://lab.example/audio.mp3?a=1&b=2"
    assert commands[2].findtext("Target") == "0:00:12"


@pytest.mark.parametrize(
    "body,method",
    [
        ("<bad/>", "getMetadata"),
        (
            f'<s:Envelope xmlns:s="{SOAP}"><s:Body><getMediaURI xmlns="{SONOS}"><id>gone</id></getMediaURI></s:Body></s:Envelope>',
            "getMediaURI",
        ),
        (
            f'<s:Envelope xmlns:s="{SOAP}"><s:Body><getLastUpdate xmlns="{SONOS}"/></s:Body></s:Envelope>',
            "getMetadata",
        ),
    ],
)
async def test_invalid_requests_return_soap_faults(tmp_path, body, method):
    app = create_app(Config(data_dir=tmp_path))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://bridge"
    ) as client:
        response = await client.post(
            "/smapi", content=body, headers={"SOAPAction": f"{SONOS}#{method}"}
        )
    assert response.status_code == 500
    assert response.headers["content-type"] == "text/xml; charset=utf-8"
    assert ET.fromstring(response.content).find(f".//{{{SOAP}}}Fault") is not None
