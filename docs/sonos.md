# Set up Snipcast in the Sonos app

Run Snipcast on a computer that both the Sonos app and your speaker can reach. If your HTTPS reverse proxy runs on the same computer, start the service with `uv run snipcast serve`. It listens on `127.0.0.1:8765`. For a direct LAN test, use `--host` to bind it to the computer's LAN address.

Set `public_url` to the base URL the app and speaker can reach. Keep the service on your home network. Anyone who can reach its anonymous endpoint can access your library.

In the Sonos Developer Portal, create a **Content Integration (Sandbox)**. Replace `BASE` below with the HTTPS base URL reachable from your devices. It needs a valid certificate.

| Field | Value |
| --- | --- |
| Service Name | Snipcast |
| SMAPI Endpoint | `BASE/smapi` |
| Authentication Method | Anonymous |
| Polling Interval | 60 seconds |
| Reporting Endpoint | `BASE/v2.3/report` |
| Manifest URI, if requested | `BASE/manifest` |
| Brand Assets | [40 px service icon](../brand/service-40.svg) · [400 px service icon](../brand/service-400.svg) · [Wordmark](../brand/wordmark.svg) · [Badge](../brand/badge.svg) |
| Service Description / Promo | “Your Snipd podcasts on Sonos.” / “Listen to your queue and favorites on your home network.” |

Fill in the other required fields and enter your Sonos ID under **Service Deployment Settings**. Save and submit the configuration.

Enable playback reporting for updates during playback and at the end of each track. You can then add Snipcast as a content service on the Sonos system you authorized. Publishing this private integration in the Sonos catalog requires separate approval from Sonos. [Set up a sandbox](https://docs.sonos.com/docs/test-your-service) · [Playback reporting](https://docs.sonos.com/docs/add-reporting)

Some older systems offer `http://SPEAKER-IP:1400/customsd.htm` for registering a local development service. If the speaker returns HTTP 403, use the sandbox.

You can play an episode from the CLI before you register the service. Run `uv run snipcast play "ep:YOUR-ID" --ip SPEAKER-IP` with the IP address of a standalone speaker or a group coordinator. [sonosify](https://github.com/mathisarends/sonosify)
