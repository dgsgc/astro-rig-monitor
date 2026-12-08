# Astro Rig Monitor

**All your rigs on one screen, and an alert on your phone only when guiding goes wrong.** It reads the guiding of
every rig on your network from an **ASIAIR** or **PHD2** (including PHD2 driven by **N.I.N.A.**) and tells you when RMS
creeps up, the guide star is lost, guiding stops and doesn't come back, or a rig goes offline.

- **Web page** for your phone, tablet or computer: every rig at a glance, a guide graph per rig, and a red night mode.
- **Phone alerts** through the free [ntfy](https://ntfy.sh) app or Discord.
- **A report every morning:** each rig's guiding through the night, every alert, and why each pause happened.
- **Works with the other tools:** it shows how many frames each [Astro Target Planner](https://astroimagingtools.com/astro-target-planner/)
  mosaic panel has had (**Show in Target Planner**), and watches [Star Tracker Controller](https://github.com/dgsgc/star-tracker-controller)
  runs too (frames, star size, cloud and focus warnings).
- **Optional desk display:** an ESP32 touch screen with a warning light, or [build your own](docs/build-a-display.md)
  (tablet, Raspberry Pi screen, Home Assistant).

**It's read-only:** it only listens to the guiding events your ASIAIR or PHD2 already broadcast, so it can't upset a
running plan or sequence. Free and open source (MIT). **[Project page](https://astroimagingtools.com/astro-rig-monitor/)**

![Every rig at a glance on a desktop](docs/screenshots/desktop-overview.png)

## Install

Run it on a computer that stays on through the night, on the same network as your rigs. It uses very little power.

| Computer | Get it | Step by step |
|---|---|---|
| **Mac** (macOS 13+) | [Apple Silicon](https://github.com/dgsgc/astro-rig-monitor/releases/download/mac-v0.1.12/Astro-Rig-Monitor-Apple-Silicon.zip) · [Intel](https://github.com/dgsgc/astro-rig-monitor/releases/download/mac-v0.1.12/Astro-Rig-Monitor-Intel.zip) | [Mac guide](mac/README.md) |
| **Windows** 10 or 11 | [Installer](https://github.com/dgsgc/astro-rig-monitor/releases/download/win-v0.1.8/Astro-Rig-Monitor-Setup.exe) | [Windows guide](windows/README.md) |
| **Raspberry Pi** or Linux | `curl -fsSL https://raw.githubusercontent.com/dgsgc/astro-rig-monitor/main/tools/install.sh \| bash` | [Raspberry Pi guide](docs/raspberry-pi.md) |
| **NAS** with Docker (Synology, QNAP, Unraid…) | `ghcr.io/dgsgc/astro-rig-monitor` | [NAS guide](docs/docker.md) |

Then the setup page opens: **[Getting started](docs/getting-started.md)** walks you through it with pictures. In short:

1. **Add each rig:** its address, then **Listen to detect its settings** while it's guiding; it fills in the rest.
2. **Set its levels:** WARN and ALERT in total RMS. A good start is WARN at half your imaging pixel scale and ALERT
   at 0.8×; adjust after the first morning report.
3. **Phone alerts:** install the free [ntfy](https://ntfy.sh) app and subscribe to the topic the page gives you.
4. **Open it on your phone:** the app's menu shows a QR code. *Share → Add to Home Screen* makes it open like an app.

**Works with:** any ASIAIR, and PHD2 2.6 or later on its own or driven by N.I.N.A. (its event server, *Tools → Enable
Server*, is on by default). With N.I.N.A., also install its free **Advanced API** plugin to see the target, filter and
frames taken ([`nina_url`](docs/configuration.md#what-nina-is-imaging-optional-nina_url)). Give each rig a fixed address on your router. A remote observatory works over
[Tailscale](https://tailscale.com) or another VPN; never open port 4400 to the internet.

## What it alerts on

| Level | When |
|---|---|
| OK | Guiding, total RMS below your WARN level |
| WARN | Total RMS above WARN for about 20 s |
| ALERT | RMS above ALERT for about 20 s; star lost or guiding stopped for more than 20 s; a goto, autofocus or meridian flip that takes too long; settling failing 3 times in a row; the rig going offline |

One bad frame never alerts, and dithers don't count. Routine pauses (gotos, autofocus, filter changes, flips) show as
"Paused by plan". A rig disarms itself when its plan finishes or the sun comes up, so it doesn't alert all morning.

<p>
<img src="docs/screenshots/phone-overview.png" width="30%" alt="Every rig on a phone">
<img src="docs/screenshots/phone-kkro-alert.png" width="30%" alt="A rig in ALERT on a phone">
<img src="docs/screenshots/phone-sqa55-detail.png" width="30%" alt="A rig in WARNING on a phone">
</p>

## Questions

**Can it upset a running session?** No. It only listens to what the ASIAIR or PHD2 already broadcast and never sends a
rig a command. (When you press **Listen** during setup, PHD2 is asked one read-only question, its guide scale.)

**Does it need the internet?** No, everything runs on your own network. Phone alerts go out through ntfy or Discord,
so those need it.

**Where's the morning report?** At 08:00 it builds a one-page report for the night, linked at the bottom of the web
page.

**Can I check it away from home?** Yes, over [Tailscale](https://tailscale.com) or another VPN to the computer it runs
on. Phone alerts reach you anywhere.

**How do I add a rig or change a setting later?** In the app's menu: **Add Rigs or Change Settings…** (on a Raspberry
Pi, the link at the bottom of the web page). Every setting is described in [configuration](docs/configuration.md).

**Why don't my numbers match the ASIAIR app exactly?** The [configuration guide](docs/configuration.md#matching-the-numbers-you-see)
explains the settings that make them match.

## Documentation

- [Getting started](docs/getting-started.md): the setup page step by step, with pictures.
- Install guides: [Mac](mac/README.md), [Windows](windows/README.md), [Raspberry Pi or Linux](docs/raspberry-pi.md), [NAS (Docker)](docs/docker.md).
- [Configuration](docs/configuration.md): every setting, ASIAIR / PHD2 / NINA notes, alerts, night reports, the web page.
- [Build your own display](docs/build-a-display.md): kiosk screens, your own web page, a desktop window, ESP32 over MQTT, Home Assistant.
- [MQTT message spec](docs/mqtt-spec.md): every message and field, for displays and integrations.
- [Development](docs/development.md): running from source, tests, a fake rig for testing without a telescope, replaying a logged night.
- [Changes](CHANGELOG.md): what's new in each version, and how to upgrade.

## Support

It's free. If it helps your imaging, you can [buy me a coffee](https://buymeacoffee.com/ggkl5sddcp).

## Licence

MIT. See [LICENSE](LICENSE).
