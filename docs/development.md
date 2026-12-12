# Development

Snipcast uses [FastAPI Canon](https://github.com/mathisarends/fastapi-canon) to register the Sonos endpoints and MCP tools as separate features. Canon checks the Sonos HTTP contracts at startup. The manifest and playback reporting endpoints use Pydantic models for JSON. The SMAPI endpoint returns SOAP responses and faults as XML.

[Smelt](https://github.com/mathisarends/smelt) checks imports, FastAPI Canon router conventions and tests. When adding a module, check its layer with `uv run smelt context snipcast/path.py`. If no existing package prefix covers it, add the module to the appropriate layer in [smelt.yml](../smelt.yml).

Run the development checks locally with `uv`.

```sh
uv run pytest -q
uv run smelt check --fail-on warning
uv run ty check
uv run ruff check
uv run ruff format --check
uv build
```

You can run the tests without a Snipd account or a Sonos speaker. They use a local MCP test server, simulated OAuth responses, podcast feeds and SOAP requests from the published sonosify client. [Sonos Music API](https://docs.sonos.com/docs/smapi) · [Snipd MCP](https://github.com/snipd-app/snipd-mcp)
