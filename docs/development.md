# Development

Snipcast registers its three Sonos endpoints as one FastAPI Canon feature. Canon checks their HTTP contracts at startup. The manifest and playback reporting endpoints use Pydantic models for JSON. The SMAPI endpoint returns SOAP responses and faults as XML. [FastAPI Canon](https://github.com/mathisarends/fastapi-canon)

```sh
uv run pytest -q
uv run ty check
uv run ruff check
uv run ruff format --check
uv build
```

You can run the tests without a Snipd account or a Sonos speaker. They use a local MCP test server, simulated OAuth responses, podcast feeds and SOAP requests from the published sonosify client. [Sonos Music API](https://docs.sonos.com/docs/smapi) · [Snipd MCP](https://github.com/snipd-app/snipd-mcp)
