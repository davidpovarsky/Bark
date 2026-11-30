# iTorah Shortcuts Hub — native Oracle push server

This integration replaces the Cloudflare Worker with the native Bark HTTP/APNs server. The branch does not by itself prove a production deployment or a TestFlight release.

## Reproducible build

Obtain a clean checkout of https://github.com/Finb/bark-server at commit `a365aa9ddc9362495efffb3db4358b7c12beb963`. From this integration repository, run `python3 Integration/OraclePush/apply_native_server.py /path/to/clean/bark-server`. The overlay rejects a different commit or dirty tree, removes the embedded upstream provider key, and configures iTorah's own provider settings. Format the modified Go source and build from the upstream checkout with `CGO_ENABLED=0 GOOS=linux GOARCH=arm64 go build -trimpath -o itorah-push-arm64 .`. Verify the checksum during transfer. Build on the development host rather than filling the nearly-full Oracle disk with a second toolchain or cache.

## Staging

Run under a dedicated authorized service account, with a private data directory, and bind only to loopback:

```sh
ITORAH_APNS_STAGING=1 ./itorah-push-arm64 --addr 127.0.0.1:38260 --data /path/to/private/data
```

The verified public staging URL is https://torah-social.tail0a6c7d.ts.net:10000/itorah-push/. The existing public Oracle Tailscale Funnel on port 10000 has a dedicated /itorah-push mount routed to the staging gateway on 127.0.0.1:38263; the client needs no Tailscale or VPN connection. Public DNS and TLS validation succeeded for the base path, /ping and /healthz. In staging the gateway deliberately rejects registration and push requests with HTTP 503; never expose the raw Bark backend. Keep the pre-existing GSD and other routes unchanged. Production APNs delivery and authenticated pairing remain release gates.

## Production gates

- Register `com.itorah.shortcuts.hub`, its Widget, NotificationServiceExtension and NotificationContent identifiers, and associate `group.com.itorah.shortcuts.hub` with the applicable targets. Use the existing iTorah Apple Developer team and correct capabilities.
- Obtain an authorized APNs provider key for the app. Configure the server's `APNS_TOPIC`, `APNS_TEAM_ID`, `APNS_KEY_ID`, `APNS_PRIVATE_KEY_FILE` and `APNS_ENVIRONMENT=production` using protected server-side configuration. Never commit a .p8 key or provider credentials; never use upstream credentials. Remove staging mode only after the production configuration and authentication are validated.
- Arrange authorized service persistence, private TLS routing, backups and monitoring. Verify that iPhone/iPad can reach the endpoint. Do not overwrite an existing deployment or retire migrated source data until the destination is verified and in-use files are excluded.
- Sign all targets using the appropriate App Store distribution profiles and archive/validate before uploading to TestFlight. TestFlight upload/processing and on-device registration, actual push delivery, and Shortcuts execution must each be independently verified.
- Do not claim the complete MCP-to-device Shortcuts workflow is working until a separate permission-aware end-to-end test succeeds.

## Owner-approved device enrollment

The public gateway accepts JSON POST `/register` with the device APNs token and its unique Keychain installation credential. An unapproved installation receives only an expiring eight-digit pairing code (HTTP 202). Match the code shown on the owner's physical device, then approve locally as the dedicated service account using `public_gateway.py --approve <code>`. Refresh registration in the app. A paired installation receives a separate random push capability; this is used only in POST `/push` JSON and never in a registration URL. Unapproved push keys are rejected; no public approval endpoint exists. Do not approve synthetic test requests in production. The deployed staging gateway intentionally returns HTTP 503 for authorized delivery until a real Apple APNs provider credential is configured and both services are explicitly enabled for production. No raw Bark API is public. In production, preserve the data directory, no request-body logging, TLS, and the exact registered Apple topic. Verify on the installed TestFlight app.

Apple portal release gate: all four bundle IDs are registered, Push Notifications enabled on the main ID, App Groups capability enabled on the four IDs. A main distribution profile with production APNs was issued, but it does not yet contain `group.com.itorah.shortcuts.hub`. Register/associate that group with all targets and regenerate exact App Store profiles. Create the app record in App Store Connect and obtain an authorized APNs provider credential; the ASC upload key is not an APNs key.
