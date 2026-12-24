# Development

Snipcast uses [FastAPI Canon](https://github.com/mathisarends/fastapi-canon) to register the Sonos endpoints and MCP tools as separate features. Canon checks the Sonos HTTP contracts at startup. The manifest and playback reporting endpoints use Pydantic models for JSON. The SMAPI endpoint returns SOAP responses and faults as XML.

[Smelt](https://github.com/mathisarends/smelt) checks layer boundaries, public names, JSON types and tests. It also checks that each Sonos route declares its operation ID, status and response model. For SOAP, `response_model=None` leaves the XML body to `SoapResponse`.

Use `uv run --locked smelt context snipcast/path.py --guide` to see the rules for a module. If no existing package prefix covers a new module, add it to the appropriate layer in [smelt.yml](../smelt.yml).

To review new findings on your branch, run `uv run --locked smelt check --changed --base origin/main --fail-on warning`. The [Smelt workflow](../.github/workflows/smelt.yml) checks the entire project on pull requests and pushes to `main`. Warnings and errors fail the check.

MCP tools declare the errors they can raise in [snipcast/mcp/errors.py](../snipcast/mcp/errors.py). Agents receive the code and message of a declared error. `fastapi-canon check errors` reports tools with a missing declaration. Run it with `--isolated`, because Canon cannot resolve packages from a `.venv` inside the project directory.

Run the development checks locally with `uv`.

```sh
uv run pytest -q
uv run --locked smelt check --fail-on warning
uv run --isolated --locked fastapi-canon check errors . --strict
uv run ty check
uv run ruff check
uv run ruff format --check
uv build
```

You can run the tests without a Snipd account or a Sonos speaker. They use a local MCP test server, simulated OAuth responses, podcast feeds and SOAP requests from the published sonosify client. [Sonos Music API](https://docs.sonos.com/docs/smapi) · [Snipd MCP](https://github.com/snipd-app/snipd-mcp)
