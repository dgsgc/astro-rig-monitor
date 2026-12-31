# Configuration

Everything lives in `config.toml`. The setup page (`http://localhost:8080/setup`, opened automatically the first time) or `python -m arm setup` writes one for you; [`config.example.toml`](../config.example.toml) shows every setting. After changing it, restart the program (or run the service installer again).

## Sections

| Section | Turns on | Notes |
|---|---|---|
| `[web]` | The web page | `port` (8080), `host` ("0.0.0.0" = whole home network, "127.0.0.1" = this computer only), `allow_origin` (off; `"*"` lets your own page elsewhere read the data, see [build-a-display.md](build-a-display.md#2-your-own-web-page)), `setup_from_lan` (false: the setup page at `/setup` only works on the monitor's own computer; true lets any computer on your network change the settings), `announce` (true: tells the home network where the web page is (Bonjour, `_arm._tcp`) so the iPhone app finds it; uses `dns-sd` on macOS (and Windows with Apple's Bonjour), `avahi-publish-service` on Linux, and otherwise its own built-in announcer (Windows needs nothing installed; in Docker only with host networking and `ARM_BONJOUR=1`); nothing is announced when `host` is `127.0.0.1`) |
| `[report]` | Night recording and the morning report | `at` ("08:00", local time), `keep_days` (30), `nights_dir`, `reports_dir`, `archive_dir` (off; see [Night reports](#night-reports)) |
| `[notify]` | Phone / chat alerts | See [Notifications](#notifications) |
| `[ios]` | iPhone Live Activity | See [iPhone Live Activity](#iphone-live-activity). Needs `[web]` |
| `[mqtt]` | Publishing to an MQTT broker | `host`, `port`, `username`, `password`, `tls`, `ca_file`, `prefix` ("arm": every topic starts with it). See [mqtt-spec.md](mqtt-spec.md) |
| `[defaults]` | Settings shared by every rig | Any rig setting below |
| `[rigs.<id>]` | One rig | `<id>`: lowercase letters, digits and `_` |

A section is on when it's present: delete or comment out its `[...]` line to turn it off. Top-level settings: `bridge_id` ("main"; only matters with MQTT) and `log_file`.

## Rig settings

| Setting | Default | Meaning |
|---|---|---|
| `name` | the id | Shown on the page and in alerts |
| `host`, `port` | –, 4400 | Where the ASIAIR or PHD2 is |
| `app_port` | none | ASIAIR only, optional: also listen to the ASIAIR app's own port (4700) for autofocus, filter changes and plan progress. See [The ASIAIR app port](#the-asiair-app-port-optional) |
| `share` | none | ASIAIR only, optional: the ASIAIR's network share ("EMMC Images"), for a picture of the last sub. See [The last sub's picture](#the-last-subs-picture-optional-share) |
| `share_fits` | true | With `share`: make the last sub's picture from the frame itself (one read of each new frame). `false` shows the ASIAIR's small thumbnail instead |
| `links` | 0 (auto) | Read-only connections held open at once: 0 picks 2 for an ASIAIR, 1 for PHD2 |
| `dialect` | "asiair" | "asiair", "phd2" (PHD2, including PHD2 run by NINA), or "tracker" (a tracker without guiding; see [Trackers without guiding](#trackers-without-guiding)) |
| `units` | "pixels" | What the rig reports guiding errors in: "arcsec" or "pixels" (see below) |
| `guide_scale` | 1.0 | Arcsec per guide-camera pixel, binning included. Only used with `units = "pixels"`. Or give `guide_pixel_um`, `guide_focal_mm` and `guide_binning` and it's worked out |
| `warn`, `alert` | 1.00, 1.50 | Total RMS (arcsec) above which the rig is in WARN / ALERT. Give only one and the other follows (ALERT is 1.5 × WARN). See [Suggested alert levels](#suggested-alert-levels) |
| `hysteresis` | 0.05 | How far below an edge the RMS must fall to leave a band, so it doesn't flicker |
| `persist_s` | 20 | How long a new RMS band must hold before it counts |
| `stopped_grace_s` | 20 | Guiding stopped or star lost longer than this → ALERT |
| `planned_stop_grace_s` | none | A clean stop by the plan or sequencer (slew, autofocus, flip) shows as "Paused by plan" and alerts only after this long. Suggested: 600 for ASIAIR, 300 for NINA |
| `offline_grace_s` | 30 | Rig unreachable longer than this while armed → ALERT |
| `frame_timeout_s` | 30 | Guiding but no guide frames for this long → ALERT. Use 60 for NINA |
| `task_limit_s` | 600 | A known task (calibration, or with `app_port` an autofocus or filter change) running longer than this → ALERT |
| `settle_fail_limit` | 3 | Dithers in a row whose settle failed → ALERT. NINA settles again after a timed-out settle; that retry counts as the same dither |
| `settle_clear_s` | 120 | Guiding within the levels this long after a failed settle clears that ALERT (otherwise it would last until the next dither settles) |
| `settle_max_s` | 180 | Stop treating frames as settling after this long |
| `lat`, `lon` | none | Site position, degrees (north and east positive). See [End of the night](#end-of-the-night) |
| `dawn_sun_alt` | -18 | Sun altitude that counts as dawn |
| `day_sleep` | on for ASIAIR rigs | With `lat` and `lon`: no connection to the rig while the Sun is up and it isn't armed. See [Daytime](#daytime) |
| `relay_port`, `relay_app_port` | none | ASIAIR rigs: ports on this computer that pass other tools' connections to the ASIAIR's port 4400 and 4700. See [Other tools through the monitor](#other-tools-through-the-monitor-optional-relay_port) |
| `filter_wheel` | none | For report labels: `true` if the plan changes filters, `false` for a one-shot colour camera |
| `sky_image_url` | none | An all-sky camera's latest image, shown in the rig's detail view. Needs Pillow (in requirements.txt). The setup page can check it. For Dropbox use a share link ending `raw=1` (the setup page changes `dl=0` for you) |
| `sky_every_s` | 120 | How often to fetch it (also fetched straight away on ALERT) |
| `sky_stretch` | true | Brighten a dark night image so cloud shows (at most 5×, colours kept) |
| `sky_name` | none | A name for the all-sky camera, such as "Garden". Rigs with the same `sky_image_url` share one sky picture at the top of the web page and the iPad app; this names it (set it on any one of them; otherwise it takes the rigs' names) |
| `dew_url` | none | A dew heater controller's status page (JSON), or a list of addresses tried in order, e.g. `["http://dew-rig.local/api/status", "http://192.168.1.50/api/status"]`. Not needed for an Automatic Dew Controller, which is found on the network. See [Dew heaters](#dew-heaters) |
| `dew_find` | true | Without `dew_url`: link an Automatic Dew Controller found on the network. `false` turns that off for the rig |
| `dew_poll_s` | 30 | How often it's read |
| `dew_spread_warn`, `dew_full_s` | 2.0, 600 | WARN when the air is within this many °C of its dew point, a strap has been at full power this long and the spread is still falling |
| `screen_method`, `screen_window`, `screen_dithers` | "stdev", 100, true | The figure shown. See below |
| `alert_method`, `alert_window`, `alert_min_frames` | "stdev", 30, 10 | The figure the alert levels use: dithers and settling are always left out |
| `enabled` | true | `false` keeps a rig in the file without watching it |

### ASIAIR

- **Units:** ASIAIRs report RA/Dec errors in arcsec, at the guide scale the ASIAIR worked out. Use `units = "arcsec"`; no guide scale is needed. `setup` checks this from live frames (the ratio between the RA/Dec error and the camera-pixel error is the guide scale).
- **Telling ASIAIRs apart:** every ASIAIR calls itself "ASI AIR guider", so each rig is known by its address. Give each one a DHCP reservation on your router.
- **Plans:** an ASIAIR plan stops guiding for each slew, autofocus and meridian flip, while the guide camera keeps looping. With `planned_stop_grace_s = 600` these show as "Paused by plan" and only alert if guiding isn't back within 10 minutes. With `lon` set, a meridian flip shows as "Meridian flip": one that doesn't get guiding back in time alerts as "Flip not finished", and a second flip attempt within 30 minutes alerts as "Flip retrying" (a failed flip that keeps trying all night).
- **End of a plan:** the plan stops the guide camera only when it has finished. The rig then disarms itself and shows "Plan finished".
- **Connections:** an ASIAIR drops each port 4400 connection about 16 s after it opens, and after an ASIAIR restart an old connection can go silently dead. The program reconnects at once and, by default, keeps two connections opened half a cycle apart, so one is always listening and no guide frames are missed (each line is used once). It also re-opens a link that has been silent for 90 s.

### The ASIAIR app port (optional)

Port 4400 tells the monitor how guiding is going, but not *why* a plan paused it. With
`app_port = 4700` it also listens to the port the ASIAIR app itself uses, which announces what
the plan is doing. Then:

- pauses get their real name: "AF: new filter", "AF: timer", "AF: temp", "Filter change", instead of "Paused by plan";
- an autofocus or filter change that hasn't finished after `task_limit_s` alerts as stuck;
- the web page shows the target, sub *n* of *N*, filter, exposure and the last autofocus result;
- the ASIAIR's own under-voltage, overheating or over-current warning shows as a WARN;
- the night report names each pause ("Filter change O→S and autofocus", "Autofocus (timer)"), gives the focus HFR, and counts the subs taken.

It stays read-only: the monitor never sends anything on this port either. The ASIAIR drops a
connection that sends nothing about every 16 s, so, as on port 4400, two staggered links are
kept open and nothing is missed.

> **Unofficial, so it could change.** Port 4700 is the ASIAIR app's private interface, not a
> published one. It was worked out from ASIAIR firmware 14.39 (November 2026). ZWO has kept it
> stable for years and a change seems unlikely, but a future firmware could rename events,
> change their fields or close the port. If that happens the monitor carries on as without
> `app_port`: guiding, levels and alerts all come from port 4400, odd lines on 4700 are
> counted and ignored, and pauses fall back to "Paused by plan". The firmware it saw is shown
> as `app.firmware` in the rig's state. Please open an issue if a firmware update breaks it.

### The last sub's picture (optional, `share`)

An ASIAIR saves each light frame on its network share as a `.fit` file with a small JPEG beside it (`..._thn.jpg`, in `Autorun/Light/<target>/` or `Plan/Light/<target>/`). Give the share's name and the monitor shows the last sub beside the guide graph on the web page and on the apps' rig screens:

```toml
[rigs.refractor]
host = "192.168.1.50"
app_port = 4700
share = "EMMC Images"     # Finder → Go → Connect to Server → smb://<address> shows it
```

It looks every `share_poll_s` (60 s) while the rig is on, as a guest, and only lists folders and reads files: nothing is mounted, written or deleted. With `app_port` it looks in the current target's folder first.

The ASIAIR's JPEG is only 200 × 200, so when a new frame appears the monitor reads that frame's `.fit` once (about 18 MB from an ASI533, 52 MB from an ASI2600) and makes a picture up to 1600 px from it: shrunk, colour from one-shot colour cameras, and stretched like the ASIAIR's preview. Until the frame is fully saved, or if it can't be read, the ASIAIR's JPEG is shown instead. If the ASIAIR's Wi-Fi is slow, `share_fits = false` keeps to the small JPEG. It needs the `smbprotocol` package (included in the Mac and Windows apps and the Docker image; `pip install smbprotocol` otherwise). A share that can't be read just means no picture. Frames saved to a USB drive in the ASIAIR are on its `UDISK` share instead.

### Other tools through the monitor (optional, `relay_port`)

An ASIAIR lets only two devices connect at once (see [Daytime](#daytime)). The ASIAIR app on your phone usually
holds one place and the monitor the other, so at night any other tool is turned away with “Exceed the maximum
number of connections”: a solar finder, a plan sender on another computer, a second phone.

The ASIAIR counts devices, not connections, so the monitor can pass other tools' connections through its own
place. Turn it on for a rig with **More → Let other tools reach this ASIAIR through this computer** on the setup
page, or by hand:

```toml
relay_port = 14400        # tools use <this computer>:14400 for the ASIAIR's port 4400
relay_app_port = 14700    # and <this computer>:14700 for its port 4700
```

Then point the tool at the monitor's computer and those ports instead of the ASIAIR. The rig's page shows the
ports under **Relay ports for tools**; the address is the one you open the monitor's page with. Each tool gets its own connection to the ASIAIR from this computer, and
everything is passed both ways unchanged.

- **The monitor itself still sends nothing to the rig.** The relay only carries what your own tools send, and
  nothing passing through is logged or recorded.
- **Home network only:** devices on your local network can use it. Tailscale and internet addresses are refused,
  because port 4400 takes mount commands without a password.
- It works day and night, also while the monitor's own connections sleep in the daytime.
- The ASIAIR app itself can't use it (it finds the ASIAIR by itself); it keeps its own place.
- **Docker:** publish the relay ports too (`-p 14400:14400 -p 14700:14700`).
- **For tool makers:** a tool can find the relay by itself. The monitor announces its web page over Bonjour /
  mDNS as `_arm._tcp` (with the TXT key `relay=1` when a relay is set), and `GET /api/relay` on the web page's
  port lists the ASIAIRs it relays, home network only:
  `[{"rig": "refractor", "asiair": "192.168.1.50", "4400": 14400, "4700": 14700}]` (each key is the ASIAIR's port,
  its value the relay port on the monitor's computer; `[]` when no relay is on). Match your ASIAIR's address, and
  fall back to the ASIAIR directly if there's no monitor or the relay doesn't answer. The announcement works on a
  Mac, on Windows (built in, no Bonjour install needed) and on a Raspberry Pi or Linux with Avahi. In Docker it
  needs host networking and `ARM_BONJOUR=1`; otherwise type the monitor's address into the tool.

### Trackers without guiding

A camera on a star tracker with no guiding, run by a small controller that takes the frames, dithers between them and measures each frame's stars, can be watched too (`dialect = "tracker"`). There's no guide graph or RMS: the page shows the frame count, the star size and how many stars were found, and the detail view graphs both across the run. The monitor reads the controller's status page every `poll_s` seconds (an HTTP GET; nothing is ever sent to the rig).

| Setting | Default | Meaning |
|---|---|---|
| `host` or `status_url` | – | The controller; the status page is `http://<host>/status` unless `status_url` says otherwise |
| `poll_s` | 10 | How often the status page is read |
| `cloud_drop` | 0.5 | Stars found below this fraction of the run's start → WARN "Cloud?" |
| `focus_warn_pct` | 30 | Stars this much larger (%) than at the run's start → WARN "Focus drifting" |
| `battery_warn`, `battery_alert` | 20, 10 | Camera battery (%) → WARN / ALERT |
| `persist_s`, `offline_grace_s`, `lat`, `lon`, `sky_image_url` | as above | Work the same as for guided rigs, except that during a run a controller may not answer while the camera exposes: then it counts as offline only after a frame's length plus 2 minutes (10 minutes until the first frame is timed) |

It alerts when the run stops with an error, when the controller can't be reached while a run is going, and on a low camera battery; it warns on cloud, focus drift, and a card with fewer shots left than frames left in the run. A run starting arms the rig; the run finishing (or being stopped) disarms it. The night report gives each tracker its own section: time imaging, frames taken, star size from the start to the end of each run, stars found, time lost to cloud, refocuses, and a chart of star size and stars found per frame.

The status page is JSON. The fields it uses are listed at the top of [`arm/tracker.py`](../arm/tracker.py): `state` (e.g. "Exposing", "Dithering", "Done", "Error"), `frame` and `total`, `remaining_s`, `camera` (`batterylevel`, `availableshots`), and `frame_focus` with each measured frame's star size (`history`) and star count (`counts`) and the run's starting `baseline` and `baseline_stars`. Any controller that serves these can be watched.

```toml
[rigs.tracker]
name = "Tracker"
dialect = "tracker"
host = "tracker.local"
```

### PHD2 and NINA

- **Units:** PHD2 reports pixels, so set `units = "pixels"` and the guide scale (PHD2: *Guiding Assistant* or the guide log; NINA: the *Guider* panel).
- **NINA** stops guiding cleanly for each autofocus, flip and target change, then restarts it about 2 minutes later. Use `planned_stop_grace_s = 300`: those show as "Paused by NINA". Star lost (cloud) still alerts after `stopped_grace_s`.
- **Image downloads:** PHD2 can pause 20–30 s while NINA downloads each image, so use `frame_timeout_s = 60`.
- **Dithers:** NINA dithers can be large (20 px or more). `screen_dithers = false` keeps them out of the figure shown.
- **Remote observatories:** reach the PC over Tailscale (or another VPN) and use its VPN address as `host`. PHD2 accepts connections from other computers on port 4400; Windows Firewall may need a rule for it, limited to the VPN's addresses.

#### What N.I.N.A. is imaging (optional, `nina_url`)

PHD2 only knows about guiding. To also see the target, filter, sub length and frames taken, install N.I.N.A.'s free **Advanced API** plugin (N.I.N.A. → Plugins → Available, "Advanced API"; turn it on in its settings) and point the monitor at it:

```toml
[rigs.observatory]
host = "100.64.0.12"
dialect = "phd2"
nina_url = "http://100.64.0.12:1888"   # the Advanced API's address and port (1888 unless you changed it)
```

The monitor reads it every 30 s (`nina_poll_s`), with GET requests only: the plugin's version, its image history, the newest frame's preview and the last autofocus. It never starts, stops or changes anything in N.I.N.A. It works with any sequence, Target Scheduler included, because it reads the frames N.I.N.A. has saved: the rig then shows the last frame's target and filter, the sub length, the frames of that target tonight (and in all), the last frame's HFR and stars, and the last autofocus. It also fetches a preview of each new light frame, stretched and shrunk by N.I.N.A. (1600 px, a few hundred KB, once per frame), shown beside the guide graph on the web page and on the iPhone app's rig screen. N.I.N.A. itself doesn't say how many frames a target is meant to get, so on its own the rig shows "23 tonight" rather than "23/60" as on an ASIAIR (but see Target Scheduler below). If the plugin can't be reached the rig just shows no plan; that's never a fault. On a remote PC, Windows Firewall may need port 1888 opened to the VPN's addresses, as for PHD2.

##### Closed for the weather (N.I.N.A.'s safety monitor)

If N.I.N.A. has a **safety monitor** connected (a roof, a cloud sensor, or an observatory's own "safe to observe" signal), the monitor reads it with the plan info, along with whether the mount is parked (both GET only). When it says unsafe, an armed rig turns red with **"Unsafe: parking"**, then **"Unsafe: parked"** once N.I.N.A. has parked the mount, and stays that way however long the roof is shut. You get one notification when it turns unsafe, without the reminders other ALERTs repeat (`repeat_min`). It alerts again, **"Unsafe, not parked"**, if the mount still isn't parked 5 minutes after it turned unsafe (`planned_stop_grace_s`). When it's safe again, the sequence gets the same 5 minutes to unpark and start guiding before a stop alerts. Without a safety monitor nothing changes.

##### No new pictures

With `nina_url` (or `app_port` on an ASIAIR), the rig goes to ALERT "No new pictures" when guiding goes on but the main camera saves nothing for two sub lengths plus 5 minutes, and never sooner than 25 minutes on a N.I.N.A. rig (45 minutes for the night's first picture). Autofocus, filter changes, flips and lost stars don't count towards it. To turn it off for a rig:

```toml
picture_alert = false
```

##### How far along each target is (optional, `ts_url`, Target Scheduler)

If the rig runs **Target Scheduler** (5.x), it knows how many frames each target wants. Turn on its read-only API (in Target Scheduler's preferences for your N.I.N.A. profile, at the bottom: **API Preferences** → Enable API; note the API port) and add it next to `nina_url`:

```toml
nina_url = "http://100.64.0.12:1888"
ts_url = "http://100.64.0.12:8188"     # Target Scheduler's API (the port set in its API Preferences)
```

The rig then shows a progress bar as on an ASIAIR, e.g. "109/240": the frames taken of the current target, each filter counted up to what it wants, against what all its filters want. Frames are matched to Target Scheduler's targets by name (N.I.N.A. saves each frame with the target's name). It counts frames taken, not graded and accepted, so the bar moves as frames are saved. The monitor reads the active profile's active projects when it meets a target it doesn't know (at most every 30 min), and the current target's project every 2 min, all with GET requests. If the API can't be reached, or the target isn't one of Target Scheduler's, the rig just shows "23 tonight".

### Dew heaters

Any rig (guided or tracker) can also read a dew heater controller on the rig, so you can see whether dew lined up with bad guiding (a fogged guide scope dims the guide star; dew on the main optics softens stars). Automatic Dew Controller boxes are found by themselves (below); for any other controller, set `dew_url` to its JSON status page. The monitor only reads it (GET), every `dew_poll_s`.

- **Shown:** spread (air temperature minus dew point) and the strap's power on the rig's row and in its detail view, on the web page and on the ESP32 display.
- **Recorded:** each reading goes into the rig's night recording as `{"t": ..., "dew": {...}}`, and `{"dew": null}` marks the start of a gap.
- **Warning:** WARN "Dew strap at max" when the spread is below `dew_spread_warn` (2 °C), a strap has been at its maximum power for `dew_full_s` (10 min), and the spread is still falling (at least 0.1 °C lower than 10 minutes before): the strap can't keep up. Straps at full power holding the spread steady are doing their job, so that alone doesn't warn. Once on, the warning stays until the straps ease off or the spread is back above 2 °C. It never raises an ALERT.
- **Offline:** a controller that can't be reached shows as "Dew offline" and is never a fault. It isn't needed for guiding, and small boards often have weak Wi-Fi. A short gap doesn't restart the 10-minute clock; after 3 minutes with no reading the warning is dropped until the controller is heard again.

**Finding the box by itself:** you don't need `dew_url` for an Automatic Dew Controller (firmware 2.12 and later). Boxes announce themselves on the network, and the monitor listens for them all the time, so a box you switch on shows up within seconds.

- **Named after a rig:** a box whose name is a rig's id or name, with or without `adc-` or `dew-` in front, is linked by itself (a box called `adc-rc8` for a rig named "RC8").
- **Any other name, or two that fit:** the web page asks which rig it's on. Pick one, or **Not on a rig**. The answer is remembered in `dew-boxes.json`, beside the settings file. Two boxes with the same name aren't linked until one is renamed.
- **To change or undo a link:** open the web page's **Settings → Dew boxes**.
- **`dew_url` always wins:** a rig with fixed addresses keeps them. Use it on networks that block Bonjour (guest Wi-Fi, Docker without host networking). `"auto"` first in a list means a box found on the network, then the fixed addresses.
- **To turn it off:** `dew_find = false` for a rig, or under `[defaults]` for all of them.

The monitor only reads a box's status page; nothing on the box changes. A box is remembered by the `id` in its status if it has one, otherwise by its name, so renaming a box without an `id` means picking its rig again. Finding needs the `zeroconf` package: it's in the Mac and Windows apps and the Docker image, but on a Raspberry Pi use `dew_url`, or install it with `pip install zeroconf`.

The status page's JSON (any field may be missing or `null`):

```json
{"state": "OK", "t": 3.4, "rh": 91.2, "dp": 2.1, "spread": 1.3, "rssi": -63,
 "ch": [{"name": "Secondary", "en": true, "duty": 100, "mode": "Auto", "max": 100},
        {"name": "Primary", "en": true, "duty": 40, "mode": "Auto", "max": 40}]}
```

`t` is the air temperature, `rh` the humidity (%), `dp` the dew point and `spread` is `t − dp` (all °C). Each channel (`ch`) is a strap: `duty` is its power (0–100 %), `max` its cap (100 if missing), and `en: false` leaves it out. A controller with another format needs a small adapter that serves this one.

## Suggested alert levels

Every rig starts at WARN 1.00″ and ALERT 1.50″. Once the monitor has recorded three good nights of a rig (at least an hour of guiding each), it suggests levels to match how that rig guides:

- **The sum:** WARN is 1.6 times the rig's usual total RMS, kept between 0.60″ and 1.50″, and ALERT is 1.5 times WARN. "Usual" is the typical minute of each of the last three good nights, and the middle one of those, so one cloudy night doesn't count for much. A rig that usually guides at 0.50″ gets 0.80 and 1.20.
- **Where it shows:** on the web page, in the morning report and under Settings → Alert levels, but only if WARN would change by 0.10″ or more. Press **Use these** or **Not now**. It never changes a level by itself. The iPhone app's own screens don't show the question.
- **Where it's kept:** in `levels.json`, beside the settings file. The settings file isn't changed. If you change `warn` or `alert` there later, the settings file wins. **Back to …** in Settings returns to the settings file's levels.
- **New camera, telescope or mount?** Press **I've changed equipment** in Settings → Alert levels, so earlier nights stop counting. Your levels and recordings stay as they are.
- **It needs `[report]`:** the nights are counted as each morning report is made, starting with the first one after you install this version. Trackers without guiding don't have levels.

## Matching the numbers you see

PHD2 and ASIAIR show RMS as the **standard deviation** about the average position, over the frames on the guide graph, dithers included. NINA's guider panel shows RMS **about zero**. The figure on the page is controlled by:

- `screen_method`: "stdev" (PHD2 / ASIAIR) or "rms" (NINA).
- `screen_window`: frames; set it to your guide graph's length (for example 50).
- `screen_dithers`: `true` includes dither and settle frames, as ASIAIR does.

The one thing that can't be matched: pressing *Clear* on the ASIAIR graph isn't broadcast, so the figure here keeps its history.

The alert levels always use a separate figure (`alert_method`, `alert_window` frames) with dithers and settling left out, so dithering never triggers an alert.

## End of the night

With `lat` and `lon` (town-level is plenty), a rig whose guiding has stopped (or that has gone offline) while the sun is rising past `dawn_sun_alt` disarms itself and shows "Finished at dawn", instead of alerting all morning. Still guiding at dawn means it keeps watching. Near midsummer at high latitudes the sun never gets to -18°, so on those nights dawn counts from 4° above the night's lowest sun.

Rigs re-arm themselves when guiding next starts.

## Daytime

An ASIAIR lets only two devices connect at once (tested on a 2600MC Air: the ASIAIR app and the monitor fill it), so a third, such as a solar finder or a second phone, can be turned away with “Exceed the maximum number of connections”. So with `lat` and `lon`, an ASIAIR rig that isn't armed gets no connection at all from the monitor while the Sun is above -6° (from civil dawn to civil dusk): ports 4400 and 4700 and the share are all closed, and the rig shows “Daytime: back at dusk”. At civil dusk the monitor connects again by itself, in time for the night.

An armed rig is never left: a rig still guiding after sunrise keeps being watched until it stops. To watch a rig during the day (solar or lunar guiding, a test), press **Arm** on its page, or set `day_sleep = false` for that rig. PHD2 rigs have no such limit, so `day_sleep` is off for them unless you turn it on. The monitor stays connected to them, but while the Sun is up at the rig's site (with `lat` and `lon`), it isn't armed and it isn't guiding, it's shown the same way: “Daytime: back at dusk”.

At night the monitor holds one of the two places. If the ASIAIR app on a second phone or tablet says “too many connections”, close the app on the other one.

## Notifications

```toml
[notify]
level = "alert"          # "alert", or "warn" to hear about WARN too
clear = true             # also say when a rig is back to normal, disarmed or finished
repeat_min = 0           # remind every N minutes while a rig stays in ALERT; 0 = never
ntfy_url = "https://ntfy.sh/arm-a-long-random-name"
# ntfy_token = "tk_..."  # for a protected topic or your own ntfy server
# discord_webhook = "https://discord.com/api/webhooks/..."
```

- **ntfy:** install the ntfy app (iOS, Android) and subscribe to the topic name, the last part of `ntfy_url`. Anyone who knows the name can read it, so make it long and random (`setup` does). You can also run your own ntfy server.
- **Discord:** in the channel, *Edit Channel → Integrations → Webhooks → New Webhook*, then *Copy Webhook URL*.
- **When it sends:** when a rig rises into the notify level, when an ALERT changes cause (say from RMS high to star lost), and with `clear`, when it's over. The 20 s persistence and grace periods have already filtered out single bad frames.
- **Test:** `python -m arm test-notify`.

## iPhone Live Activity

Every armed rig on the iPhone's Lock Screen and in the Dynamic Island, updated by the monitor through Apple's push service. The app is free on the [App Store](https://apps.apple.com/app/astro-rig-monitor/id6844165907) for iPhone, iPad and Apple TV (help: [App help](https://astroimagingtools.com/astro-rig-monitor/support/)). Tick **Use the Astro Rig Monitor iPhone app** on the setup page, or add an empty section:

```toml
[ios]
# rows = 4            # rigs shown (the Lock Screen fits about 4); with more armed, the worst win
# sound = "alert"     # "alert": a sound only on ALERT; "warn": on WARN as well
```

That's all: the pushes go through the project's push relay (below). Only if you build the app yourself (`ios/`, see [ios/README.md](../ios/README.md), which needs a paid Apple developer account) does the monitor need your own APNs key:

```toml
[ios]
key_file = "~/.arm-apns/AuthKey_ABC123DEFG.p8"   # your APNs key; never put it in a repository
key_id = "ABC123DEFG"
team_id = "ABCDE12345"
bundle_id = "com.yourname.rigmonitor"            # as you built the app
```

- **What it does:** when the first rig is armed, the monitor starts the Live Activity on every registered iPhone; when every rig is disarmed (plan finished, dawn) it shows that for 30 minutes and is then taken off. If a rig starts again before that, a fresh one takes its place, so short runs don't pile up on the Lock Screen. iOS limits an activity to 8 hours, so after 7.5 hours the monitor starts a fresh one. A rig rising to WARN or ALERT updates at once and lights the phone; other changes go quietly, at most every 2 minutes. It updates wherever the phone is: each Live Activity has its own channel at Apple, which the phone follows by itself, so it doesn't need to reach the monitor. If the monitor stops, the phone shows "No update since …" after 15 minutes instead of old figures.
- **Registering:** open the app on the same network as the monitor (or Tailscale): it finds the monitor by itself, or scan the QR code from **Open on Your Phone…** in the Mac or Windows menu, or type the web page's address. It hands over its tokens (`POST /api/ios/register`, refused from outside your network and Tailscale). That's needed once; after that, Live Activities and alerts work anywhere. (The figures inside the app still need your network or Tailscale.)
- **The push relay:** an App Store app can only be reached with its publisher's key, so with no `key_file` the monitor sends its pushes to the project's push relay instead (`relay/` in this repository, a Cloudflare Worker), which signs them and passes them to Apple. Then `[ios]` needs nothing else. The relay only passes on this monitor's own kinds of push, keeps nothing, and is rate-limited; `relay = "https://…"` points at another one. It only reaches the project's own build of the app, so an app you build yourself needs your own key as above.
- **With your own key, needs `curl` with HTTP/2 and `openssl`** on the monitor's computer (macOS has both). Also turn on **Broadcast Capability** for your app's identifier (Apple's developer site → Identifiers → your app → Push Notifications); without it, a Live Activity that starts while you're away can't be updated. The phones' tokens are kept in `ios-devices.json` next to the other data.
- **Lasting alerts (optional, in the app's Settings → Alerts):** a Live Activity alert only lights the screen for a moment. Turn on **Notify on ALERT** (and **Also on WARN** if you like) and the phone also gets an ordinary notification when a rig goes red, once each time: it stays in Notification Center until you clear it, and gets through Focus as Time Sensitive. Nothing to set in the monitor.
- ntfy stays the alert to rely on (it can also remind you, `repeat_min`): the Live Activity is for glancing.

## Web page

- **Open it** at `http://<computer>:8080` on the home network. From elsewhere, use a VPN such as Tailscale; don't forward a router port to it.
- **Arm and Disarm:** tap a rig, then **Disarm** or **Arm** to turn its alerts off or on (disarming asks first, so a stray tap can't silence a rig). Only the monitor's alerting changes; nothing is sent to the rig. It works from the LAN or Tailscale only.
- **It notices stale data itself:** if it loses the program, it shows a red banner, and rigs that were armed show as alerts.
- **Settings** (the sliders icon, top right) has the night reports and **Add rigs or change settings** (on the monitor's own computer, or from others with `setup_from_lan`), and two switches. **Night view** turns the page red on black, to keep your night vision. **Keep screen on** stops the screen of the phone, tablet or computer showing the page from going to sleep (in browsers that support it); it isn't shown on phones, where the iPhone app's Live Activity does that job. It has nothing to do with the computer running the monitor, which stays awake by itself. On iOS, *Share → Add to Home Screen* opens it full screen like an app.
- Up to 20 viewers at once, a few KB/s each.
- **Your own display:** the page's data is also at `/events` (live) and `/state.json` (a snapshot) for a page, desktop window or script of your own. See [Build your own display](build-a-display.md).

## Night reports

With `[report]`, every rig's guiding stream is recorded each night (`nights/<evening date>/<rig>.jsonl`, about 5 MB per rig per night), and after `at` the night is replayed through the same logic and written as a report page (`reports/guiding-night-<date>.html`), linked from the web page under *Night reports*. Both are deleted after `keep_days`. To keep the recordings for longer (to compare months of guiding, say), set `archive_dir` to a folder that's backed up: after each night ends (12:30 the next day) its recordings are copied there gzipped, about a tenth of the size, and never deleted. Unzip one with `gunzip` to replay it or build a report from it.

The report shows, per rig: headline figures, the night as a chart (RMS each minute against your levels, pauses, alerts, dithers, star-lost events and single-frame jumps), a list of what happened, and an hour-by-hour table.

For a N.I.N.A. rig with the Advanced API (`nina_url`), the safety monitor's readings and each picture's time are recorded too, as `{"t": ..., "nina": {...}}`. Time closed as unsafe with the mount parked is then shown as **Unsafe** and isn't counted as an ALERT. Nights recorded by 1.0.13 and earlier don't have this.

**Why the plan paused** is worked out from what port 4400 reports, since neither ASIAIR nor PHD2 broadcasts autofocus or filter changes there:

| Label | Worked out from |
|---|---|
| Meridian flip | A slew with the target within half an hour of the meridian (needs `lat`/`lon`) |
| New target | A slew of 1° or more |
| Centring | A smaller slew |
| Recalibration | Added when it calibrated |
| Cloud | Three or more star-lost frames with no slew |
| Autofocus | Anything else; "autofocus or filter change" with `filter_wheel = true` |
| Paused by NINA | PHD2 rigs: PHD2 doesn't report slews |

By hand, from any recording or logger file:

```bash
python tools/night_report.py --config config.toml --rig refractor=nights/2026-01-14/refractor.jsonl --out night.html
```
