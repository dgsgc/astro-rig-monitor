# Getting started

Once it's installed ([Mac](../mac/README.md), [Windows](../windows/README.md) or [Raspberry Pi](raspberry-pi.md)), the
setup page opens by itself. It takes about five minutes. It's easiest on a night when your rigs are guiding, so the
page can check each one as you add it.

## 1. Add each rig

![Find my rigs and a rig on the setup page: name, ASIAIR, its address, Listen to detect its settings, and the WARN and ALERT levels](screenshots/setup-rig.png)

- **Find my rigs:** switch your rigs on, then press it. It lists the ASIAIRs and PHD2 it finds on your home network. Add
  the ones you want and it fills in their details, or type them in yourself.
- **Name:** what the web page calls it, for example “Refractor”.
- **What it is:** **ASIAIR**, or **PHD2** for a rig guided by PHD2 (on its own or with N.I.N.A.).
- **Address:** the ASIAIR's IP address (the ASIAIR app shows it under Settings → About), or the PC running PHD2.
  Leave the port at 4400.
- **Listen to detect its settings:** press it while the rig is guiding. Within a minute it works out what the rig is
  and the units it reports, and fills them in. It only listens (PHD2 is asked one read-only question, its guide
  scale).
- **WARN and ALERT:** total RMS in arcseconds. 1.00 and 1.50 suit most rigs, so leave them
  as they are to start with. After three good nights the monitor suggests levels to match how the rig guides.
- **All-sky camera** (optional): the address of its latest picture, shown with the rig so you can see whether it's
  cloud. Press **Check** to see how it looks.

**+ Add another rig** for each of the others. Rigs at one site get the same sky camera automatically.

## 2. Phone alerts and where you are

![Where you are, phone alerts with an ntfy topic, Send a test alert and the iPhone app](screenshots/setup-alerts.png)

- **Where you are** (optional): your nearest town's latitude and longitude. When the sun comes up, rigs that have
  stopped guiding switch off their alerts, so a finished night doesn't alert all morning.
- **Phone alerts:** install the free **ntfy** app on your phone ([iPhone](https://apps.apple.com/app/ntfy/id1625396347),
  [Android](https://play.google.com/store/apps/details?id=io.heckel.ntfy)), tap **+** and subscribe to the topic
  the page shows. Press **Send a test alert** to check it arrives. A Discord channel works too.
- **iPhone app** (optional): tick it to use the [Astro Rig Monitor app](https://apps.apple.com/app/astro-rig-monitor/id6844165907),
  which shows your rigs on the Lock Screen while they guide. The app finds the monitor by itself on your home Wi-Fi.
- **Also alert on WARN:** leave it off to be notified only of real problems.

Press **Save and start**. The monitor starts straight away.

## 3. Open it on your phone

In the Mac or Windows app's menu, choose **Open on Your Phone…** and scan the QR code (on a Raspberry Pi, open
`http://<the Pi's address>:8080`). Then *Share → Add to Home Screen*, and it opens like an app.

<p>
<img src="screenshots/phone-overview.jpg" width="30%" alt="Every rig on a phone">
<img src="screenshots/phone-settings.jpg" width="30%" alt="Settings on a phone">
<img src="screenshots/phone-night.jpg" width="30%" alt="Night view on a phone">
</p>

Every rig shows its total RMS and a 10-minute trend, in green, amber (WARN) or red (ALERT). Tap a rig for its guide
graph, stats and sky picture. **Settings → Night view** (the sliders icon, top right) turns the page red.

## 4. The next morning

At 08:00 the monitor makes a one-page report of the night, linked at the bottom of the web page: each rig's guiding
through the night, every alert and why each pause happened. After three good nights it also
says if other WARN and ALERT levels would suit a rig better: press **Use these** on the web page to accept them.

## Later

- **Add a rig or change settings:** **Add Rigs or Change Settings…** in the app's menu (on a Raspberry Pi,
  **Settings → Add rigs or change settings** on the web page).
- **Everything else** (the ASIAIR's optional app port for target, sub count and autofocus; how long a planned pause
  may last; matching the ASIAIR app's numbers exactly) is in [configuration](configuration.md).
- **A desk display** with a warning light, or your own screen: [build your own display](build-a-display.md).
