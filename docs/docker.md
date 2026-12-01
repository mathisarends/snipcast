# Docker

Use Docker Compose to run the Sonos service and import feeds. First copy `snipcast.example.toml` to `snipcast.toml`. Compose binds the port to the loopback address by default and stores the catalog and credentials in the local `.snipcast/` directory. The container runs with UID and GID 1000. On Linux, you can set `SNIPCAST_UID` and `SNIPCAST_GID` to match your user.

```sh
mkdir .snipcast
docker compose build
docker compose run --rm snipcast sync --rss-only
docker compose up -d
```

To import your personal library, sign in on the host. Set `SNIPCAST_DATA_DIR` to the absolute path of the project's `.snipcast` directory, then run `uv run snipcast login`. The container can now use those credentials when you run `docker compose run --rm snipcast sync`.

To expose the port on your local network, set `SNIPCAST_BIND` to the host's LAN address. For room discovery over SSDP, the simplest option is to run the CLI on the host.
