# Docker

Use Docker Compose to run the Sonos service and import feeds. First copy `snipcast.example.toml` to `snipcast.toml`. Compose binds the port to the loopback address by default and stores the catalog and credentials in the local `.snipcast/` directory. The container runs with UID and GID 1000. On Linux, you can set `SNIPCAST_UID` and `SNIPCAST_GID` to match your user.

```sh
mkdir .snipcast
docker compose build
docker compose up -d
```

The container imports the configured feeds when it starts. To import your personal library, open <http://127.0.0.1:8765/login> on the Docker host.

To expose the port on your local network, set `SNIPCAST_BIND` to the host's LAN address. Sign in first, because `/login` only works through `127.0.0.1`. Room discovery over SSDP usually needs Snipcast to run directly on the host. In a container, play to `sonos-ip:ADDRESS` instead. Local playback also needs the host, because the image has no mpv.
