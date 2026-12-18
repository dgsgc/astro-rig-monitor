# Development

## Running from source

For running from the source code on any computer, instead of the apps or the Pi installer. Needs Python 3.11 or later and git.

```bash
git clone https://github.com/dgsgc/astro-rig-monitor.git
cd astro-rig-monitor
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt          # Windows: .venv\Scripts\pip install -r requirements.txt
.venv/bin/python -m arm                        # first run: serves the setup page; Ctrl+C to stop
```

On Windows, use `.venv\Scripts\python` in place of `.venv/bin/python`. The first time, there's no `config.toml` yet, so the monitor serves the [setup page](../README.md#setting-up-your-rigs) at `http://localhost:8080/setup`. On a computer without a screen (a Raspberry Pi, say), run `.venv/bin/python -m arm --setup-from-lan` instead and open `http://<its address>:8080/setup` from another computer. Rather answer questions in the terminal? `.venv/bin/python -m arm setup` asks the same questions and writes `config.toml`.

**Run it in the background.** Once it's set up, stop it (Ctrl+C) and install it as a service that starts by itself and comes back after a reboot:

| System | Install / update | Remove |
|---|---|---|
| Raspberry Pi, Linux | `tools/install_service_linux.sh` | `tools/install_service_linux.sh --remove` |
| Windows (PowerShell, if not using the app) | `powershell -ExecutionPolicy Bypass -File tools\install_service_windows.ps1` | same with `-Remove` |
| macOS (if not using the app) | `tools/install_service_mac.sh` | `tools/install_service_mac.sh --remove` |

Each installer copies the program and your `config.toml` to `~/astro-rig-monitor` (Windows: `%USERPROFILE%\astro-rig-monitor`), makes its own Python environment there, and starts the service. Run it again after updating the code (`git pull`) or changing `config.toml`. The log is `arm.log` in that folder. To keep your `config.toml` somewhere else (say, a private folder or repo), add `--config <path>` (Windows: `-Config <path>`).

The service runs from its own copy of `config.toml`. Changes made on the setup page go into that copy, so if you keep the original elsewhere, copy them back before running the installer again (it overwrites the copy).

## Layout

| Path | What it does |
|---|---|
| `arm/monitor.py` | Per-rig logic: guiding state from events and ASIAIR flags, screen and alert RMS, bands with hysteresis and persistence, stop / lost / offline rules, arming. No network code |
| `arm/stats.py` | Standard deviation or RMS about zero; total = √(RA² + Dec²) |
| `arm/source.py` | Read-only TCP reader per rig, with reconnects |
| `arm/publish.py` | Outputs (MQTT, dry-run printer, none) and the scheduler that decides what goes out when |
| `arm/notify.py` | ntfy and Discord alerts |
| `arm/web.py`, `arm/web_static/` | The web page (standard library HTTP server, Server-Sent Events) |
| `arm/recorder.py`, `morning.py`, `report.py` | Night recording and the morning report |
| `arm/sky.py` | All-sky camera images |
| `arm/sun.py` | Sun position, for dawn and meridian flips |
| `arm/setup.py` | `python -m arm setup` (questions in the terminal) |
| `arm/setup_web.py`, `arm/web_static/setup.html` | the setup page (`/setup`), also served on the first run when there's no config file |
| `arm/sim.py` | Synthetic PHD2 / ASIAIR streams for tests and tools |
| `tools/fake_rig.py` | Serves a synthetic stream on localhost, to test without a telescope |
| `tools/guide_logger.py` | Records a rig's raw stream to a file (read-only) |
| `tools/replay.py` | Runs a recording or a scenario through the logic offline, with CSV output |
| `tools/night_report.py` | Builds a night report by hand |
| `tools/install.sh` | The one-command Raspberry Pi / Linux installer. `ARM_FROM=<checkout>` installs a checkout instead of the newest release; CI runs it end to end (`.github/scripts/test_install.sh`) |
| `arm/tracker.py` | Trackers without guiding: reads the controller's status page |
| `mac/` | The Mac app: menu-bar app and launcher (Swift), `build.sh` (bundles Python), icon tool. See [mac/README.md](../mac/README.md) |
| `windows/` | The Windows app: tray icon, launcher and scheduled task (`armwin`, Python), `build.ps1` (bundles Python, builds the Inno Setup installer), `test_install.ps1` (CI). See [windows/README.md](../windows/README.md) |
| `esp32/` | Firmware for the ESP32 desk display (Arduino, LVGL) and its Wi-Fi update script |
| `examples/` | Starting points for your own display: a web page and a desktop window (see [build-a-display.md](build-a-display.md)) |

## Tests

```bash
.venv/bin/python -m unittest discover -s tests
```

## Without a telescope

```bash
.venv/bin/python tools/fake_rig.py --port 4401 --scenario mixed --loop
```

Point a rig at `host = "127.0.0.1"`, `port = 4401`, and run with `--dry-run` to print every message instead of publishing it. Scenarios: good, warn, alert, starlost, stopped, mixed.

## Recording and replaying a night

```bash
.venv/bin/python tools/guide_logger.py --rig refractor=192.168.1.50 --hours 12
.venv/bin/python tools/replay.py guide_logs/refractor_YYYYMMDD_HHMM.jsonl --config config.toml --rig refractor --csv out.csv
```

Any rig setting can be overridden in the replay to try alternatives, e.g. `--screen-method rms --screen-window 50`. The night recorder's files (`nights/`) use the same format.

## Ground rules

- **Never write to a rig's socket.** Connections to port 4400 are listen-only. PHD2's JSON-RPC on the same port could control guiding; it isn't used.
- Alerting must never wait on anything slow: the web page, notifications, sky images and reports run on their own threads.

## Releasing

1. Bump `arm/__init__.py` (the monitor), and `mac/VERSION` / `windows/VERSION` for app changes; add a `CHANGELOG.md` entry.
2. Tag `v…` (the monitor, marked **Latest**: the Pi installer falls back to the latest-release page), `mac-v…` and `win-v…` (never marked Latest). The Mac downloads (a `.dmg` and a `.zip` for each of Apple Silicon and Intel; upload all four) come from `mac/build.sh`, the Windows installer from the `windows app` workflow's artifact on `main`.
3. **Update the direct download links** to the new `mac-v…` / `win-v…` tags: the README's Install table, `mac/README.md`, `windows/README.md` and the fallback links in `site/index.html`.

