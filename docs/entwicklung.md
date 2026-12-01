# Entwicklung

Die drei Sonos-Endpunkte sind als gemeinsames Feature in FastAPI Canon registriert. Beim Start prüft Canon ihre HTTP-Verträge. Manifest und Wiedergabeberichte verwenden Pydantic-Modelle für JSON. Der SMAPI-Endpunkt liefert SOAP-Antworten und SOAP-Faults als XML. [FastAPI Canon](https://github.com/mathisarends/fastapi-canon)

```sh
uv run pytest -q
uv run ty check
uv run ruff check
uv run ruff format --check
uv build
```

Die Tests verwenden einen lokalen MCP-Testserver, simulierte OAuth-Antworten, Podcast-Feeds und die SOAP-Anfragen des veröffentlichten sonosify-Clients. Sie benötigen weder ein Konto noch einen Lautsprecher. [Sonos Music API](https://docs.sonos.com/docs/smapi) · [Snipd MCP](https://github.com/snipd-app/snipd-mcp)
