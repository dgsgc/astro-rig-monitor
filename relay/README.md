# Push relay

A Cloudflare Worker that passes the monitor's iPhone pushes (Live Activity start / update / end, and the
lasting ALERT notification) to Apple, signed with the App Store app's APNs key. Monitors use it when `[ios]`
has no `key_file`; see [docs/configuration.md](../docs/configuration.md#iphone-live-activity).

- `POST /v1/push` with `{"token", "env", "priority", "push_type", "payload"}`; the answer is Apple's
  `{"status", "reason"}`, or `{"error"}` if the relay refuses the request.
- `GET /` answers `{"ok": true, ...}` (the monitor checks it at start-up).
- It only accepts the monitor's own payloads (checked field by field, `check()` in `worker.js`; the tests in
  `tests/test_relay.py` run every push `arm/live.py` makes through it), up to 4 KB, rate-limited per device
  token and per address. It keeps and logs nothing about rigs.

Deploy from this folder: `npx wrangler deploy`. The key is a Worker secret, never in the repository:
`npx wrangler secret put APNS_KEY < AuthKey_XXXXXXXXXX.p8`. `KEY_ID`, `TEAM_ID` and `BUNDLE_ID` are in
`wrangler.toml`.
