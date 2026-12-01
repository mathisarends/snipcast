<img src="brand/service-40.svg" width="40" height="40" alt="">

# Snipcast

Deine Snipd-Warteschlange auf Sonos. Durchstöbere Favoriten und abonnierte Podcasts mit Cover, Episodennotizen und Hörfortschritt direkt in der Sonos-App. Über die Kommandozeile kannst du eine Folge auch gezielt in einem Raum starten.

Snipcast läuft auf einem Rechner im Heimnetz. Snipd liefert die persönliche Bibliothek über MCP, die Podcast-Feeds liefern das Audio und sonosify steuert den Lautsprecher. Für den Betrieb brauchst du Python ab 3.13 und uv. [sonosify](https://github.com/mathisarends/sonosify) · [uv installieren](https://docs.astral.sh/uv/)

## Ohne Konto ausprobieren

Der mitgelieferte Beispielfeed enthält die Audiosendung *Security Now*. Diese Befehle importieren den Feed und zeigen abspielbare Folgen mit ihrer ID.

```sh
uv sync --locked
uv run snipcast --config snipcast.example.toml sync --rss-only
uv run snipcast browse feed:security-now
uv run snipcast speakers
```

Kopiere eine vollständige `ep:…`-ID und den gewünschten Raumnamen aus der Ausgabe. Mit dem folgenden Befehl startet die Wiedergabe in diesem Raum. Für einen Gruppenkoordinator mit bekannter Adresse kannst du auch `--ip` verwenden.

```sh
uv run snipcast play "ep:DEINE-ID" --room "Wohnzimmer"
```

## Snipd verbinden

1. Kopiere `snipcast.example.toml` nach `snipcast.toml`. Für die automatische Feed-Suche kannst du `discover_feeds = true` setzen. Dabei sendet Snipcast Podcast-Titel an den öffentlichen Apple-Katalog.
2. Führe `uv run snipcast login` aus. Die Freigabe mit Leserechten erfolgt bei Snipd im Browser. Der lokale Rückruf verwendet `127.0.0.1:48917`.
3. Führe `uv run snipcast sync` aus. `uv run snipcast browse queue`, `browse favorites` und `browse shows` zeigen die importierte Bibliothek.

Alle Einstellungen lassen sich auch mit dem Präfix `SNIPCAST_` setzen, etwa `SNIPCAST_REFRESH_MINUTES=0`. Werte aus der gewählten TOML-Datei haben Vorrang.

Snipcast importiert die vollständige Warteschlange und alle Favoriten. Bei abonnierten Podcasts bestimmt `episodes_per_show` die Zahl der Folgen pro Sendung. Der Dienst aktualisiert die Bibliothek beim Start und anschließend standardmäßig alle 30 Minuten. `sync` stößt jederzeit eine Aktualisierung an. Ein unterbrochener Import lässt den letzten vollständigen Katalog verfügbar. Der eigenständige RSS-Import lässt sich mit `sync --rss-only` wiederholen.

**Wenn Audio fehlt.** Der Import meldet den Podcast-Namen und die Snipd-Show-ID. Trage unter `[feeds]` die Show-ID als Schlüssel und den RSS-Link als Wert ein und synchronisiere erneut. Eine explizite Zuordnung hat Vorrang. Snipcast vergleicht die RSS-GUID oder den Episodentitel im Feed der Sendung. Bei mehreren gleichnamigen Folgen kann das Veröffentlichungsdatum den Treffer eindeutig machen. Folgen ohne eindeutigen Audiotreffer bleiben sichtbar. Ein privater Feed funktioniert, wenn der Lautsprecher die enthaltene Audio-URL selbst abrufen kann. [Snipd-Werkzeuge](https://www.snipd.app/mcp)

**Hörfortschritt.** Beim ersten Start einer Folge verwendet Snipcast den von Snipd gelieferten Wiedereinstiegspunkt, sofern vorhanden. Danach haben die über den nativen Sonos-Dienst gemeldeten Positionen Vorrang und bleiben in SQLite erhalten. Bei einer vollständig gehörten Folge beginnt die nächste Wiedergabe am Anfang. Der direkte CLI-Player kann an einer gespeicherten Position einsteigen oder mit `--from-start` neu beginnen. Neue Positionsmeldungen kommen über den nativen Dienst. Snipd bietet derzeit keine dokumentierte MCP-Schreiboperation für den Hörfortschritt. [Sonos-Wiedereinstieg](https://docs.sonos.com/docs/save-resume-playback) · [Snipd MCP](https://www.snipd.app/mcp)

## Als Dienst in der Sonos-App

Starte den Adapter auf einem Rechner, den die Sonos-App und der Lautsprecher erreichen. Für einen HTTPS-Reverse-Proxy auf demselben Rechner genügt `uv run snipcast serve` auf `127.0.0.1:8765`. Für einen direkten LAN-Test bindest du ihn mit `--host` an die LAN-Adresse. Setze `public_url` auf die von App und Player erreichbare Basisadresse. Der anonyme Sonos-Endpunkt gibt allen Clients mit Netzwerkzugang Zugriff auf diese persönliche Bibliothek. Beschränke ihn auf dein Heimnetz.

Lege im Sonos Developer Portal eine **Content Integration (Sandbox)** an. Trage für `BASE` deine für die Geräte erreichbare HTTPS-Adresse mit gültigem Zertifikat ein.

| Feld | Wert |
| --- | --- |
| Service Name | Snipcast |
| SMAPI Endpoint | `BASE/smapi` |
| Authentication Method | Anonymous |
| Polling Interval | 60 Sekunden |
| Reporting Endpoint | `BASE/v2.3/report` |
| Manifest URI, falls abgefragt | `BASE/manifest` |
| Brand Assets | [Dienstsymbol 40 px](brand/service-40.svg) · [Dienstsymbol 400 px](brand/service-400.svg) · [Wortlogo](brand/wordmark.svg) · [Badge](brand/badge.svg) |
| Service Description / Promo | „Deine Snipd-Podcasts auf Sonos.“ / „Warteschlange und Favoriten im eigenen Heimnetz hören.“ |

Ergänze die allgemeinen Pflichtfelder und deine Sonos-ID unter **Service Deployment Settings**. Speichere und sende die Konfiguration. Aktiviere die Wiedergabeberichte für Updates während der Wiedergabe und am Ende eines Titels. Anschließend lässt sich Snipcast auf dem freigeschalteten System als Inhaltsdienst hinzufügen. Das ist eine private Entwicklungsintegration. Die Veröffentlichung im Sonos-Katalog erfordert die separate Freigabe durch Sonos. [Sandbox einrichten](https://docs.sonos.com/docs/test-your-service) · [Wiedergabeberichte](https://docs.sonos.com/docs/add-reporting)

Manche ältere Systeme bieten `http://LAUTSPRECHER-IP:1400/customsd.htm` für einen lokalen Entwicklungsdienst an. Liefert der Lautsprecher dort HTTP 403, nutze die Sandbox. Die direkte CLI-Wiedergabe ist unabhängig von der Registrierung.

## Docker

Docker kann den Dienst und den Import übernehmen. Lege zuerst `snipcast.toml` aus der Beispieldatei an. Compose bindet den Port standardmäßig an Loopback und speichert den Zustand im lokalen Verzeichnis `.snipcast/`. Der Container läuft mit UID und GID 1000. Unter Linux kannst du `SNIPCAST_UID` und `SNIPCAST_GID` auf die Werte deines Benutzers setzen.

```sh
mkdir .snipcast
docker compose build
docker compose run --rm snipcast sync --rss-only
docker compose up -d
```

Für deine persönliche Bibliothek führst du die Browseranmeldung auf dem Host aus. Setze dazu vor `uv run snipcast login` die Umgebungsvariable `SNIPCAST_DATA_DIR` auf den absoluten Pfad zu `.snipcast` im Projekt. Danach kann der Container mit `docker compose run --rm snipcast sync` dieselben Zugangsdaten verwenden. Für einen direkten LAN-Port setze `SNIPCAST_BIND` auf die LAN-Adresse des Rechners. Die Raumerkennung per SSDP funktioniert am einfachsten mit der CLI auf dem Host.

## Entwicklung

Die drei Sonos-Endpunkte sind als gemeinsames Feature in FastAPI Canon registriert. Beim Start prüft Canon ihre HTTP-Verträge. Manifest und Wiedergabeberichte verwenden Pydantic-Modelle für JSON. Der SMAPI-Endpunkt liefert SOAP-Antworten und SOAP-Faults als XML. [FastAPI Canon](https://github.com/mathisarends/fastapi-canon)

```sh
uv run pytest -q
uv run ty check
uv run ruff check
uv run ruff format --check
uv build
```

Die Tests verwenden einen lokalen MCP-Testserver, simulierte OAuth-Antworten, Podcast-Feeds und die SOAP-Anfragen des veröffentlichten sonosify-Clients. Sie benötigen weder ein Konto noch einen Lautsprecher. [Sonos Music API](https://docs.sonos.com/docs/smapi) · [Snipd MCP](https://github.com/snipd-app/snipd-mcp)
