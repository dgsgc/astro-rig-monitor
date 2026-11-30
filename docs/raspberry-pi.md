# Astro Rig Monitor on a Raspberry Pi or Linux

A Raspberry Pi makes a good always-on home for the monitor: it's small, quiet and uses very little power. Any Linux
computer works the same way.

**Needs:** Raspberry Pi OS (Bookworm or later), Debian 12 or later, or Ubuntu 24.04 or later, on the same network as
your rigs.

## Install

1. **Paste this into a terminal on the Pi**, as your normal user. It asks for your password once, to add the service:

   ```bash
   curl -fsSL https://raw.githubusercontent.com/dgsgc/astro-rig-monitor/main/tools/install.sh | bash
   ```

   It downloads the newest release, sets it up with its own Python, and starts it as a service.

2. **Open the address it prints** (`http://<the Pi's address>:8080/setup`) on your phone or computer, add your rigs
   and press **Save and start**. [Getting started](getting-started.md) shows each step.

3. **Open the monitor** at `http://<the Pi's address>:8080` on your phone. *Share → Add to Home Screen* makes it open
   like an app.

The monitor starts by itself when the Pi boots and restarts if it stops.

## Day to day

| | |
|---|---|
| **Add a rig or change settings** | The **Add rigs or change settings** link at the bottom of the web page |
| **Update** | Run the install command again. Your settings stay. |
| **Restart** | `sudo systemctl restart astro-rig-monitor` |
| **The log** | `~/astro-rig-monitor/arm.log` |
| **Settings file** | `~/astro-rig-monitor/config.toml` (every setting is in [configuration](configuration.md)); restart after editing it |
| **Remove** | `curl -fsSL https://raw.githubusercontent.com/dgsgc/astro-rig-monitor/main/tools/install.sh \| bash -s -- --remove` |

**Find the Pi's address:** run `hostname -I` on the Pi, or look for it in your router's list of devices. Give it a
fixed address there (a DHCP reservation), so the web page link doesn't change.

## Running from source instead

See [Running from source](development.md#running-from-source).
