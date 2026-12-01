# Docker

Docker kann den Dienst und den Import übernehmen. Lege zuerst `snipcast.toml` aus der Beispieldatei an. Compose bindet den Port standardmäßig an Loopback und speichert den Zustand im lokalen Verzeichnis `.snipcast/`. Der Container läuft mit UID und GID 1000. Unter Linux kannst du `SNIPCAST_UID` und `SNIPCAST_GID` auf die Werte deines Benutzers setzen.

```sh
mkdir .snipcast
docker compose build
docker compose run --rm snipcast sync --rss-only
docker compose up -d
```

Für deine persönliche Bibliothek führst du die Browseranmeldung auf dem Host aus. Setze dazu vor `uv run snipcast login` die Umgebungsvariable `SNIPCAST_DATA_DIR` auf den absoluten Pfad zu `.snipcast` im Projekt. Danach kann der Container mit `docker compose run --rm snipcast sync` dieselben Zugangsdaten verwenden. Für einen direkten LAN-Port setze `SNIPCAST_BIND` auf die LAN-Adresse des Rechners. Die Raumerkennung per SSDP funktioniert am einfachsten mit der CLI auf dem Host.
