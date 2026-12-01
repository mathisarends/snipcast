# Snipd verbinden

1. Kopiere `snipcast.example.toml` nach `snipcast.toml`. Für die automatische Feed-Suche kannst du `discover_feeds = true` setzen. Dabei sendet Snipcast Podcast-Titel an den öffentlichen Apple-Katalog.
2. Führe `uv run snipcast login` aus. Die Freigabe mit Leserechten erfolgt bei Snipd im Browser. Der lokale Rückruf verwendet `127.0.0.1:48917`.
3. Führe `uv run snipcast sync` aus. `uv run snipcast browse queue`, `browse favorites` und `browse shows` zeigen die importierte Bibliothek.

Alle Einstellungen lassen sich auch mit dem Präfix `SNIPCAST_` setzen, etwa `SNIPCAST_REFRESH_MINUTES=0`. Werte aus der gewählten TOML-Datei haben Vorrang.

Snipcast importiert die vollständige Warteschlange und alle Favoriten. Bei abonnierten Podcasts bestimmt `episodes_per_show` die Zahl der Folgen pro Sendung. Der Dienst aktualisiert die Bibliothek beim Start und anschließend standardmäßig alle 30 Minuten. `sync` stößt jederzeit eine Aktualisierung an. Ein unterbrochener Import lässt den letzten vollständigen Katalog verfügbar. Der eigenständige RSS-Import lässt sich mit `sync --rss-only` wiederholen.

**Wenn Audio fehlt.** Der Import meldet den Podcast-Namen und die Snipd-Show-ID. Trage unter `[feeds]` die Show-ID als Schlüssel und den RSS-Link als Wert ein und synchronisiere erneut. Eine explizite Zuordnung hat Vorrang. Snipcast vergleicht die RSS-GUID oder den Episodentitel im Feed der Sendung. Bei mehreren gleichnamigen Folgen kann das Veröffentlichungsdatum den Treffer eindeutig machen. Folgen ohne eindeutigen Audiotreffer bleiben sichtbar. Ein privater Feed funktioniert, wenn der Lautsprecher die enthaltene Audio-URL selbst abrufen kann. [Snipd-Werkzeuge](https://www.snipd.app/mcp)

**Hörfortschritt.** Beim ersten Start einer Folge verwendet Snipcast den von Snipd gelieferten Wiedereinstiegspunkt, sofern vorhanden. Danach haben die über den nativen Sonos-Dienst gemeldeten Positionen Vorrang und bleiben in SQLite erhalten. Bei einer vollständig gehörten Folge beginnt die nächste Wiedergabe am Anfang. Der direkte CLI-Player kann an einer gespeicherten Position einsteigen oder mit `--from-start` neu beginnen. Neue Positionsmeldungen kommen über den nativen Dienst. Snipd bietet derzeit keine dokumentierte MCP-Schreiboperation für den Hörfortschritt. [Sonos-Wiedereinstieg](https://docs.sonos.com/docs/save-resume-playback) · [Snipd MCP](https://www.snipd.app/mcp)
