# Snipcast

Play your Snipd queue and favorites on Sonos. Browse the podcasts you follow in the Sonos app and pick up an episode where you left off. From the terminal, you can send an episode straight to a room.

<p align="center">
  <img src="docs/snipcast-browse.png" width="590" alt="The snipcast browse feeds command lists Security Now (Audio) with the ID feed:security-now.">
</p>

## Play your first episode

Open the project directory on a computer on the same network as your speaker. You'll need Python 3.13 or later and uv. Try the *Security Now* example feed without a Snipd account. [Install uv](https://docs.astral.sh/uv/)

```sh
uv sync --locked
uv run snipcast --config snipcast.example.toml sync --rss-only
uv run snipcast browse feed:security-now
uv run snipcast speakers
```

Copy a full `ep:…` ID from the episode list and a room name from the speaker list. Use both in the playback command.

```sh
uv run snipcast play "ep:YOUR-ID" --room "Living Room"
```

## Use your Snipd library

Copy `snipcast.example.toml` to `snipcast.toml`. Run `uv run snipcast login` to sign in through your browser, then `uv run snipcast sync` to import your library.

| Action | Command |
| --- | --- |
| Open your queue | `uv run snipcast browse queue` |
| List your favorites | `uv run snipcast browse favorites` |
| List the podcasts you follow | `uv run snipcast browse shows` |
| Play an episode from the beginning | `uv run snipcast play "ep:YOUR-ID" --room "Living Room" --from-start` |

To browse and play episodes directly in the Sonos app, register Snipcast once as a private content service. [Set up the Sonos app](docs/sonos.md)

## Voice control with Cara

Run `uv run snipcast serve` to make the synced library and Sonos playback available over Streamable HTTP at `http://127.0.0.1:8765/mcp`. When Cara runs on the same machine, add the connection to its conversation plugins:

```python
from harnessed.plugins.mcp import MCP

session_plugins.append(MCP.http("snipcast", url="http://127.0.0.1:8765/mcp"))
```

For “Play the next episode in my queue in the kitchen”, Cara can read the queue in order with `snipcast_browse_episodes`, find the room with `snipcast_list_rooms`, and pass the episode ID and room name to `snipcast_play_episode`. Browsing also supports favorites and flags episodes without playable audio. Playback resumes at the saved position unless `from_start` is true.

If Cara runs on another machine, bind Snipcast to its LAN address with `--host` and use that address in the URL. Anyone with access to `/mcp` can read the library and start playback. Keep it on your trusted network and restrict any public Sonos reverse proxy to the Sonos endpoints.

[Snipd, feeds and playback progress](docs/snipd.md) · [Docker](docs/docker.md) · [Development](docs/development.md)
