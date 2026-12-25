"""The tray icon: status and shortcuts. It never talks to the rigs; it reads the monitor's own
/state.json. Quitting it doesn't stop the monitor (that's the scheduled task's job).

    pythonw -s -B -m armwin.tray              the icon (makes sure the task is installed and current)
    pythonw -s -B -m armwin.tray --uninstall  remove the task and the login entry (the uninstaller runs this)
    python  -s -B -m armwin.tray --check      build the menu once and exit (for tests)

The Microsoft Store copy (paths.STORE) differs only where Windows makes it: Windows starts the icon
and the monitor at login (Settings → Apps → Startup), the Store updates it, and on first run it offers
to bring over the download version's settings and to uninstall that version.
"""

import ctypes
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
import winreg

from . import paths, task

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
CREATE_NO_WINDOW = 0x08000000


# --- small Windows helpers ----------------------------------------------------------------------

def message(title: str, text: str, yes_no: bool = False) -> bool:
    MB_YESNO, MB_ICONINFO, MB_TOPMOST, MB_SETFOREGROUND = 0x4, 0x40, 0x40000, 0x10000
    flags = MB_ICONINFO | MB_TOPMOST | MB_SETFOREGROUND | (MB_YESNO if yes_no else 0)
    return ctypes.windll.user32.MessageBoxW(None, text, title, flags) == 6       # IDYES


def single_instance() -> bool:
    name = "Local\\AstroRigMonitorTrayStore" if paths.STORE else "Local\\AstroRigMonitorTray"
    ctypes.windll.kernel32.CreateMutexW(None, False, name)
    return ctypes.windll.kernel32.GetLastError() != 183                          # ERROR_ALREADY_EXISTS


def login_command() -> str:
    return f'"{paths.PYTHONW}" {" ".join(paths.PY_FLAGS)} -m armwin.tray'


def at_login() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, paths.TASK)
            return True
    except OSError:
        return False


def set_at_login(on: bool):
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, paths.TASK, 0, winreg.REG_SZ, login_command())
        else:
            try:
                winreg.DeleteValue(k, paths.TASK)
            except OSError:
                pass


def edge() -> str:
    """Microsoft Edge's program, which every Windows 10 and 11 PC has, or "" if it's missing."""
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            p = winreg.QueryValue(root, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe")
            if p and os.path.exists(p.strip('"')):
                return p.strip('"')
        except OSError:
            pass
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles")):
        p = os.path.join(base or "", "Microsoft", "Edge", "Application", "msedge.exe")
        if base and os.path.exists(p):
            return p
    return ""


def open_app_window(url: str):
    """A page in a window of its own (Edge's app mode: no tabs or address bar), or the normal
    browser if Edge isn't there."""
    e = edge()
    if e:
        try:
            subprocess.Popen([e, f"--app={url}", "--window-size=820,900"], creationflags=CREATE_NO_WINDOW)
            return
        except OSError:
            pass
    webbrowser.open(url)


def version_tuple(v: str):
    return tuple(int(x) if x.isdigit() else 0 for x in v.split("."))


# --- each rig's status (same rules as the web page and the Mac menu) ----------------------------

STATE_LABEL = {"guiding": "Guiding", "dithering": "Dithering", "settling": "Settling", "star_lost": "Star lost",
               "stopped": "Stopped", "paused": "Paused", "looping": "Looping", "calibrating": "Calibrating",
               "busy": "Busy", "idle": "Idle", "unknown": "No data", "imaging": "Imaging",
               "focusing": "Refocusing", "done": "Done", "error": "Error"}
COLOURS = {"ok": (0x4f, 0xb0, 0x6d), "warn": (0xf0, 0xa5, 0x30), "alert": (0xe5, 0x53, 0x4b),
           "fault": (0xe5, 0x53, 0x4b), "idle": (0x8c, 0x8c, 0x8c)}
SEV = {"idle": 0, "ok": 1, "warn": 2, "fault": 3, "alert": 3}


def rig_status(d: dict, beat_ts: float, now: float) -> dict:
    """One rig from /state.json: name, look (idle/ok/warn/alert, or fault for an armed rig that
    can't be seen), figure (total RMS, or frames for a tracker) and what it's doing."""
    s = d.get("state") or {}
    armed = bool(s.get("armed"))
    stale = not s or now - (s.get("ts") or 0) > 30 or now - beat_ts > 30
    level = s.get("level") or "idle"
    look = ("fault" if armed else "idle") if stale else (level if level in ("ok", "warn", "alert") else "idle")
    figure = None
    tr = s.get("tracker") or {}
    if not stale and s.get("kind") == "tracker" and tr.get("frame") is not None and tr.get("total"):
        figure = f"frame {tr['frame']}/{tr['total']}"
    elif not stale and (s.get("screen") or {}).get("total") is not None:
        figure = f"{s['screen']['total']:.2f}″"
    state = s.get("state") or ""
    if not s:
        text = "Waiting for data"
    elif stale:
        text = "No data"
    elif level in ("warn", "alert") and s.get("reason_text"):
        text = s["reason_text"]
    elif s.get("link") == "asleep":
        text = "Daytime: back at dusk"
    elif s.get("link") == "down":
        text = "Rig offline"
    elif state == "busy" and s.get("task"):
        text = s["task"]
    elif not armed and s.get("ended"):
        text = "Finished" if s["ended"] == "plan" else "Finished at dawn"
    else:
        text = STATE_LABEL.get(state, state.capitalize())
    name = s.get("name") or d.get("name") or d.get("id", "?")
    line = f"{name} · {text}" + (f" · {figure}" if figure else "")
    return {"id": d.get("id", "?"), "name": name, "look": look, "line": line}


def badge_icon(base, look: str):
    """The tray icon with a dot in the corner for the worst rig: green, amber, red; a red ring when
    an armed rig can't be seen. No dot while every rig is idle."""
    from PIL import ImageDraw
    img = base.convert("RGBA").copy()
    if look == "idle":
        return img
    w, h = img.size
    r = int(w * 0.24)
    box = (w - 2 * r - 1, h - 2 * r - 1, w - 1, h - 1)
    dr = ImageDraw.Draw(img)
    c = COLOURS[look]
    if look == "fault":
        dr.ellipse(box, fill=(20, 20, 20, 255), outline=c + (255,), width=max(2, r // 3))
    else:
        dr.ellipse(box, fill=c + (255,), outline=(20, 20, 20, 255), width=max(1, r // 6))
    return img


# --- the model ---------------------------------------------------------------------------------

class Model:
    def __init__(self):
        self.running = False
        self.answering = False
        self.rigs = 0
        self.rig_list = []
        self.has_config = paths.CONFIG.exists()
        self.port = paths.web_port()
        self.phone = None

    @property
    def status_line(self) -> str:
        if not self.running:
            return "Monitor stopped"
        if not self.answering:
            return "Starting…" if self.port else "Running (no web page in the settings)"
        if not self.has_config:
            return "Not set up yet: open the setup page"
        return f"Running: {self.rigs} rig{'s' if self.rigs != 1 else ''}"

    def refresh(self):
        self.has_config = paths.CONFIG.exists()
        self.port = paths.web_port()
        self.running = task.status() == "Running"
        ip = paths.local_address()
        self.phone = f"http://{ip}:{self.port}" if (ip and self.port and self.has_config) else None
        self.answering = False
        if self.running and self.port:
            path = "/state.json" if self.has_config else "/setup/api/state"
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}", timeout=3) as r:
                    self.answering = r.status == 200
                    if self.has_config:
                        j = json.load(r)
                        beat = (j.get("heartbeat") or {}).get("ts") or 0
                        self.rig_list = [rig_status(d, beat, time.time()) for d in j.get("rigs", [])]
                        self.rigs = len(self.rig_list)
            except Exception:
                pass
        if not self.answering:
            self.rig_list = []

    @property
    def worst(self) -> str:
        return max((r["look"] for r in self.rig_list), key=lambda l: SEV[l], default="idle")

    @property
    def tooltip(self) -> str:
        """Hover text: one line per rig (Windows cuts tooltips at 127 characters)."""
        if not self.rig_list:
            return "Astro Rig Monitor: " + self.status_line
        return "\n".join(r["line"] for r in self.rig_list)[:127]


# --- actions ------------------------------------------------------------------------------------

class Actions:
    def __init__(self, model: Model):
        self.m = model

    def open_page(self, path="/"):
        if not self.m.port:
            message("There's no web page", "The settings have no [web] section, so there's no page to open.")
            return
        url = f"http://localhost:{self.m.port}{path}"
        if path.startswith("/setup"):
            open_app_window(url)                 # setup in a window of its own, not a browser tab
        else:
            webbrowser.open(url)

    def open_setup(self):
        self.open_page("/setup")

    def show_phone(self):
        """A page with a QR code for the phone's camera, and the address to type."""
        address = self.m.phone
        if not address:
            message("Open on your phone", "This PC doesn't seem to be on a home network right now.")
            return
        import qrcode
        import qrcode.image.svg
        svg = qrcode.make(address, image_factory=qrcode.image.svg.SvgPathImage, box_size=12, border=2).to_string().decode()
        page = paths.DATA / "phone.html"
        page.write_text(f"""<!doctype html><meta charset="utf-8"><title>Open on your phone</title>
<style>body{{font:16px system-ui,sans-serif;background:#0f1216;color:#e6e9ee;text-align:center;padding:30px}}
.qr{{background:#fff;display:inline-block;padding:12px;border-radius:10px}}.qr svg{{width:260px;height:260px}}
code{{font-size:20px;background:#1d2229;padding:4px 10px;border-radius:6px}}p{{color:#a9b2bf;max-width:520px;margin:16px auto}}</style>
<h1>Open the monitor on your phone</h1>
<div class="qr">{svg}</div>
<p>Point your phone's camera at the code and tap the link, or type this address into its browser:</p>
<p><code>{address}</code></p>
<p>Your phone must be on the same WiFi as this PC. To keep it handy, add the page to your Home Screen
(iPhone: Share → Add to Home Screen; Android: ⋮ → Add to Home screen).</p>""", encoding="utf-8")
        webbrowser.open(page.as_uri())

    def test_notify(self):
        def run():
            p = subprocess.run([str(paths.PYTHON), *paths.PY_FLAGS, "-m", "arm", "test-notify", "--config", str(paths.CONFIG)],
                               cwd=str(paths.DATA), capture_output=True, text=True, creationflags=CREATE_NO_WINDOW)
            tail = "\n".join((p.stdout + p.stderr).strip().splitlines()[-4:])
            message("Test notification sent" if p.returncode == 0 else "The test didn't send", tail or " ")
        threading.Thread(target=run, daemon=True).start()

    def edit_config(self):
        subprocess.Popen(["notepad.exe", str(paths.CONFIG)])
        message("After saving your changes", "Choose More → Restart Monitor so the monitor uses them.")

    def import_config(self):
        import tkinter
        from tkinter import filedialog
        root = tkinter.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        src = filedialog.askopenfilename(title="Choose a config.toml from an earlier install",
                                         filetypes=[("Settings", "*.toml"), ("All files", "*.*")])
        root.destroy()
        if not src:
            return
        try:
            from arm.config import load
            load(src)
        except Exception as e:
            message("That file has a problem", str(e))
            return
        paths.DATA.mkdir(parents=True, exist_ok=True)
        if paths.CONFIG.exists():
            shutil.copy2(paths.CONFIG, paths.DATA / time.strftime("config.toml.bak-%Y%m%d-%H%M%S"))
        shutil.copy2(src, paths.CONFIG)
        self.restart()
        message("Settings imported", "The monitor is restarting with them. The old settings, if any, were kept as a backup.")

    def show_log(self):
        log = paths.DATA / "arm.log"
        os.startfile(str(log if log.exists() else paths.CONSOLE))

    def open_data(self):
        paths.DATA.mkdir(parents=True, exist_ok=True)
        os.startfile(str(paths.DATA))

    def restart(self):
        task.stop()
        time.sleep(1)
        task.start()

    def set_running(self, on: bool):
        if on:
            task.install()
        else:
            task.disable()

    def check_updates(self):
        def run():
            try:
                req = urllib.request.Request(paths.RELEASES_API, headers={"Accept": "application/vnd.github+json"})
                with urllib.request.urlopen(req, timeout=15) as r:
                    tags = [x["tag_name"] for x in json.load(r) if x["tag_name"].startswith("win-v")]
            except Exception as e:
                message("Couldn't check for updates", str(e))
                return
            if not tags:
                if message("No Windows releases found", "Open the releases page?", yes_no=True):
                    webbrowser.open(paths.RELEASES)
                return
            newest = max(tags, key=lambda t: version_tuple(t[5:]))
            if version_tuple(newest[5:]) > version_tuple(paths.version()):
                if message(f"Version {newest[5:]} is available", f"You have {paths.version()}. Open the download page?", yes_no=True):
                    webbrowser.open(f"{paths.RELEASES}/tag/{newest}")
            else:
                message("You're up to date", f"Astro Rig Monitor {paths.version()} is the newest Windows version.")
        threading.Thread(target=run, daemon=True).start()

    def startup_apps(self):
        os.startfile("ms-settings:startupapps")

    def about(self):
        try:
            import arm
            monitor = arm.__version__
        except Exception:
            monitor = "?"
        where = " from the Microsoft Store" if paths.STORE else ""
        message("Astro Rig Monitor", f"Version {paths.version()}{where} (monitor {monitor}, build {paths.build()}).\n\n"
                "Watches your guiding and tells you when it goes wrong. It never sends commands to your rigs.\n\n"
                f"Settings and logs: {paths.DATA}")


# --- the icon -------------------------------------------------------------------------------------

def build_menu(model: Model, act: Actions):
    import pystray
    from pystray import Menu, MenuItem as Item

    def do(fn, *a):
        return lambda icon, item: fn(*a)

    def rig_items():
        if not model.rig_list:
            return []
        return [Item(r["line"], do(act.open_page, "/#rig=" + urllib.parse.quote(r["id"]))) for r in model.rig_list] \
            + [Menu.SEPARATOR]

    return Menu(lambda: [
        Item(lambda _: model.status_line, None, enabled=False),
        Menu.SEPARATOR,
        *rig_items(),
        Item("Open in Browser on This PC", do(act.open_page), default=True, enabled=lambda _: model.has_config),
        Item("Open on Your Phone…", do(act.show_phone), enabled=lambda _: model.phone is not None),
        Menu.SEPARATOR,
        Item(lambda _: "Add Rigs or Change Settings…" if model.has_config else "Set Up…", do(act.open_setup)),
        Item("Send Test Notification", do(act.test_notify), enabled=lambda _: model.has_config),
        Item("More", Menu(
            Item("Edit Settings File…", do(act.edit_config), enabled=lambda _: model.has_config),
            Item("Import Settings File…", do(act.import_config)),
            Item("Show Log", do(act.show_log)),
            Item("Open Data Folder", do(act.open_data)),
            Item("Restart Monitor", do(act.restart), enabled=lambda _: model.running),
        )),
        Item("Run Monitor", lambda icon, item: act.set_running(not model.running), checked=lambda _: model.running),
        *([Item("Start at Login…", do(act.startup_apps))] if paths.STORE else
          [Item("Start This Icon at Login", lambda icon, item: set_at_login(not at_login()), checked=lambda _: at_login())]),
        Menu.SEPARATOR,
        *([] if paths.STORE else [Item("Check for Updates…", do(act.check_updates))]),
        Item("About Astro Rig Monitor", do(act.about)),
        Item("Quit Icon (the Monitor Keeps Running)", lambda icon, item: icon.stop()),
    ])


def bring_over_settings():
    """Store copy, first run: offer the download version's settings, recordings and reports."""
    old = paths.DOWNLOAD_DATA
    if paths.CONFIG.exists() or task.state().get("offered_settings") or not (old / "config.toml").exists():
        return
    task.save_state(offered_settings=True)
    if not message("Use your existing settings?",
                   "Astro Rig Monitor's download version has settings on this PC. Copy them, with its night "
                   "recordings and reports, into this Microsoft Store version?\n\nThe originals stay where they are.",
                   yes_no=True):
        return
    paths.DATA.mkdir(parents=True, exist_ok=True)
    for name in ("config.toml", "armed.json", "dew-boxes.json", "levels.json"):
        if (old / name).exists():
            shutil.copy2(old / name, paths.DATA / name)
    for name in ("nights", "reports"):
        if (old / name).is_dir():
            shutil.copytree(old / name, paths.DATA / name, dirs_exist_ok=True)


def download_version_installed() -> bool:
    return task.schtasks("/Query", "/TN", paths.TASK)[0] == 0


def offer_uninstall_download_version():
    """Store copy: two monitors on one PC would fight over the web page's port and the MQTT client,
    so offer to uninstall the download version (its uninstaller keeps its settings folder)."""
    if not download_version_installed() or task.state().get("offered_uninstall"):
        return
    task.save_state(offered_uninstall=True)
    if not message("Uninstall the download version?",
                   "Astro Rig Monitor's download version is also installed. Two monitors on one PC get in each "
                   "other's way, so uninstall it now? Its settings folder is kept.", yes_no=True):
        return
    uninstaller = paths.LOCAL / "Programs" / "Astro Rig Monitor" / "unins000.exe"
    task.schtasks("/End", "/TN", paths.TASK)
    # Through Explorer, so the uninstaller runs as itself rather than inside this app's package.
    if uninstaller.exists():
        subprocess.Popen(["explorer.exe", str(uninstaller)])
    else:
        os.startfile("ms-settings:appsfeatures")


def ensure_task() -> bool:
    """Install or update the scheduled task unless the monitor was deliberately turned off, and
    make sure it's running (an installer stops it to replace the files). True if it was
    (re)installed just now."""
    if task.state().get("off"):
        return False
    if task.installed() and not task.out_of_date():
        if task.status() != "Running":
            task.start()
        return False
    task.install()
    return True


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if "--uninstall" in argv:
        task.remove()
        set_at_login(False)
        return 0

    model = Model()
    act = Actions(model)
    if "--check" in argv:                     # tests: everything but the icon's message loop
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(errors="replace")   # a cp1252 console can't print ″
        menu = build_menu(model, act)
        model.refresh()
        print(model.status_line)
        for item in menu.items:
            print(" ", item.text)
        print("worst:", model.worst)
        return 0
    if not single_instance():
        act.open_page() if model.has_config else act.open_setup()
        return 0

    import pystray
    from PIL import Image
    fresh = False
    if paths.STORE:
        try:
            bring_over_settings()
            offer_uninstall_download_version()
        except Exception as e:
            message("Astro Rig Monitor", str(e))
    try:
        fresh = ensure_task() or (paths.STORE and not paths.CONFIG.exists())   # first run: open the setup page
    except Exception as e:
        message("Couldn't start the monitor", str(e))
    base = Image.open(paths.ICON)
    icon = pystray.Icon("Astro Rig Monitor", base, "Astro Rig Monitor", build_menu(model, act))

    def poll(icon):
        icon.visible = True
        opened = False
        shown = None
        while True:
            model.refresh()
            if paths.STORE and not model.running and not task.state().get("off"):
                task.start()                    # what Task Scheduler's restart-on-failure does for the download copy
            icon.title = model.tooltip
            if model.worst != shown:
                shown = model.worst
                icon.icon = badge_icon(base, shown)
            icon.update_menu()
            if fresh and not opened and not model.has_config and model.answering:
                act.open_setup()                # first run: straight to the setup page
                opened = True
            time.sleep(5)

    icon.run(setup=lambda i: threading.Thread(target=poll, args=(i,), daemon=True).start())
    return 0


if __name__ == "__main__":
    sys.exit(main())
