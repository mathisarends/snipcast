# Connect your Snipd account

1. Copy `snipcast.example.toml` to `snipcast.toml`. To find feeds automatically, set `discover_feeds = true`. This sends podcast titles to Apple's public podcast catalog.
2. Run `uv run snipcast` and open <http://127.0.0.1:8765/login> in a browser on the same computer. Grant read access.
3. Snipcast imports your library in the background. Ask your agent what is in your queue.

If Snipcast runs on another computer, forward the port with `ssh -L 8765:127.0.0.1:8765 USER@HOST` and open the same address. Snipcast keeps the sign-in in its data directory and renews it. If access expires, open `/login` again. This also connects a different account.

You can also set any option through an environment variable with the `SNIPCAST_` prefix, such as `SNIPCAST_REFRESH_MINUTES=0`. Values in the selected TOML file take precedence.

Snipcast imports your entire queue and all your favorites. For podcasts you follow, `episodes_per_show` sets how many episodes to import per show. The service refreshes your library at startup and every 30 minutes by default.

Use the `snipcast_sync_library` tool to refresh it at any time. If an import is interrupted, the last complete catalog stays available. RSS feeds that don't belong to a show in your Snipd library appear under “RSS podcasts”.

## If an episode is missing audio

`snipcast_sync_library` returns the names and Snipd show IDs of these podcasts. Under `[feeds]`, add the show ID as the key and the RSS feed URL as its value, then sync again. This mapping takes precedence over feed discovery.

Snipcast matches each episode by its RSS GUID or title. If several episodes share a title, the release date can help identify the right one. Episodes without a unique audio match still appear in the library. Private feeds work if the speaker can fetch the audio URL directly. [Snipd tools](https://www.snipd.app/mcp)

## Playback progress

The first time you play an episode, Snipcast uses the position from Snipd if one is available. The Sonos service then reports your progress, and Snipcast saves it locally in SQLite. The next time you play a finished episode, it starts at the beginning.

Agents can resume from a saved position or start over with `from_start`. New progress reports come from playback through the Sonos service. Snipd's documented MCP tools provide read access to progress. [Sonos playback progress](https://docs.sonos.com/docs/save-resume-playback) · [Snipd MCP](https://www.snipd.app/mcp)
