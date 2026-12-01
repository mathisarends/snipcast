# Als Dienst in der Sonos-App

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
| Brand Assets | [Dienstsymbol 40 px](../brand/service-40.svg) · [Dienstsymbol 400 px](../brand/service-400.svg) · [Wortlogo](../brand/wordmark.svg) · [Badge](../brand/badge.svg) |
| Service Description / Promo | „Deine Snipd-Podcasts auf Sonos.“ / „Warteschlange und Favoriten im eigenen Heimnetz hören.“ |

Ergänze die allgemeinen Pflichtfelder und deine Sonos-ID unter **Service Deployment Settings**. Speichere und sende die Konfiguration. Aktiviere die Wiedergabeberichte für Updates während der Wiedergabe und am Ende eines Titels. Anschließend lässt sich Snipcast auf dem freigeschalteten System als Inhaltsdienst hinzufügen. Das ist eine private Entwicklungsintegration. Die Veröffentlichung im Sonos-Katalog erfordert die separate Freigabe durch Sonos. [Sandbox einrichten](https://docs.sonos.com/docs/test-your-service) · [Wiedergabeberichte](https://docs.sonos.com/docs/add-reporting)

Manche ältere Systeme bieten `http://LAUTSPRECHER-IP:1400/customsd.htm` für einen lokalen Entwicklungsdienst an. Liefert der Lautsprecher dort HTTP 403, nutze die Sandbox. Die direkte CLI-Wiedergabe funktioniert auch vor der Registrierung. Mit `uv run snipcast play "ep:DEINE-ID" --ip LAUTSPRECHER-IP` erreichst du einen einzelnen Lautsprecher oder den Koordinator einer Gruppe. [sonosify](https://github.com/mathisarends/sonosify)
