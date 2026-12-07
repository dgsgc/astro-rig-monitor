# Astro Rig Monitor on a NAS (Docker)

If you have a NAS that's on all night anyway, it can run the monitor: no computer has to stay on for it, and no
extra box is needed. Any always-on Linux computer with Docker works the same way.

## Will it run on my NAS?

**If your NAS can run Docker containers, it can run this.** Look in its app centre for Container Manager,
Container Station or Docker. The image is built for both Intel/AMD and 64-bit ARM processors. The monitor is light:
a few tens of MB of memory and almost no processor time.

| Works | Doesn't |
|---|---|
| Synology "+" models (DS224+, DS423+, DS923+ and so on), with Container Manager | Synology value and "j" models (DS223j, DS124 and similar): Synology doesn't offer Container Manager on most of them |
| QNAP, Intel and ARM models, with Container Station | Older NAS boxes with 32-bit ARM processors |
| Asustor (Docker app), TerraMaster (TOS 5 or later) | TrueNAS CORE (no Docker; TrueNAS SCALE works) |
| Unraid, TrueNAS SCALE, OpenMediaVault | WD My Cloud Home and similar boxes without containers |
| Any Linux PC, mini PC or 64-bit Raspberry Pi with Docker | |

If yours isn't covered, run the monitor on a Mac, Windows PC or Raspberry Pi instead ([install](../README.md#install)).

**Not released yet.** The image will be published as `ghcr.io/dgsgc/astro-rig-monitor` with the next release.
Until then, build it yourself from the repository's top folder: `docker build -t astro-rig-monitor .`

## Set up

1. **Make a folder** on the NAS for the monitor's settings, log, night recordings and reports, for example
   `/volume1/docker/astro-rig-monitor`.
2. **Start the container** with [compose.yaml](../docker/compose.yaml). Change three things in it:
   - `TZ`: your time zone (for example `Europe/London`, `America/New_York`). The morning report and which night a
     recording belongs to follow it.
   - `user`: the user and group ids that own the folder from step 1. Over SSH, `id yourname` shows them (on a
     Synology often `1026:100`). Or leave the line out to run as root.
   - the folder from step 1, in place of `./config`.

   **QNAP:** its own admin page uses port 8080, so change `"8080:8080"` to, say, `"8085:8080"` and use that port
   below.
3. **Open the setup page** at `http://<your NAS>:8080/setup` from any computer or phone at home, add your rigs and
   press **Save and start**. [Getting started](getting-started.md) shows each step. In Docker:
   - **Rigs:** use their IP addresses, not names ending in `.local`. Give each rig a fixed address in your router
     (a DHCP reservation).
   - **Web page port** stays as it is: the port people use is the one in `compose.yaml`.
4. **Open the monitor** at `http://<your NAS>:8080` on your phone. *Share → Add to Home Screen* makes it open like
   an app.

With plain Docker instead of compose:

```bash
docker run -d --name astro-rig-monitor --restart unless-stopped \
  -e TZ=Europe/London --user 1000:1000 \
  -v /volume1/docker/astro-rig-monitor:/config \
  -p 8080:8080 ghcr.io/dgsgc/astro-rig-monitor:latest
```

## Day to day

| | |
|---|---|
| **Add a rig or change settings** | The **Add rigs or change settings** link at the bottom of the web page |
| **Update** | Pull the new image and recreate the container (with compose: `docker compose pull && docker compose up -d`). Your settings stay in the folder. |
| **The log** | The container's log in the NAS's Docker app, and `arm.log` in the settings folder |
| **Settings file** | `config.toml` in the settings folder (every setting is in [configuration](configuration.md)); restart the container after editing it |

## Good to know

- **The NAS must stay on through the night.** If it sleeps or powers down, nothing watches your rigs. While a rig
  guides, the monitor adds a line to its night recording every few seconds, so the disk holding the settings folder
  stays awake then. Put the folder on an SSD volume if you'd rather the hard disks slept.
- **iPhone app:** the app can't find a monitor in Docker by itself. In the app's Settings, type the web page's
  address (`<your NAS>:8080`). Live Activity updates and alerts then work as on any other computer.
- **ESP32 display or Home Assistant:** these read MQTT. If you have no broker yet, `compose.yaml` has one ready:
  start it with `docker compose --profile display up -d` and give the broker on the setup page as `mosquitto`, port
  `1883`. It has no passwords, so keep it on your home network.
- **A remote observatory over Tailscale:** the NAS needs Tailscale too, set up so other apps can reach your
  tailnet. On a Synology that means Tailscale's "outbound connections" step from its Synology guide; otherwise the
  container can't reach the remote PC's 100.x address.
- **Anyone on your home network can change its settings,** as with any NAS app. Don't forward port 8080 (or 1883)
  through your router; use a VPN such as Tailscale to look in from elsewhere.
- **Read-only:** as everywhere else, the monitor only listens to your rigs and never sends them a command.
