# Push relay

A Cloudflare Worker that passes the monitor's iPhone pushes (Live Activity start / update / end, and the
lasting ALERT notification) to Apple, signed with the App Store app's APNs key. Monitors use it when `[ios]`
has no `key_file`; see [docs/configuration.md](../docs/configuration.md#iphone-live-activity).

- `POST /v1/push` with `{"token", "env", "priority", "push_type", "payload"}`; the answer is Apple's
  `{"status", "reason"}`, or `{"error"}` if the relay refuses the request.
  With `"channel"` instead of `"token"` the update or end goes to that channel.
- `POST /v1/channel` with `{"env"}` makes an Apple broadcast channel and answers `{"status", "reason",
  "channel"}`; with `{"env", "delete": "<channel>"}` it deletes one. The monitor makes one for each Live
  Activity and names it in the start push, so the phone gets the updates without having to reach the
  monitor. The app's identifier needs **Broadcast Capability** under Push Notifications in Apple's
  developer portal.
- The answer's `gap` (`ROUTINE_GAP_S` in `wrangler.toml`) is how many seconds monitors leave between
  routine updates.
- `GET /` answers `{"ok": true, ...}` (the monitor checks it at start-up).
- It only accepts the monitor's own payloads (checked field by field, `check()` in `worker.js`; the tests in
  `tests/test_relay.py` run every push `arm/live.py` makes through it), up to 4 KB, rate-limited per device
  token and per address. It keeps and logs nothing about rigs.

Deploy from this folder: `npx wrangler deploy`. The key is a Worker secret, never in the repository:
`npx wrangler secret put APNS_KEY < AuthKey_XXXXXXXXXX.p8`. `KEY_ID`, `TEAM_ID` and `BUNDLE_ID` are in
`wrangler.toml`.
