"""Run the bridge:  python -m arm --config config.toml  [--dry-run]"""

import argparse
import logging
import logging.handlers
import os
import signal
import socket
import sys
import threading
import time

from . import __version__
from .armstate import ArmSaver, arm_path, restore as restore_armed, save as save_armed
from .config import load
from .dew import DewReader
from .dewboxes import DewBoxes, Finder, boxes_path
from .levels import Levels, levels_path
from .nina import NinaReader
from .monitor import RigMonitor
from .morning import MorningReport
from .notify import Notifier
from .publish import MqttOut, NullOut, PrintOut, Scheduler
from .recorder import NightRecorder
from .setup_web import SetupService
from .sky import SkyFetcher
from .source import RigReader
from .asiair_relay import Relay, Running
from .progress import planner_rigs
from .tracker import TrackerMonitor, TrackerReader
from .web import Tee, WebHub, WebServer

log = logging.getLogger("arm")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["setup"]:
        from .setup import main as setup_main
        return setup_main(argv[1:])
    if argv[:1] == ["test-notify"]:
        return test_notify(argv[1:])
    ap = argparse.ArgumentParser(prog="python -m arm",
                                 description="Astro Rig Monitor (read-only to the rigs). "
                                             "Other commands: setup, test-notify.")
    ap.add_argument("--config", default="config.toml")
    ap.add_argument("--dry-run", action="store_true", help="print every message instead of publishing to MQTT")
    ap.add_argument("-v", "--verbose", action="store_true")
    ap.add_argument("--setup-port", type=int, default=8080,
                    help="first run (no config file yet): port for the setup page (default 8080)")
    ap.add_argument("--setup-from-lan", action="store_true",
                    help="first run: let other computers open the setup page (e.g. on a Raspberry Pi)")
    args = ap.parse_args(argv)

    if not os.path.exists(args.config):
        if not first_run_setup(args):
            return 1
    cfg = load(args.config)
    console = logging.StreamHandler()
    if cfg.log_file and not sys.stderr.isatty() and not os.environ.get("ARM_CONSOLE_LOG"):
        console.setLevel(logging.ERROR)     # running as a service: the log file has the rest
                                            # (ARM_CONSOLE_LOG: a container, whose console is its log)
    handlers = [console]
    if cfg.log_file:
        handlers.append(logging.handlers.RotatingFileHandler(cfg.log_file, maxBytes=2_000_000, backupCount=3))
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO, handlers=handlers,
                        format="%(asctime)s %(levelname)s %(message)s")
    # The SMB library (ASIAIR last-sub pictures) logs every request at INFO: thousands of lines a night
    # that pushed real messages out of the log. Keep only its warnings, unless --verbose.
    if not args.verbose:
        for name in ("smbprotocol", "smbclient", "spnego"):
            logging.getLogger(name).setLevel(logging.WARNING)
    log.info("Astro Rig Monitor %s starting, rigs: %s", __version__, ", ".join(r.id for r in cfg.rigs))

    now = time.time()
    monitors = {r.id: (TrackerMonitor if r.dialect == "tracker" else RigMonitor)(r, now) for r in cfg.rigs}
    levels = Levels(monitors, None if args.dry_run else levels_path(args.config))    # levels accepted on the web page
    armed_file = None if args.dry_run else arm_path(args.config)
    if armed_file:
        restore_armed(armed_file, monitors, now)      # rigs armed before a quick restart stay armed
    out_cls = PrintOut if args.dry_run else MqttOut if cfg.mqtt.enabled else NullOut
    out = out_cls(cfg.bridge_id, cfg.mqtt, monitors)
    listeners = []
    if cfg.notify.enabled:
        listeners.append(Notifier(cfg.notify))
        log.info("notifications: %s", " and ".join(
            n for n, u in (("ntfy", cfg.notify.ntfy_url), ("Discord", cfg.notify.discord_webhook)) if u))

    stop = threading.Event()
    restart = threading.Event()

    def saved():                    # the setup page wrote a new config: start again with it
        log.info("settings changed on the setup page: restarting")
        restart.set()
        stop.set()

    recorder = None
    rep = cfg.report
    if rep.enabled:
        recorder = NightRecorder(rep.nights_dir, rep.keep_days)
        MorningReport(cfg.rigs, rep.nights_dir, rep.reports_dir, rep.at, rep.keep_days, stop,
                      archive_dir=rep.archive_dir, levels=levels).start()
        log.info("night reports: recording to %s, report each morning after %s", rep.nights_dir, rep.at)
    live = None
    if cfg.ios.enabled:
        from .apns import Apns, RelayApns
        from .live import LiveActivities
        io = cfg.ios
        try:
            if io.key_file:
                apns, how = Apns(io.key_file, io.key_id, io.team_id, io.bundle_id), "own key"
            else:
                apns = RelayApns(io.relay)
                how = "push relay " + apns.url
            if io.key_file:
                apns.check()
            else:
                try:
                    apns.check()
                except ValueError as e:     # no internet yet (just after a boot): pushes try again each time
                    log.warning("%s; the Live Activity stays on and tries again with each push", e)
            live = LiveActivities(io, apns, {r.id: r.name or r.id for r in cfg.rigs}, stop)
            listeners.append(live)
            log.info("iPhone Live Activity: on, %s (%d phone(s) registered)", how, len(live.devices))
        except Exception as e:      # a bad key mustn't stop the alerting
            log.error("iPhone Live Activity not started: %s", e)
        if not cfg.web.enabled:
            log.warning("[ios] needs [web]: the iPhone app registers through the web page's server")
    boxes = DewBoxes(cfg.rigs, None if args.dry_run else boxes_path(args.config))
    relays = Running()          # ASIAIR relays that started (arm/asiair_relay.py), for GET /api/relay
    web = hub = None
    if cfg.web.enabled:
        hub = WebHub({r.id: r.name or r.id for r in cfg.rigs})
        try:
            web = WebServer(hub, cfg.web.host, cfg.web.port, stop, rep.reports_dir if rep.enabled else None,
                            allow_origin=cfg.web.allow_origin,
                            setup=SetupService(args.config, cfg.web.setup_from_lan, on_saved=saved),
                            progress_dirs=(rep.nights_dir, rep.archive_dir) if rep.enabled else (),
                            ios=live,
                            command=lambda rid, action: monitors[rid].command(action, time.time())
                            if rid in monitors else None,
                            relays=relays, planner=planner_rigs(cfg.rigs), dew=boxes, levels=levels,
                            rigs=cfg.rigs)
            web.start()
            boxes.attach(hub.set_dew_boxes)
            levels.attach(hub.set_levels)
            listeners.append(hub)
            if cfg.web.announce and cfg.web.host not in ("127.0.0.1", "localhost", "::1"):
                from .bonjour import Announcer
                relay_on = any(r.relay_port or r.relay_app_port for r in cfg.rigs)
                Announcer(web.port, stop, relay=relay_on).start()
        except OSError as e:        # port in use etc.: alerting matters more than the page
            log.error("web page not started: %s", e)
    if listeners:
        out = Tee(out, *listeners)
    if not (cfg.mqtt.enabled or cfg.web.enabled or cfg.notify.enabled or args.dry_run):
        log.warning("no [mqtt], [web] or [notify] in the config: nothing will show the alerts")
    for sig in ("SIGINT", "SIGTERM", "SIGBREAK"):    # SIGBREAK: Windows console / Task Scheduler
        if hasattr(signal, sig):
            signal.signal(getattr(signal, sig), lambda *_: stop.set())

    for m in monitors.values():
        if m.s.dew_url or m.s.dew_find:
            DewReader(m, stop, recorder, boxes=boxes).start()
        if m.s.nina_url:
            log.info("[%s] also reading N.I.N.A.'s Advanced API at %s (read-only)", m.s.id, m.s.nina_url)
            if m.s.ts_url:
                log.info("[%s] and Target Scheduler's API at %s (read-only)", m.s.id, m.s.ts_url)
            NinaReader(m, stop, on_sub=hub.set_sub if web else None, recorder=recorder).start()
        if m.s.share and web:
            from .asiair_share import ShareReader
            log.info("[%s] also reading the last sub from the ASIAIR's share %r (read-only)", m.s.id, m.s.share)
            ShareReader(m, stop, hub.set_sub).start()
        if m.s.dialect == "tracker":
            TrackerReader(m, stop, recorder).start()
            continue
        RigReader(m, stop, recorder).start()
        for listen, upstream, label in ((m.s.relay_port, m.s.port, "guiding"),
                                        (m.s.relay_app_port, m.s.app_port or 4700, "app")):
            if listen:
                try:
                    Relay(m.s.id, label, listen, m.s.host, upstream, stop, on_count=m.set_relay_count).start()
                    relays.add(m.s.id, m.s.host, upstream, listen)
                except OSError as e:     # port taken: monitoring matters more than the relay
                    log.error("[%s] relay on port %d not started: %s", m.s.id, listen, e)
        if m.s.app_port:
            log.info("[%s] also reading the ASIAIR app port %s (unofficial, read-only)", m.s.id, m.s.app_port)
            RigReader(m, stop, recorder, app=True).start()

    if boxes.open:
        Finder(boxes, stop).start()

    sky = {r.id: SkyFetcher(r.id, r.sky_image_url, r.sky_every_s, r.sky_stretch, stop,
                            on_web=hub.set_sky_large if web else None, name=r.sky_name)
           for r in cfg.rigs if r.sky_image_url}
    for f in sky.values():
        f.start()

    if armed_file:
        ArmSaver(armed_file, monitors, stop).start()
    sched = Scheduler(out, cfg.bridge_id, monitors, now, sky)
    try:
        while not stop.is_set():
            try:
                sched.step(time.time())
            except Exception:       # keep the bridge alive; a bug in one step shouldn't kill alerting
                log.exception("publish step failed")
            stop.wait(1.0)
    finally:
        log.info("shutting down")
        if armed_file:
            save_armed(armed_file, monitors, time.time())
        if live and live.thread:
            live.thread.join(5)         # it may have a finished Live Activity to end
        if web:
            web.close()
        if recorder:
            recorder.close()
        out.close()
    if restart.is_set():
        logging.shutdown()
        code = os.environ.get("ARM_RESTART_EXIT")      # run by a supervisor (the Windows app): it restarts us
        if code:
            sys.exit(int(code))
        os.execv(sys.executable, [sys.executable, "-m", "arm", *argv])


def first_run_setup(args) -> bool:
    """No config file yet: serve only the setup page until it's saved. True once it is."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    done, stop = threading.Event(), threading.Event()
    svc = SetupService(args.config, args.setup_from_lan, on_saved=done.set)
    host = "0.0.0.0" if args.setup_from_lan else "127.0.0.1"
    try:
        # macOS lets 127.0.0.1:port share a port that another program holds on all addresses
        # (say, a monitor that's already running), so check the whole port first.
        probe = socket.socket()
        try:
            probe.bind(("0.0.0.0", args.setup_port))
        finally:
            probe.close()
        web = WebServer(WebHub({}), host, args.setup_port, stop, setup=svc, setup_only=True)
    except OSError as e:
        print(f"No {args.config} yet, and the setup page couldn't start on port {args.setup_port}: {e}\n"
              f"Use --setup-port, or run:  python -m arm setup", flush=True)
        return False
    web.start()
    where = "http://<this computer's address>" if args.setup_from_lan else "http://localhost"
    print(f"No {args.config} yet. Open {where}:{web.port}/setup in a browser to set up the monitor.\n"
          f"(Or stop this and run:  python -m arm setup  to answer the questions here.)", flush=True)
    for sig in ("SIGINT", "SIGTERM", "SIGBREAK"):
        if hasattr(signal, sig):
            signal.signal(getattr(signal, sig), lambda *_: stop.set())
    while not (done.is_set() or stop.is_set()):
        stop.wait(0.5)
    web.close()
    if not done.is_set():
        return False
    print(f"Saved {args.config}. Starting the monitor.", flush=True)
    root = logging.getLogger()
    for h in list(root.handlers):   # main() sets logging up again from the new config
        root.removeHandler(h)
    return True


def test_notify(argv):
    ap = argparse.ArgumentParser(prog="python -m arm test-notify")
    ap.add_argument("--config", default="config.toml")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    cfg = load(args.config)
    if not cfg.notify.enabled:
        print("No [notify] section in", args.config)
        return 1
    try:
        Notifier(cfg.notify, start=False).test()
    except Exception as e:
        print("Failed:", e)
        return 1
    print("Sent. Check your phone or Discord channel.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
