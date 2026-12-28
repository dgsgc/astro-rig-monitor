# Astro Rig Monitor for iPhone, iPad and Apple TV

A Live Activity for the monitor: every armed rig on the Lock Screen and in the Dynamic Island, with its
level colour, what it's doing and its total RMS. Tapping it opens the app: a card per rig, and for each rig its guide graph, figures, plan progress and sky picture, live from the monitor (the monitor's web page is one tap away). On an iPad it has a sidebar of rigs, a 2 × 2 dashboard with the last sub and all-sky picture on each card, and keyboard shortcuts. Settings → Demo shows made-up rigs without a monitor.

**Most people don't need this page:** the app is free on the [App Store](https://apps.apple.com/app/astro-rig-monitor/id6844165907) for iPhone, iPad and Apple TV, and works with any monitor 1.0 or later (tick **Use the Astro Rig Monitor iPhone app** on its setup page). See [App help](https://astroimagingtools.com/astro-rig-monitor/support/).

This page is for building the app yourself from this source. Pushes have to be signed by the same developer account as the app, so a build of your own needs your own APNs key in the monitor's settings (the App Store app's pushes go through the project's push relay instead).

## What you need

- A Mac with Xcode 16 or later, and a paid Apple developer account.
- An iPhone with iOS 18 or later. With an Apple Watch (watchOS 11 or later), the Live Activity also shows in the Watch's Smart Stack with its own compact layout, and ALERT notifications tap your wrist.
- The monitor 1.0 or later, running on a computer with `curl` (HTTP/2) and `openssl`; macOS has both.

## Steps

1. **APNs key:** [developer account](https://developer.apple.com/account/resources/authkeys/list) → Keys → +,
   tick *Apple Push Notifications service*, environment *Sandbox & Production*. Download the `.p8` (you can only
   do this once) and keep it somewhere private on the monitor's computer, e.g. `~/.arm-apns/`. Never put it in a
   repository.
2. **Your settings:** copy these into `ios/Local.xcconfig` (not in git):

   ```
   DEVELOPMENT_TEAM = ABCDE12345
   ARM_BUNDLE_ID = com.yourname.rigmonitor
   ARM_MONITOR_URL = http:/$()/192.168.1.10:8080
   ```

   (`$()` stops `//` being read as a comment. The address is only the app's starting value.)
3. **Xcode:** Settings → Accounts → add your Apple ID. Open `ios/AstroRigMonitor.xcodeproj`, plug in the iPhone
   (or pair it over Wi-Fi), pick it at the top and press Run. Xcode registers the app ID with push notifications
   itself. On the phone, allow Developer Mode (Settings → Privacy & Security) when asked.
4. **The monitor:** add an `[ios]` section (docs/configuration.md, “iPhone Live Activity”) with the key file, Key
   ID, Team ID and the same bundle ID, and restart it.
5. **The app:** open it on your home network (or Tailscale), check the address in Settings and tap
   *Register with the monitor*. Allow Live Activities when asked. For alerts that stay until you clear them,
   turn on *Notify on ALERT* under Alerts and allow notifications.

The Home Screen widgets share an app group with the app, `group.<your bundle ID>`; Xcode registers it with the rest.

A build from Xcode uses Apple's test (sandbox) push service; the app tells the monitor which one to use.

## Home Screen widgets

**Rigs** (small) has a mark and a name per rig. **Last Sub and Sky** (small, medium and large) has the last sub and the
all-sky camera; the large size adds each rig's target and frames. Hold a widget → Edit Widget to choose the rig and the
camera. The code is in `Widget/`, and what they share with the app in `Shared/`.

iOS decides when a widget may fetch, often 15 to 60 minutes apart, so every widget says how old its news is and loses its
colour after 30 minutes. The app also saves the latest rigs and pictures for the widgets each time you open or leave it.
A widget only reads the monitor (`/state.json`, `/sub/` and `/sky/large/`), on your home network or over Tailscale. For
alerts, use the Live Activity and notifications: a widget is too slow for that.

## Apple TV

`AstroRigMonitorTV.xcodeproj` builds the Apple TV app (tvOS 18 or later) from `TV/` and the shared code in
`App/Native/` (the monitor connection, finding the monitor and demo mode). It uses the same bundle ID as the
iPhone app, so one App Store listing covers both. It finds your monitor on your network by itself, or you can
type its address; *Try the Demo* shows made-up rigs. Like the iPhone app, it never sends anything to a rig: on a
rig's page, *Disarm Alerts* and *Arm Alerts* only switch the monitor's alerts.


- `Shared/RigActivityAttributes.swift`: what the Live Activity shows; must match `arm/live.py`.
- `Widget/`: the Lock Screen and Dynamic Island views.
- `App/`: settings, registration and the web page.
- `TV/`: the Apple TV app's screens, icon and settings.
- `App/Native/`: the native screens, fed by the monitor's `/events` stream (`MonitorData.swift`), and demo mode's made-up rigs (`DemoFeed.swift`).
