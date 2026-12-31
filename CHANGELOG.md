# Changes

## 1.0.14 (31 December 2026)

With Mac app `mac-v1.0.14` and Windows app `win-v1.0.14`.

**Fixed**
- **Finished Live Activities piling up on the Lock Screen:** each short run (flats, darks) left its own panel on the iPhone for 30 minutes. Now there's one: a finished panel stays for 30 minutes, or until a new run starts and takes its place. No app update needed.
- **Morning report on a night the observatory closed:** time closed as unsafe (N.I.N.A.'s safety monitor) was shown as an ALERT "guiding stopped". It's now shown as Unsafe and doesn't count as an ALERT. The safety monitor and picture times are now part of the night's recording, so this works for nights recorded from this version on.

## 1.0.13 (29 December 2026)

With Mac app `mac-v1.0.13` and Windows app `win-v1.0.13`.

**Added**
- **ALERT when no new pictures arrive:** if guiding goes on but the main camera saves nothing for two sub lengths plus 5 minutes, the rig goes to ALERT "No new pictures". A N.I.N.A. rig always gets at least 25 minutes, and 45 for the night's first picture. Autofocus, filter changes, flips and lost stars pause the clock, and a finished plan stops it. For ASIAIR rigs with the app port on and N.I.N.A. rigs with the Advanced API. `picture_alert = false` turns it off. Not tested yet on a live night: it's been run on recorded nights only.

**Changed**
- **Smaller pictures for the Home Screen widgets:** the iPhone and iPad app 1.0.5 asks for copies of the last sub and sky pictures at widget size, about a fifth of the data. The app itself still gets the full pictures.

## 1.0.12 (28 December 2026)

With Mac app `mac-v1.0.12` and Windows app `win-v1.0.12`. The iPhone and iPad app 1.0.4 goes with it.

**Changed**
- **iPhone and iPad app, in step with the other tools:** the first screen looks for your monitor by itself and opens it. Settings is a short list, with a page each for the monitor, alerts and Live Activity. The demo has a bar across the top with **Leave demo**, and the main buttons are full width.
- **Night view:** the new name for Night mode, in the app and on the web page.
- **App icon:** the same dark background everywhere. It was a little lighter on the Mac.

## 1.0.11 (27 December 2026)

With Mac app `mac-v1.0.11` and Windows app `win-v1.0.11`.

**Added**
- **Works with Astro Session Downloader:** if it runs on the same computer, the setup page offers its ASIAIRs with an Add button. One line at the bottom opens it, or says what it does if you don't have it (**Not now** hides that). Nothing is added by itself, and neither app changes the other.

**Fixed**
- **Web page on a tablet with five or more rigs:** on a 1024 x 768 screen the graph ran over the target name and the last figure was cut off. Short cards now put the plan on one line and the figures on another, and the page scrolls when the rigs don't all fit. On a rig's own page the star mass no longer runs into the next figure.
- **Night report, trackers:** a run that was stopped early showed the wrong number of planned frames. The change in star size is now worked out within each run: comparing the night's first run with its last mistook a different filter, target or exposure for focus drift.

## 1.0.10 (26 December 2026)

With Mac app `mac-v1.0.10` and Windows app `win-v1.0.10`.

**Fixed**
- **iPhone Live Activity away from home:** a Live Activity that started while the phone was away from your network (and not on Tailscale) stayed on its first figures and then said "No update since…". It now updates wherever the phone is, with nothing to set up and no app update.

**Changed**
- **Routine Live Activity updates go every 2 minutes instead of every minute.** WARN and ALERT still go straight away. If the push service is busy, the monitor spaces its tries out instead of repeating every 15 seconds.

## 1.0.9 (26 December 2026)

With Mac app `mac-v1.0.9` and Windows app `win-v1.0.9`.

**Added**
- **Dew boxes link by themselves:** switch on an Automatic Dew Controller (firmware 2.12 and later) and it appears in the monitor within seconds, with nothing to edit. A box named after a rig is linked to it; for any other, the web page asks which rig it's on and remembers the answer. Change or undo it under Settings → Dew boxes. The monitor only reads the box's status page. `dew_url` still works and always wins, and `dew_find = false` turns finding off for a rig.
- **Suggested alert levels:** after three good nights the monitor suggests WARN and ALERT levels to match how each rig really guides. Accept them on the web page with **Use these**, or under Settings → Alert levels. Nothing changes by itself, and the settings file isn't touched. Press **I've changed equipment** after swapping a camera, telescope or mount.

**Changed**
- **Levels start at WARN 1.00 and ALERT 1.50 everywhere.** The setup page already did this. A settings file with no `warn` or `alert` used to get 0.80 and 1.00. If it gives only one, the other now follows from it (ALERT is 1.5 × WARN).

**Fixed**
- **iPhone, one panel per phone:** after changing between the TestFlight and App Store apps, the monitor could count one iPhone as two. It then put a new panel on the Lock Screen every 15 minutes, stopped updating the one before ("No update since…") and sent each alert twice. Two entries for the same app on the same phone are now joined, an older panel is closed when a newer one takes over, and a panel the phone never confirms is tried twice, not all night.
- **Setup page, Listen:** on an ASIAIR where arcsec and pixels look the same, it said there were no guiding frames even when it had received plenty. It now says why it can't tell, and what to do if the RMS doesn't match the ASIAIR app.
- **Setup page, Saved:** a long settings folder path, as in the Microsoft Store version, no longer runs out of its box.

## 1.0.8 (23 December 2026)

With Mac app `mac-v1.0.8` and Windows app `win-v1.0.8`.

**Added**
- **Find my rigs on the setup page:** one button looks for ASIAIRs and PHD2 (on its own or with N.I.N.A.) on your home network in a few seconds, including PHD2 on the monitor's own computer. Add the ones you want: each fills in a rig and runs Listen to detect its settings. ASIAIRs are found from their own network announcements where possible, so the monitor doesn't connect to them; other addresses are tried on the guiding port for a moment, and nothing is ever sent. Rigs already in your settings are left alone. An ASIAIR whose outside place is taken shows as busy. Not in Docker, which can't see the home network.
- **Meridian flip watchdog (ASIAIR, with the rig's location):** a flip now shows as "Meridian flip". If guiding isn't back in time it alerts "Flip not finished" (it used to say "Guiding stopped"), and a second flip attempt within 30 minutes alerts "Flip retrying", so a flip that fails and keeps trying can't go unnoticed all night. Checked against every recorded night: no new alerts, and three slow flips are now named.

**Changed**
- **Web page in step with the other tools:** the layout is the same, with shared parts. One **Settings** button (top right) holds Night mode, Keep screen on, the night reports and Add rigs or change settings, so phones show the rigs higher up. Night mode is now red on black throughout, graphs and pictures included, with ALERT the brightest. A rig's page opens with its status in words, and Arm / Disarm is a full-size button. Small text is a little larger.
- **Night recordings keep each ASIAIR sub's start, end and file name** (port 4700 `Exposure` and `SaveImage`, when the app port is on), a few hundred lines a night.

**Fixed**
- **Mac download:** the app now comes as a `.dmg` (open it and drag the app onto Applications); the `.zip` is still there. The `.zip` no longer carries hidden "._" files, which any unzip tool other than Finder's left inside the app, so macOS called it damaged. (On 18 Dec 2026 the 1.0.7 zips were replaced with fixed copies and 1.0.7 .dmg files were added.)
- **A rig's pictures on a computer:** the last sub and all-sky picture stay 3:2 on a wide screen instead of being cropped into a strip, and the guide graph takes the rest of the width.

## 1.0.7 (13 December 2026)

With Mac app `mac-v1.0.7` and Windows app `win-v1.0.7`.

**Fixed**
- **All-sky boxes on large screens:** the camera's name and "Sky, … old" or "Camera not answering" stay inside their box at the top of the web page, instead of running out of it on big monitors.
- **Five or more rigs on a computer:** each card shows the last 10 minutes beside the last sub, instead of leaving half the card empty.

## 1.0.6 (12 December 2026): stable release

With Mac app `mac-v1.0.6`, Windows app `win-v1.0.6` and iPhone, iPad and Apple TV app 1.0.1.

This is the stable release of Astro Rig Monitor. It does everything planned for it, so no new features are planned. Fixes will still come if something breaks: report problems on GitHub.

**Changed**
- **Sky and last-sub pictures in a tidy box:** on the web page they sit in a fixed shape with a height limit, cropped to fill, so a tall frame or a round all-sky picture no longer pushes everything else down. Desktop cards show each last sub at the same size. Tap or click a picture to see it whole.

## 1.0.5 (12 December 2026)

With Mac app `mac-v1.0.5` and Windows app `win-v1.0.5`.

**Changed**
- **Dew warning only while the spread is still falling:** "Dew strap at max" now also needs the spread to be at least 0.1 °C lower than 10 minutes before. Straps at full power holding the spread steady are doing their job. Once on, the warning stays until the straps ease off or the spread recovers.

**Added**
- `dew_url = "auto"` finds an Automatic Dew Controller (firmware 2.12 and later) on the network by itself, matched to the rig by name.

## 1.0.4 (12 December 2026)

With Mac app `mac-v1.0.4` and Windows app `win-v1.0.4`.

**Changed**
- **N.I.N.A. and PHD2 rigs in the daytime** show “Daytime: back at dusk” like ASIAIR rigs, instead of PHD2's “Stopped”, while the Sun is up at the rig's site (with `lat` and `lon`) and it isn't armed or guiding. The monitor still stays connected to them all day.
- The startup log says the last sub is read from an ASIAIR's share, not its thumbnail.

## 1.0.3 (12 December 2026)

With Mac app `mac-v1.0.3` and Windows app `win-v1.0.3`.

**Changed**
- **A sharp last sub on ASIAIR rigs:** the monitor now makes the picture from the frame itself (up to 1600 px, colour from one-shot colour cameras, stretched), instead of the ASIAIR's 200 × 200 thumbnail. That's one read of each new frame from the ASIAIR's share. `share_fits = false` keeps the thumbnail.

**Fixed**
- **No false "Rig offline" from a tracker mid-run:** a Star Tracker Controller with a DSLR on bulb can stop answering for a whole exposure, which raised an ALERT every frame (42 in one night). While a run is going, a tracker now counts as offline only after a frame's length plus 2 minutes with no answer (10 minutes before the first frame is timed).
- A plan started after the monitor was already watching an ASIAIR showed no last sub until the monitor restarted (its `Plan/Light` folder wasn't looked for again). The monitor now looks for new folders every 10 minutes.
- A share that can't be opened (such as a wrong share name) now says why in the log, instead of "no Light folder yet". ASIAIR Minis' share is "EMMC Images" too: the docs said "EMMC".
- The monitor's log no longer fills with the SMB library's messages while it reads ASIAIR last-sub pictures (thousands of lines a night, which pushed real messages out of the log). Its warnings still show; `--verbose` shows everything.

## 1.0.2 (10 December 2026)

With Mac app `mac-v1.0.2`, Windows app `win-v1.0.2` and iPhone and iPad app 1.0.

**Changed**
- **The web page on a computer** lays out its cards by how many rigs there are: one rig gets a big card with the last sub beside its details and the last 10 minutes; two or three get tall cards side by side; four a 2 × 2 grid; five or more compact cards, three or four across. Text and figures grow with the window.
- **Each all-sky camera once:** on tablets, computers and the iPad app, the sky pictures sit at the top of the page (in the sidebar on a tablet on its side), one per camera, with its name and age. Tap one for it full screen. Rigs that share a camera share one picture, and each card shows the rig's last sub instead. Phones are unchanged, and a rig's own page still shows its sky.
- A tracker's frame count (such as 12/40) is smaller than a guiding figure on tablet and computer cards.
- iPad on its side: each card shows the last sub beside the last 10 minutes.

**Added**
- `sky_name` per rig names its all-sky camera, such as "Garden" (set it on any one of the rigs that share it). Without it, the picture is labelled with the rigs' names.

## 1.0.1 (10 December 2026)

With Mac app `mac-v1.0.1`, Windows app `win-v1.0.1` and iPhone and iPad app 1.0.

**Changed**
- **The web page on tablets** looks like the iPad app: four rigs as a 2 × 2 dashboard that fills the screen, each card with its figure, all-sky picture, last 10 minutes, plan and a line of figures. On its side a sidebar lists the rigs with their level and figure, and each card shows the last sub beside the whole all-sky picture. A rig's page puts the pictures under the graph (beside it on its side) and the last 10 minutes beside the figures. Add `?layout=tablet` or `?layout=desktop` to the address to pick one.
- **The web page on phones on their side** shows two rigs across, and a rig's page puts the graph beside the pictures.
- Pictures on phones and tablets are shown whole, never cropped.

**iPhone and iPad app 1.0**
- **iPad:** a sidebar of rigs, a 2 × 2 dashboard with the last sub and the whole all-sky picture on each card, keyboard shortcuts (⌘R refresh, ⌘0–4 rigs, ⌘, settings), hover, pull to refresh and Split View.
- Touch and hold a rig for Open, Last Sub, All-Sky Picture and Arm/Disarm Alerts.
- iPhone on its side: two rigs across, and a rig's page puts the graph beside the pictures. Pictures show whole.
- Demo mode shows real sample pictures.

## 1.0.0 (10 December 2026)

With Mac app `mac-v1.0.0`, Windows app `win-v1.0.0` and iPhone app 1.0.

The first full release. Everything from the 0.3 series is in it: ASIAIR and PHD2 / N.I.N.A. rigs, the web page,
phone alerts, the morning report, the Mac, Windows, Raspberry Pi and Docker installs, the ASIAIR relay for other
tools, the iPhone app with its Live Activity and the ESP32 desk display (firmware 0.3.5). Settings from any 0.3
version carry over as they are.

**Changed**
- The Mac app and the web page (browser tab and Home Screen) use the monitor's green crosshair icon, like the iPhone and Windows apps. Adding the web page to an iPhone's Home Screen now shows that icon rather than a picture of the page.

**Added**
- **Show in Target Planner** brings your rigs too: the Astro Target Planner offers to add each rig it doesn't have yet, filled in with its controller, address, site and (for an ASIAIR) the last plate-solve angle. The link now shows whenever there are rigs, even before the first night is recorded.

**Fixed**
- A Windows monitor that's uninstalled or stops unexpectedly drops out of phones' and tools' lists within 2 minutes (it could stay listed for 75).

**iPhone app 1.0**
- Menu paths use “→” (Settings → Alerts), and “All-sky camera not answering” when a rig's all-sky camera can't be reached.
- An ASIAIR rig resting for the day shows “Daytime: back at dusk”.

## 0.3.25 (9 December 2026)

With Mac app `mac-v0.1.25` and Windows app `win-v0.1.21`.

**Added**
- **ASIAIR relay for other tools.** An ASIAIR lets in only two devices, usually the ASIAIR app and the monitor, so at night any other tool (a solar finder, a plan sender on another computer, a second phone) was refused. The ASIAIR counts devices, not connections, so the monitor can now pass other tools' connections through its own place: with `relay_port` / `relay_app_port` set (or **More → Let other tools reach this ASIAIR through this computer** on the setup page, which picks 14400/14700, then 14401/14701…), tools connect to the monitor's computer on those ports instead of the ASIAIR. Bytes pass both ways unchanged, nothing is logged, home network only (Tailscale and internet addresses are refused). The monitor itself still sends nothing to a rig. The rig's page shows the ports. Tools can find the relay by themselves: the Bonjour announcement (`_arm._tcp`) carries `relay=1`, and `GET /api/relay` lists each relayed ASIAIR's address and ports. Tested on a 2600MC Air: refused directly, connected through the relay, with the ASIAIR app and the monitor both connected.
- **Found on the network from Windows too.** The monitor announces its web page (Bonjour, `_arm._tcp`) so the iPhone app and other tools find it without an address. That needed Apple's Bonjour on Windows; now the monitor announces by itself with the `zeroconf` package (LGPL-2.1-or-later, shipped unchanged) wherever the computer has no Bonjour tool of its own. In Docker it announces only with host networking and `ARM_BONJOUR=1`. The Mac keeps using its own Bonjour, and a Raspberry Pi its Avahi.
- **THIRD-PARTY-NOTICES.md** lists the open-source software the apps, the Docker image and the Pi install include, with their licences; it's in each of them.

**Changed**
- The Windows app and tray icon is the monitor's green crosshair, as on the iPhone app and the project page.

## 0.3.24 (9 December 2026)

With Mac app `mac-v0.1.24` and Windows app `win-v0.1.20`.

**Added**
- **Daytime sleep for ASIAIR rigs.** An ASIAIR lets only a couple of devices connect at once, so with the monitor and the ASIAIR app both connected a third (a solar finder, a second phone) was turned away with “Exceed the maximum number of connections”. Now, for a rig with `lat` and `lon` that isn't armed, the monitor closes all its connections to the ASIAIR (ports 4400 and 4700 and the share) from civil dawn to civil dusk and connects again by itself at dusk. The rig shows “Daytime: back at dusk”. An armed rig is never left, and **Arm** wakes a rig for daytime use. `day_sleep = false` turns it off for a rig; PHD2 rigs don't sleep unless asked (`day_sleep = true`). See docs/configuration.md, “Daytime”.
- **ESP32 display firmware 0.3.5:** the rig screen's header shows the target being imaged, its filter and progress ("M 42  Ha 23/60") beside the guiding time, for ASIAIR plans and N.I.N.A. rigs. It reads the `app` details the monitor already sends, so no monitor update is needed. (0.3.4 also put them on the overview rows, but the rows had no room, so 0.3.5 leaves the rows as they were.)

**Changed**
- Menu paths in the iPhone app and the guides use “→” (Settings → Alerts). Needs the next iPhone build.
- “All-sky camera not answering” in place of “Sky camera not answering” (web page; iPhone with its next build).

**Fixed**
- The README's Mac and Windows download links pointed at old versions.

## 0.3.23 (9 December 2026)

With Mac app `mac-v0.1.23` and Windows app `win-v0.1.19`.

**Added**
- Camera angles for the Astro Target Planner. Each ASIAIR rig's finished plate solves are recorded, and the web page's Show in Target Planner link now carries each rig's latest one (camera angle and field of view). The planner offers to set a rig of the same name to that angle, and its rig settings show the last solve with a Use it button. Solves are only recorded from this version on.

**Fixed**
- A rig with no data yet shows an empty graph, not two lone dashed limit lines.
- Web page on phones and tablets: an offline Star Adventurer tracker no longer shows a row of "Stars – Size –".

## 0.3.22 (9 December 2026)

With Mac app `mac-v0.1.22` and Windows app `win-v0.1.18`.

**Added**
- N.I.N.A.'s safety monitor. When it says unsafe (roof closed for the weather), an armed rig shows red with "Unsafe: parking", then "Unsafe: parked" once the mount is parked. That sends one notification, without reminders. It alerts "Unsafe, not parked" if the mount isn't parked within 5 minutes. When it's safe again, the sequence gets 5 minutes to restart before a stop alerts.

**Changed**
- iPhone Live Activity: a rig that isn't guiding normally (paused, star lost, stopped, closed for the weather) shows what's going on in place of its guiding figure. The figure and small graph come back when it's guiding again. Needs the next iPhone app build; until then those rigs show no figure.

**Fixed**
- The push relay accepts the Live Activity graph added in 0.3.14. It had refused those updates, so Live Activities stopped updating (relay redeployed; no monitor change needed).

## 0.3.21 (9 December 2026)

With Mac app `mac-v0.1.21` and Windows app `win-v0.1.17`.

**Changed**
- Web page on small phones (under 360 px wide): RA sits over Dec so the target's progress bar fits, and long rig names end in "…" instead of wrapping.
- No Keep screen on button for phones held sideways either.
- The sky picture's caption reads "Sky, 2 m old", as in the iPhone app.
- A rig with no figure shows a grey "--" at every screen size.

## 0.3.20 (9 December 2026)

With Mac app `mac-v0.1.20` and Windows app `win-v0.1.16`.

**Fixed**
- A restart of the monitor during a planned pause (an autofocus, filter change or flip in a N.I.N.A. or ASIAIR plan) no longer alerts "Guiding stopped" after 20 seconds. The pause keeps its longer grace, counted from when it began. Seen on a real rig: a restart during a filter change sent a false ALERT.

## 0.3.19 (9 December 2026)

With Mac app `mac-v0.1.19` and Windows app `win-v0.1.15`.

**Fixed**
- After a quick restart of the monitor, a rig that's still guiding keeps its "Guiding · 3 h" time and its trend line, as it already kept being armed.
- Tablets: the last sub and sky pictures on a rig's page are no taller than 220 px.
- Desktop: the Armed / Disarmed button is the size of the level badge beside it.
- The web page and iPhone app now give the same footer: "Nothing here changes a rig. Arm and Disarm only switch alerts."

## 0.3.18 (9 December 2026)

With Mac app `mac-v0.1.18` and Windows app `win-v0.1.14`.

**Changed**
- On phones and tablets the web page's rig rows are laid out like the iPhone app: target and progress bar at the bottom left (with an aperture sign before the filter), the figure with its trend top right, and RA / Dec bottom right in line with the bar. SNR and the last-frame age are on the rig's own page. Offline rigs show a grey "--", trackers show Stars and Size, and Keep screen on is left off phones.

## 0.3.17 (9 December 2026)

With Mac app `mac-v0.1.17` and Windows app `win-v0.1.13`.

**New**
- Arm and Disarm from the web page and the iPhone app: tap the rig's Armed / Disarmed badge on its page. Disarming asks first. Only the monitor's alerting changes; nothing is sent to the rig. It works from the LAN or Tailscale only (`POST /api/rig/<rig>/arm` or `/disarm`, JSON only).
- On phones, a rig's page shows the last sub and the sky picture side by side, above the figures.

## 0.3.16 (8 December 2026)

With Mac app `mac-v0.1.16` and Windows app `win-v0.1.12`.

**Fixed**
- A rig that was armed stays armed when the monitor restarts (an update, a settings change), as long as it was back within 15 minutes. Before, a rig already guiding stayed disarmed, and silent, until its next guiding start. The armed rigs are kept in `armed.json` beside the settings file. A rig disarmed by hand, at dawn or at the end of its plan stays disarmed.

## 0.3.15 (8 December 2026)

With Mac app `mac-v0.1.15` and Windows app `win-v0.1.11`.

**Added**
- Web page on phones and tablets: each rig's row shows the target, then the filter and a progress bar with the count inside (ASIAIR plans and N.I.N.A. with Target Scheduler), or "n tonight" without a planned total.

## 0.3.14 (8 December 2026)

With Mac app `mac-v0.1.14` and Windows app `win-v0.1.10`.

**Added**
- N.I.N.A. rigs can show what they're imaging: install N.I.N.A.'s free Advanced API plugin and set `nina_url` on the rig. The monitor reads it with GET requests only and shows the target, filter, sub length, frames tonight, the last frame's HFR and stars, the last autofocus and a preview picture of the last sub, on the web page and in the iPhone app (docs/configuration.md, "What N.I.N.A. is imaging").
- N.I.N.A. rigs run by Target Scheduler get a progress bar as on an ASIAIR (frames taken of the current target against what it wants): turn on Target Scheduler's read-only API and set `ts_url` next to `nina_url` (docs/configuration.md, "How far along each target is").
- ASIAIR rigs can show the last sub's picture too: set `share` to the ASIAIR's network share and the monitor reads the small JPEG the ASIAIR saves beside each frame (read-only, as a guest; docs/configuration.md, "The last sub's picture"). Adds the `smbprotocol` package.
- iPhone Live Activity: a small 10-minute graph per guiding rig, one line per rig in fixed columns (dot, name, graph, figure).
- iPhone app: on the main screen RA and Dec sit under the 10-minute graph, making room for the target and its progress (ASIAIR and N.I.N.A. rigs); the last sub's picture is on the rig screen, which now fits on one screen, with Armed next to the level.

## 0.3.13 (8 December 2026)

With Mac app `mac-v0.1.13` and Windows app `win-v0.1.9` (which also bring 0.3.12's changes to the apps).

**Fixed**
- iPhone Live Activity: a rig rising to WARN no longer shows a banner on the Lock Screen and Watch. The activity still updates straight away; the banner comes on ALERT, and on WARN only when the app's Alerts setting (or `[ios] sound`) asks for WARN.

## 0.3.12 (7 December 2026)

Monitor and Docker image only: nothing changes in the Mac and Windows apps, which stay at `mac-v0.1.12` and `win-v0.1.8` (monitor 0.3.11).

**Added**
- **Docker image, for a NAS** (Synology, QNAP, Unraid, TrueNAS SCALE) or any always-on Linux box with Docker: `Dockerfile`, `docker/compose.yaml` (with an optional MQTT broker for the ESP32 display) and the [NAS guide](docs/docker.md). Built for Intel/AMD and 64-bit ARM, and published to `ghcr.io/dgsgc/astro-rig-monitor` with each release (`latest` and the version, e.g. `0.3.12`). In a container the setup page keeps the port the monitor listens on (the port people use is set in `compose.yaml`) and says the iPhone app needs the address typed in.
- `ARM_CONSOLE_LOG=1` keeps the full log on the console even with a `log_file` (set in the image, so the NAS's Docker app shows it).
- `tools/fake_rig.py --host 0.0.0.0` serves the fake rig to other machines or containers.

## 0.3.11 (7 December 2026)

With Mac app `mac-v0.1.12` and Windows app `win-v0.1.8`.

**Fixed**
- **A star found now and then no longer hides a lost star.** Under cloud, or with the roof closed and the mount parked while PHD2 keeps guiding on noise, the star is lost for a few frames, then one far-off frame is "found", over and over. Each find reset the star-lost timer and the RMS wait, so the rig stayed OK. Now the rig goes to ALERT **Star lost** when at least half the frames of the last minute were lost, and a lost star no longer restarts the wait before a high RMS counts. Checked against the last 12 recorded nights: no other night alerts differently.

**Added**
- **ALERT Mount not moving** (`mount_failed`): PHD2 reports that its guide pulses failed 5 times within a minute while guiding (mount parked, disconnected or stopped by the plan).

## 0.3.10 (7 December 2026)

With Mac app `mac-v0.1.11` and Windows app `win-v0.1.7`.

**Added**
- **Setup page: Use the Astro Rig Monitor iPhone app.** One tick turns on the iPhone Live Activity (`[ios] enabled = true`), with pushes through the project's push relay: no Apple developer key needed. The iPhone app is in testing (TestFlight) for now.
- **Finding the monitor.** The monitor announces its web page on the home network (Bonjour, `_arm._tcp`; `[web] announce`, on by default), and the iPhone app lists the monitors it finds under Settings › Find your monitor. Or scan the QR code from the Mac menu's Open on Phone.
- **iPhone app: native screens.** The main screen is now the app's own: a card per rig (level, state, total RMS, RA/Dec, SNR, sparkline) and a detail screen with the guide graph, figures, plan progress, dew and the sky picture, fed live by the monitor's `/events`. Keep screen on and Night mode in the menu; the web page is one tap away. **Demo mode** (Settings) shows made-up rigs and a sample Live Activity without a monitor.
- **Push relay** (`relay/`, a Cloudflare Worker) for the coming App Store version of the iPhone app. With no `key_file` in `[ios]`, the monitor sends its pushes there and the relay signs them with the app's key. The own-key set-up is unchanged.
- **iPhone app: Apple Watch layout.** The Live Activity has its own compact layout in the Watch's Smart Stack (the app's badge, then a row per rig: dot, name, total RMS). The app now needs iOS 18.

**Changed**
- If the push relay can't be reached when the monitor starts (no internet yet after a boot), the Live Activity stays on and tries again with each push, instead of staying off until a restart.

## 0.3.9 (7 December 2026)

With Mac app `mac-v0.1.10`. The Windows app stays at `win-v0.1.6`.

**Added**
- **iPhone app: lasting alerts.** Settings › Alerts › **Notify on ALERT** (and **Also on WARN**): when a rig goes red the phone also gets an ordinary notification, once each time, that stays in Notification Center and gets through Focus as Time Sensitive. A Live Activity alert on its own only lights the screen for a moment. Rebuild the app from `ios/` to get the switch.

**Fixed**
- When the iPhone app is reinstalled, its Live Activity ends without telling the monitor; the app now reports which activities exist each time it opens, so the monitor starts a fresh one instead of updating one that's gone.

## 0.3.8 (7 December 2026)

With Mac app `mac-v0.1.9`. The Windows app stays at `win-v0.1.6` (monitor 0.3.7): nothing in this release changes it.

**Added**
- **iPhone Live Activity** (`[ios]`, new `ios/` app you build yourself): every armed rig on the Lock Screen and in the Dynamic Island, a dot per rig, pushed straight from the monitor through Apple's push service with your own key. Starts when the first rig is armed, ends when all are finished, lights the phone on WARN or ALERT. See docs/configuration.md.

**Changed**
- **Mac menu bar shows each rig's total RMS by default**, in its level colour. Untick **Show Guiding Figures in the Menu Bar** for dots only. Anyone who already changed the setting keeps their choice.

## 0.3.7 (7 December 2026)

With Mac app `mac-v0.1.8` and Windows app `win-v0.1.6`.

**Added**
- **Rig status in the menu bar (Mac):** a coloured dot for each rig after the crosshair icon: green OK, amber WARN, red flashing ALERT, a red ring when an armed rig can't be seen, grey when idle. **Show Guiding Figures in the Menu Bar** shows each rig's total RMS in its colour instead.
- **Rig status in the tray (Windows):** a dot on the tray icon for the worst rig, and every rig in the icon's hover text.
- **A line per rig at the top of the Mac menu and the Windows tray menu**, with what it's doing and its total RMS; click one to open that rig's page.
- **Desktop web page:** on wide screens each rig's card also shows its all-sky picture and one more line: target and sub count, filter and exposure, last autofocus HFR, peak and dithers. Phones and tablets are unchanged, and don't download the pictures.

## Mac app 0.1.7 (7 December 2026)

Mac app `mac-v0.1.7`, still with monitor 0.3.6 (nothing else changed).

**Changed**
- **Signed with a Developer ID and notarised by Apple.** The first time, macOS only asks whether to open an app downloaded from the internet: press **Open**. No more Open Anyway in System Settings.
- Because the signature is new, macOS treats this version as a new app once: when updating from 0.1.6 or earlier, it may ask again to allow the background item and local network access. Later updates keep them.

## 0.3.6 (3 December 2026)

With Mac app `mac-v0.1.6` and Windows app `win-v0.1.5`.

**Added**
- **Dew heaters:** a rig can also read its dew heater controller's JSON status page (`dew_url`, read-only). Spread to the dew point and strap power show on the rig's row and detail view, every reading goes into the night recording, and a WARN "Dew strap at max" comes up when a strap has been at full power for 10 minutes with the air within 2 °C of its dew point. A controller that can't be reached shows as offline and is never a fault. See [Dew heaters](docs/configuration.md#dew-heaters).
- **ESP32 display firmware 0.3.3:** a dew line ("Dew 1.3C 100%", amber while the warning is on) on a rig's detail screen.

**Changed**
- The planner is now called **[Astro Target Planner](https://dgsgc.github.io/astro-target-planner/)** (it was Astro Mosaic Planner). The web page links to its new address and its button reads **Show in Target Planner**; the old address forwards, so earlier versions keep working.

## 0.3.5 (1 December 2026)

With Mac app `mac-v0.1.5` and Windows app `win-v0.1.4`. Setup page wording only; nothing else changed.

**Changed**
- The setup page calls the tracker rig type **Star Tracker Controller** (it works with any tracker controller that has a status page).
- The setup page's filter-wheel tick box moved under each ASIAIR rig's **More**, and is hidden for PHD2 rigs (the report only uses it for ASIAIR pauses).

## 0.3.4 (30 November 2026)

With Mac app `mac-v0.1.4` and Windows app `win-v0.1.3`.

**Added**
- **Mosaic progress for the Astro Mosaic Planner:** the web server's new `/progress.json` counts the light frames each ASIAIR plan target has had (from the app port's Sequence events, over every recorded night and the archive). The web page shows the total and a **Show in Mosaic Planner** link, which opens the planner with the counts so it can tick off finished panels. Needs `app_port` on the ASIAIR rig and night recording on.

**Changed**
- **The mosaic planner is now called [Astro Mosaic Planner](https://dgsgc.github.io/astro-mosaic-planner/)** (it plans for N.I.N.A. rigs too). The web page's planner link and the project page use its new address; the old one forwards.
- **ESP32 display firmware 0.3.2:** the shared colours, as on the web page (cool dark greys, the same green, amber, red, RA and Dec). Nothing else changed.

## 0.3.3 (27 November 2026)

With Mac app `mac-v0.1.3` and Windows app `win-v0.1.2`. There's also a project page now: https://dgsgc.github.io/astro-rig-monitor/

**Changed**
- **A common look with the other tools** ([shared design](https://github.com/dgsgc/dgsgc.github.io/tree/main/design)): the web page, setup page and morning report use the same colours, and the crosshair icon sits by the title. Main buttons on the setup page are green, and its section headings are small capitals.
- **The morning report uses the computer's own font**, so it no longer loads fonts from Google and looks the same without the internet.

## 0.3.2 (26 November 2026)

With Mac app `mac-v0.1.2` and Windows app `win-v0.1.1`.

**Changed**
- **The apps open the setup page in a window of their own** instead of a browser tab: the Mac app in its own window, the Windows app in an Edge window without tabs or an address bar (your usual browser if Edge isn't there). It's the same setup page; after **Save and start** the window shows the monitor's page. Links to other sites open in your browser.

**Fixed**
- `python -m arm` with no settings yet no longer starts its setup page on a port another program already uses (macOS allowed it to share the port with a monitor that was already running); it says so instead.

## 0.3.1 (26 November 2026)

The Mac app is updated to `mac-v0.1.1` with these changes.

**New**
- **One-command install for a Raspberry Pi or Linux** (`tools/install.sh`): downloads the newest release, installs it with its own Python environment and a systemd service, and prints the setup page's address. Run it again to update; `--remove` removes it. Tested end to end on x86 and ARM Ubuntu.
- **Windows app** (`windows/`, released separately as `win-v0.1.0`): an installer with its own Python, a tray icon with the same menu as the Mac app, and a background task that runs the monitor from login, keeps the PC awake and restarts it if it stops. No administrator rights needed. Built and tested end to end by GitHub Actions ([windows/README.md](windows/README.md)).
- The monitor exits with `ARM_RESTART_EXIT` instead of restarting itself when a supervisor sets it (the Windows launcher), so a restart never leaves a stray copy.
- A monitor set up from another computer keeps `setup_from_lan = true`, and its web page shows the **Add rigs or change settings** link on other computers too.

**Changed**
- Web page: the buttons now say **Night mode** (with a moon) and **Keep screen on** (with a phone; it reads **Screen stays on** while it works). Keep screen on is about the device showing the page, not the monitor's computer. On a phone they sit on their own row, so the title isn't cut short.

**Fixed**
- The fake rig's ASIAIR mode introduced itself as PHD2 and answered PHD2's question, so setup took it for PHD2. It now introduces itself like a real ASIAIR and answers nothing.
- Pi and Linux installer: if GitHub turns away its lookup of the newest release (it limits anonymous lookups, which busy shared networks can hit), it reads the latest-release page instead.
- Windows: after an update the monitor starts again straight away, also for a silent install or the same installer run twice (it used to wait for the next login).
- Windows: the background task now gets the account name from Windows, so it can also be set up from an SSH session (where `USERDOMAIN` is `WORKGROUP`).

## 0.3.0 (26 November 2026)

**New**
- **Mac app** (`mac/`, released separately as `mac-v0.1.0`): Astro Rig Monitor as a menu-bar app with its own Python, for Apple Silicon and Intel. It runs the monitor in the background from login and opens the setup page the first time. Its menu has the status, the page in your browser or on your phone (with a QR code), the setup page, a test notification, the log and updates. Built with `mac/build.sh` ([mac/README.md](mac/README.md)).
- **Setup page:** start the monitor without a `config.toml` and it serves a setup page at `http://localhost:8080/setup` instead: add rigs (with the same listen to detect their settings, which now also asks PHD2 once for its guide scale, a read-only question, so it doesn't have to be typed in), an optional all-sky camera per rig with a Check button that shows the picture (Dropbox share links are made direct), phone alerts with a test button, site position, reports and MQTT. Saving starts the monitor. Later, the web page links to it on the monitor's own computer to add rigs or start again; the monitor restarts itself with the new file. Only the monitor's own computer can use it unless you pass `--setup-from-lan` (first run) or set `[web] setup_from_lan = true`. `python -m arm setup` still works.
- **Fake rig** (`tools/fake_rig.py`) answers `get_pixel_scale` like PHD2 (`--pixel-scale`).

**Upgrading from 0.2.0:** pull, then run the service installer again. `config.toml` needs no changes. To move to the Mac app instead, see [mac/README.md](mac/README.md#coming-from-the-terminal-install).

## 0.2.0 (26 November 2026)

**New**
- **Build your own display:** a step-by-step guide ([docs/build-a-display.md](docs/build-a-display.md)) for kiosk screens, your own web page, a desktop window, a microcontroller over MQTT and Home Assistant, with working examples in `examples/` (a web page and a small always-on-top desktop window).
- **ESP32 desk display firmware** in `esp32/`, for the Guition JC3248W535: overview rows, guide graph, all-sky picture, guiding and health LEDs, power saving, and updates over WiFi with rollback. Your rigs and settings go in `config_local.h` ([esp32/README.md](esp32/README.md)).
- **Trackers without guiding** (`dialect = "tracker"`): a camera on a star tracker run by a small controller, watched through its JSON status page. Frames, star size and stars found; warnings for cloud, focus drift and a full card; alerts for a run error, the controller going offline or a flat camera battery. Shown on the web page, the desk display and in the night report.
- **ASIAIR app port** (optional, `app_port = 4700`, listen-only): pauses get their real names (autofocus and why, filter change), stuck tasks alert, and the page and report show target, sub count, filter and focus.
- **Night recordings archive:** `[report] archive_dir` keeps a gzipped copy of every night, never deleted.
- **Web server:** `/state.json` (one snapshot of every rig) and `[web] allow_origin` so a page served elsewhere can read the live data.
- **All-sky pictures** in three sizes, with a gentler brightening that keeps colours natural.

**Changed**
- **Settle alerts:** NINA's retried settle counts as the same dither, and a settle alert clears after `settle_clear_s` (120 s) of guiding within the levels.
- **ASIAIR connections:** two staggered read-only links per ASIAIR, so no guide frames are missed when it drops a connection.

**Upgrading from 0.1.0:** pull, then run the service installer again. `config.toml` needs no changes; the new settings are all optional.

## 0.1.0 (13 November 2026)

First public version: guiding from ASIAIR and PHD2 (including NINA) on port 4400, OK / WARN / ALERT with persistence, star lost and guiding stopped, rigs going offline, the web page, ntfy and Discord alerts, night reports, optional MQTT, and service installers for macOS, Linux and Windows.
