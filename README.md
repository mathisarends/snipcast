# Snipcast

Snipcast is a multi-room podcast player for Sonos that plays your Snipd library. Ask your AI agent for an episode, skip ahead or move it to another room. You can also browse your podcasts in the Sonos app.

![Floor plan with an episode playing in the living room and kitchen. Snipcast tools are labeled where they act, such as set_rooms at the speakers and seek on the progress bar.](assets/tools.svg)

Your agent sees each tool with the prefix `snipcast_`.

## Play your first episode

You'll need Python 3.13 or later, [uv](https://docs.astral.sh/uv/) and a computer on the same network as your speaker. This example feed works without a Snipd account:

```sh
uv sync --locked
uv run snipcast --config snipcast.example.toml
```

Connect your agent to `http://127.0.0.1:8765/mcp`. In Claude Code, run this in a second terminal:

```sh
claude mcp add --transport http snipcast http://127.0.0.1:8765/mcp
```

Then ask for what you want to hear:

- “Play the latest Security Now episode in the living room.”
- “Go back 30 seconds and turn it down a little.”
- “Play it in the kitchen too.”
- “Move it to the bedroom.”

> [!NOTE]
> The server has no password. Keep it on your home network.

## Use your Snipd library

Copy `snipcast.example.toml` to `snipcast.toml` and start `uv run snipcast`. Open <http://127.0.0.1:8765/login> on the same computer and grant read access. Snipcast imports your library and refreshes it every 30 minutes.

Audio comes from each podcast's RSS feed. Set `discover_feeds = true` to find feeds through Apple's podcast directory, or add them under `[feeds]`.

## Play in several rooms

Name all the rooms you want, such as “Play this in the living room and kitchen”. Snipcast groups them in Sonos and keeps your place. Rooms you add must be idle and ungrouped. Rooms you leave out stop playing.

## Play on your computer

Install [mpv](https://mpv.io/installation/) 0.38 or newer on the computer running Snipcast. Then ask your agent to play an episode locally, at 1.5x speed if you like.

## Browse in the Sonos app

Give Snipcast an HTTPS address that your phone and speakers can reach, and set it as `public_url`. Then [create a sandbox integration](https://docs.sonos.com/docs/test-your-service) with playback reporting and these values:

| Field | Value |
| --- | --- |
| SMAPI Endpoint | `https://YOUR_ADDRESS/smapi` |
| Reporting Endpoint | `https://YOUR_ADDRESS/v2.3/report` |
| Manifest URI | `https://YOUR_ADDRESS/manifest` |
| Authentication Method | Anonymous |
| Brand Assets | Icons in [`brand/`](brand) |

## Run it in Docker

Create `snipcast.toml`, then run `mkdir .snipcast` and `docker compose up -d --build`. Containers usually can't discover rooms, so play to `sonos-ip:ADDRESS` with your speaker's IP address.
