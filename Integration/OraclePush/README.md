# iTorah Shortcuts Hub — native Oracle push server

This integration replaces the Cloudflare Worker with the native Bark HTTP/APNs server. The branch does not by itself prove a production deployment or a TestFlight release.

## Reproducible build

Obtain a clean checkout of https://github.com/Finb/bark-server at commit `a365aa9ddc9362495efffb3db4358b7c12beb963`. From this integration repository, run `python3 Integration/OraclePush/apply_native_server.py /path/to/clean/bark-server`. The overlay rejects a different commit or dirty tree, removes the embedded upstream provider key, and configures iTorah's own provider settings. Format the modified Go source and build from the upstream checkout with `CGO_ENABLED=0 GOOS=linux GOARCH=arm64 go build -trimpath -o itorah-push-arm64 .`. Verify the checksum during transfer. Build on the development host rather than filling the nearly-full Oracle disk with a second toolchain or cache.

## Staging

Run under a dedicated authorized service account, with a private data directory, and bind only to loopback:

```sh
ITORAH_APNS_STAGING=1 ./itorah-push-arm64 --addr 127.0.0.1:38260 --data /path/to/private/data
```

Check `/ping` and `/healthz` before setting up a private HTTPS reverse proxy. In staging delivery deliberately returns an error rather than pretending to send APNs. Do not publish the server to the internet without an explicit access/authentication review. The intended app default is the dedicated Oracle tailnet HTTPS endpoint at port 9460; this is a deployment target, not proof of live connectivity.

## Production gates

- Register `com.itorah.shortcuts.hub`, its Widget, NotificationServiceExtension and NotificationContent identifiers, and associate `group.com.itorah.shortcuts.hub` with the applicable targets. Use the existing iTorah Apple Developer team and correct capabilities.
- Obtain an authorized APNs provider key for the app. Configure the server's `APNS_TOPIC`, `APNS_TEAM_ID`, `APNS_KEY_ID`, `APNS_PRIVATE_KEY_FILE` and `APNS_ENVIRONMENT=production` using protected server-side configuration. Never commit a .p8 key or provider credentials; never use upstream credentials. Remove staging mode only after the production configuration and authentication are validated.
- Arrange authorized service persistence, private TLS routing, backups and monitoring. Verify that iPhone/iPad can reach the endpoint. Do not overwrite an existing deployment or retire migrated source data until the destination is verified and in-use files are excluded.
- Sign all targets using the appropriate App Store distribution profiles and archive/validate before uploading to TestFlight. TestFlight upload/processing and on-device registration, actual push delivery, and Shortcuts execution must each be independently verified.
- Do not claim the complete MCP-to-device Shortcuts workflow is working until a separate permission-aware end-to-end test succeeds.
