# Control Snipcast from an agent

Start the server with `uv run snipcast` and connect your agent to `http://127.0.0.1:8765/mcp`.

| Task | Tool |
| --- | --- |
| List followed podcasts or RSS feeds | `snipcast_list_shows` |
| List the queue, favorites or one podcast | `snipcast_browse_episodes` |
| Find an episode | `snipcast_search_episodes` |
| Import the latest library now | `snipcast_sync_library` |
| See what is playing | `snipcast_get_playback` |
| Start, pause or continue | `snipcast_play_episode`, `snipcast_pause_output`, `snipcast_resume_output` |
| Jump to a time or skip | `snipcast_seek` |
| Change speed or volume | `snipcast_set_speed`, `snipcast_set_volume` |
| Move to another output | `snipcast_switch_output` |
| List Sonos rooms | `snipcast_list_rooms` |

Playback tools act on episodes started with `snipcast_play_episode`. Search covers the titles and podcast names of your synced library, not all of Snipd.

## Outputs

An output is `local`, `sonos:Living Room` or `sonos-ip:ADDRESS`. Use the address of a standalone speaker or a group coordinator if room discovery doesn't work. If the agent names no output, tools use `default_output` from `snipcast.toml`.

`snipcast_switch_output` starts the destination at the live position and pauses the source once playback is confirmed. Both outputs need access to the episode's audio URL. To group several rooms, use the [HTTP API](playback.md).

## Speed

Local playback runs from 0.5x to 3x and keeps the pitch. `snipcast_set_speed` changes the current episode. To start every local episode faster, set `default_speed` in `snipcast.toml`. Sonos plays at normal speed and ignores `default_speed`. Asking for another speed there returns an error.

## Resume and volume

`snipcast_resume_output` continues a paused episode. If playback has stopped, it starts the output's last episode at its saved position. Pausing, seeking and switching outputs save the position.

On Sonos, the volume applies to the whole group. Locally, it changes the mpv player and leaves the system volume alone. A new local player starts at 100.
