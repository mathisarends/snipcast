# Control Sonos playback over HTTP

Run `uv run snipcast serve` on the speaker network. The server listens on `127.0.0.1:8765` by default. Keep these unauthenticated routes private. Anyone who can reach them can see episode titles and control the speakers.

Start an episode with `snipcast play` or the `snipcast_play_episode` MCP tool. Use the same data directory as the server. These routes manage direct Sonos playback. They exclude local mpv and streams started independently in the Sonos app.

## Find the session

```sh
curl http://127.0.0.1:8765/speakers
curl http://127.0.0.1:8765/playback
```

`GET /speakers` lists each visible room's `name` and `coordinator`. Rooms with the same coordinator play together. `GET /playback` lists playing and paused sessions, one per active group. An empty list means no matching sessions were found.

```json
[{
  "id": "abc123",
  "episode_id": "ep:pilot",
  "episode": "Pilot",
  "position_ms": 1397000,
  "state": "playing",
  "outputs": ["Living Room"]
}]
```

## Add a room, then move the episode

Replace `abc123` with the session ID. Send the full set of desired rooms each time. Use exact room names without a `sonos:` prefix. Repeating the same selection leaves playback running.

```sh
session=http://127.0.0.1:8765/playback/abc123
curl -X PUT "$session/outputs" --json '{"outputs":["Living Room","Kitchen"]}'
curl -X PUT "$session/outputs" --json '{"outputs":["Kitchen"]}'
curl -X PATCH "$session" --json '{"state":"paused"}'
curl -X PATCH "$session" --json '{"state":"playing"}'
```

Each change returns the updated session. Its ID survives transfers and server restarts. Starting another episode on that output replaces the ID.

While the coordinator stays selected, Snipcast uses Sonos grouping. To remove the coordinator, resume playback first. Snipcast starts a new coordinator at the live position and confirms playback before pausing the old group. You may hear a short overlap or repetition.

Use idle, standalone rooms for additions. An unknown session returns `404`. A busy room, an ambiguous name or a changed track returns `409`. Invalid request bodies return `422`. If Sonos is unavailable, the server returns `503`. Group changes involve several device commands. After a failure, refresh both lists before retrying.
