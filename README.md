# Snipcast

Play your Snipd queue and favorites on Sonos or on your computer. Ask your AI agent for an episode, skip ahead or move it to another room. You can also browse your podcasts in the Sonos app and pick up where you left off.

Snipcast is a small server on your home network. Agents control it over MCP, and the Sonos app uses it as a music service.

## Play your first episode

Open the project directory on a computer on the same network as your speaker. You'll need Python 3.13 or later and uv. Try the *Security Now* example feed without a Snipd account. [Install uv](https://docs.astral.sh/uv/)

```sh
uv sync --locked
uv run snipcast --config snipcast.example.toml
```

The server imports the feed when it starts. Connect your agent to `http://127.0.0.1:8765/mcp`. In Claude Code, run this in a second terminal:

```sh
claude mcp add --transport http snipcast http://127.0.0.1:8765/mcp
```

Then ask for what you want to hear:

- “Which Sonos rooms do I have?”
- “Play the latest Security Now episode in the living room.”
- “Go back 30 seconds and turn it down a little.”
- “Move it to the kitchen.”

[See all tools](docs/controls.md)

## Use your Snipd library

Copy `snipcast.example.toml` to `snipcast.toml` and start the server with `uv run snipcast`. Open <http://127.0.0.1:8765/login> in a browser on the same computer and grant read access. Snipcast then imports your queue, favorites and followed podcasts, and refreshes them every 30 minutes. [Snipd setup](docs/snipd.md)

## Play on your computer

Install mpv 0.38 or newer on the computer running Snipcast and put `mpv` on its PATH. Then ask your agent to play an episode locally, at 1.5x speed if you like. Local audio uses that computer's default audio device. [Install mpv](https://mpv.io/installation/)

Set `default_output = "local"` or `default_output = "sonos:Living Room"` at the top of `snipcast.toml` to skip naming the output each time.

## Browse in the Sonos app

Register Snipcast once as a private content service. Your queue, favorites and podcasts then appear in the Sonos app. [Set up the Sonos app](docs/sonos.md)

> [!NOTE]
> The server has no password. Keep it on your home network.

[Tools](docs/controls.md) · [HTTP API](docs/playback.md) · [Docker](docs/docker.md) · [Development](docs/development.md)
