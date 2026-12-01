# Snipcast

Höre deine Snipd-Warteschlange und deine Favoriten auf Sonos. In der Sonos-App kannst du abonnierte Podcasts durchstöbern und eine Folge an der gespeicherten Stelle fortsetzen. Vom Terminal aus spielst du sie direkt in einem Raum ab.

<p align="center">
  <img src="docs/snipcast-browse.png" width="590" alt="Die Ausgabe von snipcast browse feeds zeigt Security Now (Audio) mit der ID feed:security-now.">
</p>

## Erste Folge abspielen

Öffne das Projektverzeichnis auf einem Rechner im selben Netz wie dein Lautsprecher. Du brauchst Python ab 3.13 und [uv](https://docs.astral.sh/uv/). Mit dem Beispielfeed *Security Now* kannst du die Wiedergabe ohne Snipd-Konto ausprobieren.

```sh
uv sync --locked
uv run snipcast --config snipcast.example.toml sync --rss-only
uv run snipcast browse feed:security-now
uv run snipcast speakers
```

Kopiere eine vollständige `ep:…`-ID aus der Folgenliste und den Raumnamen aus der Lautsprecherliste in den Wiedergabebefehl.

```sh
uv run snipcast play "ep:DEINE-ID" --room "Wohnzimmer"
```

## Eigene Bibliothek nutzen

Kopiere `snipcast.example.toml` nach `snipcast.toml`. Melde dich mit `uv run snipcast login` im Browser bei Snipd an und importiere deine Bibliothek mit `uv run snipcast sync`.

| Aktion | Befehl |
| --- | --- |
| Warteschlange öffnen | `uv run snipcast browse queue` |
| Favoriten anzeigen | `uv run snipcast browse favorites` |
| Abonnierte Podcasts anzeigen | `uv run snipcast browse shows` |
| Folge von vorn starten | `uv run snipcast play "ep:DEINE-ID" --room "Wohnzimmer" --from-start` |

Für die Wiedergabe direkt in der Sonos-App registrierst du Snipcast einmal als privaten Inhaltsdienst. [Sonos-App einrichten](docs/sonos.md)

[Snipd, Feeds und Hörfortschritt](docs/snipd.md) · [Docker](docs/docker.md) · [Entwicklung](docs/entwicklung.md)
