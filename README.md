# Snipcast

Play your Snipd queue and favorites on Sonos or on your computer. Browse the podcasts you follow in the Sonos app and pick up an episode where you left off. From the terminal, you can send an episode straight to a room.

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

## Play locally and switch outputs

For local audio, install mpv 0.38 or newer on the computer running Snipcast and put `mpv` on its PATH. Snipcast starts a background player on that computer's default audio device. CLI commands and the MCP server share the player when they use the same data directory. [mpv installation](https://mpv.io/installation/)

```sh
uv run snipcast play "ep:YOUR-ID" --output local
uv run snipcast switch --from local --to "sonos:Living Room"
uv run snipcast switch --from "sonos:Living Room" --to "sonos:Kitchen"
uv run snipcast switch --from "sonos:Kitchen" --to local
uv run snipcast pause --output local
```

Use `switch` for an episode started with Snipcast's direct playback commands. It reads the live position, starts the destination there, then pauses the source once playback is confirmed. Both outputs need access to the episode's audio URL. Switching and pausing save the position for the next `play`.

With `snipcast serve` running, you can also [control playback over HTTP](docs/playback.md). Add rooms to a synchronized Sonos group, move the episode, or pause and resume it.

Set `default_output = "local"` or `default_output = "sonos:Living Room"` at the top of `snipcast.toml` to omit the target on `play` and `pause`. An explicit target overrides this setting. Room names come from `snipcast speakers`. The CLI also accepts `sonos-ip:ADDRESS` for a standalone speaker or group coordinator.

## Use your Snipd library

Copy `snipcast.example.toml` to `snipcast.toml`. Run `uv run snipcast login` to sign in through your browser, then `uv run snipcast sync` to import your library.

| Action | Command |
| --- | --- |
| Open your queue | `uv run snipcast browse queue` |
| List your favorites | `uv run snipcast browse favorites` |
| List the podcasts you follow | `uv run snipcast browse shows` |
| Play an episode from the beginning | `uv run snipcast play "ep:YOUR-ID" --room "Living Room" --from-start` |

To browse and play episodes directly in the Sonos app, register Snipcast once as a private content service. [Set up the Sonos app](docs/sonos.md)
