"""Read-only web page: live status of every rig, the detail view and the night reports.

The bridge serves it itself (Python's standard library, no extra packages):
  /             the page (bridge/web_static/index.html)
  /events       Server-Sent Events: the same messages the bridge publishes over MQTT
  /state.json   one snapshot of the latest messages, for displays that would rather poll
  /sky/<rig>.jpg  the latest all-sky image for a rig (small, as sent to the display)
  /sky/large/<rig>.jpg  the same image, large
  /sub/<rig>.jpg  a preview of the rig's last light frame (N.I.N.A. rigs with nina_url)
  /progress.json  light frames captured per ASIAIR plan target, from the night recordings (arm/progress.py)
  /api/ios/register  the iPhone app hands over its push tokens (arm/live.py; only with [ios])
  /api/dew/link  which rig a dew box found on the network is on (arm/dewboxes.py)
  /api/relay    which ASIAIRs other tools can reach through this computer, and on which ports (arm/asiair_relay.py)
  /setup        the setup page (arm/setup_web.py): only from this computer unless setup_from_lan

Apart from the setup page, nothing here can change anything: there are no commands, so a tap on
a phone can't disarm a rig. The setup page writes the settings file and nothing else. Keep it on the LAN or Tailscale; don't forward a port to it from the internet.
"""

import json
import logging
import os
import queue
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Dict, Optional, Tuple

from . import __version__
from .morning import NAME as REPORT_NAME, night_label, report_files
from .progress import captured

log = logging.getLogger(__name__)

STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web_static")
PING_S = 15             # keeps proxies and phones from dropping a quiet stream
CLIENT_QUEUE = 500      # messages a slow browser may fall behind before it's dropped
MAX_CLIENTS = 20
KINDS_KEPT = ("state", "trend", "history", "sky_info")   # latest of each is sent to new browsers


class WebHub:
    """Collects what the bridge publishes and fans it out to browsers."""

    def __init__(self, rigs: Dict[str, str]):
        self.rigs = rigs                                 # id -> name, in screen order
        self.lock = threading.Lock()
        self.latest: Dict[Tuple[str, str], dict] = {}    # (rig, kind) -> payload
        self.sky: Dict[str, Tuple[bytes, float]] = {}    # rig -> (jpeg, when received)
        self.sky_large: Dict[str, bytes] = {}            # rig -> large jpeg
        self.subs: Dict[str, Tuple[bytes, float]] = {}   # rig -> (last sub's jpeg, frame time)
        self.heartbeat: Optional[dict] = None
        self.dew_boxes: Optional[dict] = None            # dew boxes on the network (arm/dewboxes.py)
        self.levels: Optional[dict] = None               # alert levels and suggestions (arm/levels.py)
        self.clients = set()

    # Same call as MqttOut.publish, so the hub can sit beside it (see Tee).
    def publish(self, topic: str, payload, retain: bool = False, qos: int = 0):
        parts = topic.split("/")
        if parts[0] == "bridge" and parts[-1] == "heartbeat":
            with self.lock:
                self.heartbeat = payload
            self._send({"t": "heartbeat", "d": payload})
            return
        if len(parts) != 3 or parts[0] != "rig" or parts[1] not in self.rigs:
            return
        rid, kind = parts[1], parts[2]
        if kind == "sky":
            with self.lock:
                self.sky[rid] = (payload, time.time())
            self._send({"t": "sky", "rig": rid, "at": round(time.time())})
            return
        if isinstance(payload, (str, bytes)):
            return
        if kind in KINDS_KEPT:
            with self.lock:
                self.latest[(rid, kind)] = payload
        self._send({"t": kind, "rig": rid, "d": payload})

    def set_dew_boxes(self, listing: dict):
        with self.lock:
            self.dew_boxes = listing
        self._send({"t": "dew_boxes", "d": listing})

    def set_levels(self, listing: dict):
        with self.lock:
            self.levels = listing
        self._send({"t": "levels", "d": listing})

    def hello(self) -> list:
        """Everything a new browser needs to draw the page straight away."""
        with self.lock:
            msgs = [{"t": "hello", "version": __version__,
                     "rigs": [{"id": k, "name": v} for k, v in self.rigs.items()]}]
            if self.heartbeat:
                msgs.append({"t": "heartbeat", "d": self.heartbeat})
            if self.dew_boxes:
                msgs.append({"t": "dew_boxes", "d": self.dew_boxes})
            if self.levels:
                msgs.append({"t": "levels", "d": self.levels})
            for (rid, kind), d in self.latest.items():
                msgs.append({"t": kind, "rig": rid, "d": d})
            for rid, (_, at) in self.sky.items():
                msgs.append({"t": "sky", "rig": rid, "at": round(at)})
            for rid, (_, at) in self.subs.items():
                msgs.append({"t": "sub", "rig": rid, "at": round(at)})
        return msgs

    def snapshot(self) -> dict:
        """The latest of everything as one JSON object (GET /state.json)."""
        with self.lock:
            rigs = []
            for rid, name in self.rigs.items():
                r = {"id": rid, "name": name}
                for kind in KINDS_KEPT:
                    r[kind] = self.latest.get((rid, kind))
                got = self.sky.get(rid)
                r["sky_at"] = round(got[1]) if got else None
                sub = self.subs.get(rid)
                r["sub_at"] = round(sub[1]) if sub else None
                rigs.append(r)
            return {"v": 1, "version": __version__, "ts": round(time.time()),
                    "heartbeat": self.heartbeat, "rigs": rigs}

    def set_sub(self, rid: str, image: bytes, at: float):
        """A preview of the rig's last light frame, taken at `at`."""
        if rid not in self.rigs:
            return
        with self.lock:
            self.subs[rid] = (image, at)
        self._send({"t": "sub", "rig": rid, "at": round(at)})

    def sub_image(self, rid: str) -> Optional[bytes]:
        with self.lock:
            got = self.subs.get(rid)
        return got[0] if got else None

    def sky_image(self, rid: str) -> Optional[bytes]:
        with self.lock:
            got = self.sky.get(rid)
        return got[0] if got else None

    def set_sky_large(self, rid: str, image: bytes):
        with self.lock:
            self.sky_large[rid] = image

    def sky_large_image(self, rid: str) -> Optional[bytes]:
        """The large image, or the small one until there is a large one."""
        with self.lock:
            image = self.sky_large.get(rid)
        return image or self.sky_image(rid)

    def add_client(self) -> Optional[queue.Queue]:
        with self.lock:
            if len(self.clients) >= MAX_CLIENTS:
                return None
            q = queue.Queue(CLIENT_QUEUE)
            self.clients.add(q)
            return q

    def remove_client(self, q: queue.Queue):
        with self.lock:
            self.clients.discard(q)

    def _send(self, msg: dict):
        line = json.dumps(msg, separators=(",", ":"))
        with self.lock:
            clients = list(self.clients)
        for q in clients:
            try:
                q.put_nowait(line)
            except queue.Full:          # stuck browser: drop it; it reconnects and gets hello again
                self.remove_client(q)


class Tee:
    """Sends every message to the main output (MQTT, dry-run printer or nothing) and to extra
    listeners: the web hub and the notifier. A failing listener never stops the others."""

    def __init__(self, out, *extras):
        self.out, self.extras = out, list(extras)

    def publish(self, topic: str, payload, retain: bool = False, qos: int = 0):
        self.out.publish(topic, payload, retain=retain, qos=qos)
        for x in self.extras:
            try:
                x.publish(topic, payload, retain=retain, qos=qos)
            except Exception:
                log.exception("%s publish failed", type(x).__name__)

    @property
    def resend_all(self):
        return self.out.resend_all

    @resend_all.setter
    def resend_all(self, value):
        self.out.resend_all = value

    @property
    def connected(self):
        return self.out.connected

    def close(self):
        for x in self.extras:
            if hasattr(x, "close"):
                x.close()
        self.out.close()


def _private(ip: str) -> bool:
    """LAN, this computer or Tailscale (100.64.0.0/10)."""
    import ipaddress
    try:
        a = ipaddress.ip_address(ip.split("%")[0])
    except ValueError:
        return False
    if getattr(a, "ipv4_mapped", None):
        a = a.ipv4_mapped
    return a.is_private or a.is_loopback or a in ipaddress.ip_network("100.64.0.0/10")


def _handler(hub: WebHub, stop: threading.Event, reports_dir: Optional[str], allow_origin: str = "",
             setup=None, setup_only: bool = False, progress_dirs=(), ios=None, command=None, relays=None,
             planner=(), dew=None, levels=None, rigs=()):
    class Handler(BaseHTTPRequestHandler):
        server_version = f"astro-rig-monitor/{__version__}"
        # First run: one request per connection, so a browser can't keep talking to this
        # setup-only server after the monitor proper has taken over the port.
        protocol_version = "HTTP/1.0" if setup_only else "HTTP/1.1"

        def log_message(self, fmt, *args):      # keep the bridge log quiet
            log.debug("web %s %s", self.address_string(), fmt % args)

        def _body(self, code: int, ctype: str, body: bytes, cache: str = "no-cache", cors: bool = True):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", cache)
            self.send_header("X-Content-Type-Options", "nosniff")
            if cors:
                self._cors()
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _cors(self):
            if allow_origin:        # off by default: only pages this server serves can read the data
                self.send_header("Access-Control-Allow-Origin", allow_origin)

        def do_HEAD(self):
            self.do_GET()

        def do_POST(self):
            path, _, query = self.path.partition("?")
            if setup and setup.handle(self, "POST", path, query):
                return
            if path == "/api/ios/register" and ios is not None:
                return self._ios_register()
            if path.startswith("/api/rig/") and command is not None:
                return self._rig_command(path)
            if path == "/api/dew/link" and dew is not None:
                return self._dew_link()
            if path == "/api/levels" and levels is not None:
                return self._levels()
            self.close_connection = True        # the body wasn't read: don't reuse the connection
            self._body(404, "text/plain", b"not found")

        def do_GET(self):
            path, _, query = self.path.partition("?")
            if setup and setup.handle(self, "GET", path, query):
                return
            if path == "/api/suite":
                return self._suite()
            if setup_only:          # first run: nothing to show until the settings are saved
                if path in ("/", "/index.html"):
                    self.send_response(302)
                    self.send_header("Location", "/setup")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                if path not in ("/icon.svg", "/icon-180.png", "/manifest.webmanifest"):
                    return self._body(404, "text/plain", b"not set up yet: open /setup")
            if path in ("/", "/index.html"):
                return self._static("index.html", "text/html; charset=utf-8")
            if path == "/manifest.webmanifest":
                return self._static("manifest.webmanifest", "application/manifest+json")
            if path == "/icon.svg":
                return self._static("icon.svg", "image/svg+xml", cache="max-age=86400")
            if path == "/icon-180.png":          # the iPhone's Add to Home Screen (it ignores SVG)
                return self._static("icon-180.png", "image/png", cache="max-age=86400")
            if path == "/events":
                return self._events()
            if path == "/state.json":
                return self._body(200, "application/json", json.dumps(hub.snapshot()).encode())
            if path == "/api/relay":
                # Which ASIAIRs other tools can reach through this computer (arm/asiair_relay.py), for tools
                # that find the monitor by Bonjour. Home network only, like the relay itself.
                from .asiair_relay import allowed
                if not allowed(self.client_address[0]):
                    return self._body(403, "text/plain", b"home network only")
                return self._body(200, "application/json", json.dumps(relays.listing() if relays else []).encode())
            if path == "/api/exposures":
                return self._exposures(query)
            if path == "/progress.json":
                body = dict(captured(progress_dirs, hub.rigs), rigs=list(planner))
                return self._body(200, "application/json", json.dumps(body).encode())
            if path == "/reports.json":
                items = [dict(r, label=night_label(r["night"])) for r in report_files(reports_dir)] if reports_dir else []
                return self._body(200, "application/json", json.dumps(items[:14]).encode())
            if path.startswith("/reports/") and reports_dir:
                name = path[len("/reports/"):]
                m = REPORT_NAME.match(name)
                if m:
                    try:
                        with open(os.path.join(reports_dir, name), "rb") as f:
                            return self._body(200, "text/html; charset=utf-8", f.read())
                    except OSError:
                        pass
                return self._body(404, "text/plain", b"no such report")
            if path.startswith("/sky/") and path.endswith(".jpg"):
                rid = path[5:-4]
                large = rid.startswith("large/")
                image = hub.sky_large_image(rid[6:]) if large else hub.sky_image(rid)
                if image is None:
                    return self._body(404, "text/plain", b"no image")
                return self._body(200, "image/jpeg", image)
            if path.startswith("/sub/") and path.endswith(".jpg"):
                image = hub.sub_image(path[5:-4])
                if image is None:
                    return self._body(404, "text/plain", b"no image")
                return self._body(200, "image/jpeg", image)
            self._body(404, "text/plain", b"not found")

        def _suite(self):
            """What this app is and which ASIAIRs it watches, for Astro Session Downloader (arm/suite.py). Home
            network only, and never readable by other web pages, whatever allow_origin says."""
            from .asiair_relay import allowed
            from .suite import about, asked_by_home_name
            if not allowed(self.client_address[0]) or not asked_by_home_name(self.headers.get("Host", "")):
                return self._body(403, "text/plain", b"home network only", cors=False)
            self._body(200, "application/json", json.dumps(about(rigs, not setup_only)).encode(), cors=False)

        def _exposures(self, query: str):
            """The guiding during each picture (arm/exposures.py), from the night recordings."""
            from urllib.parse import parse_qs
            from .exposures import find_rig, parse_since, rows
            from .suite import resolve
            if not _private(self.client_address[0]):
                return self._body(403, "text/plain", b"only from the LAN or Tailscale")
            q = {k: v[-1] for k, v in parse_qs(query).items()}
            try:
                since = parse_since(q.get("since"), time.time())
            except (ValueError, OverflowError):
                return self._body(400, "application/json", b'{"error":"since must be a time like 2026-12-24T18:00:00Z"}')
            rig = find_rig(rigs, q.get("rig", ""), resolve)
            if rig is None:
                return self._body(404, "application/json", b'{"error":"no such rig"}')
            self._body(200, "application/json", json.dumps(rows(progress_dirs, rig, since)).encode())

        def _ios_register(self):
            if not _private(self.client_address[0]):
                return self._body(403, "text/plain", b"only from the LAN or Tailscale")
            try:
                n = int(self.headers.get("Content-Length") or 0)
                if not 0 < n <= 8192:
                    raise ValueError("bad length")
                reply = ios.register(json.loads(self.rfile.read(n)))
                self._body(200, "application/json", json.dumps(reply).encode())
            except (ValueError, TypeError, AttributeError) as e:
                self._body(400, "application/json", json.dumps({"ok": False, "error": str(e)}).encode())

        def _rig_command(self, path: str):
            """Arm or disarm a rig's alerts (POST /api/rig/<id>/arm|disarm). Only the monitor's alerting
            changes; nothing goes to the rig. LAN or Tailscale only, and JSON only, so another web site
            can't do it with a plain form in someone's browser."""
            self.close_connection = True
            parts = path.split("/")
            if not _private(self.client_address[0]):
                return self._body(403, "text/plain", b"only from the LAN or Tailscale")
            if (self.headers.get("Content-Type") or "").split(";")[0].strip() != "application/json":
                return self._body(415, "text/plain", b"send JSON")
            if len(parts) != 5 or parts[4] not in ("arm", "disarm"):
                return self._body(404, "text/plain", b"not found")
            ok = command(parts[3], parts[4])
            if ok is None:
                return self._body(404, "application/json", b'{"ok":false,"error":"no such rig"}')
            log.info("[%s] %s from the web page or app at %s", parts[3], parts[4], self.client_address[0])
            self._body(200, "application/json", json.dumps({"ok": bool(ok)}).encode())

        def _dew_link(self):
            """Which rig a dew box is on: {"box": key, "rig": rig id, null for none, "" to go by its name}.
            Kept by the monitor; nothing goes to the box. Same rules as Arm."""
            self.close_connection = True
            if not _private(self.client_address[0]):
                return self._body(403, "text/plain", b"only from the LAN or Tailscale")
            if (self.headers.get("Content-Type") or "").split(";")[0].strip() != "application/json":
                return self._body(415, "text/plain", b"send JSON")
            try:
                n = int(self.headers.get("Content-Length") or 0)
                if not 0 < n <= 2048:
                    raise ValueError("bad length")
                d = json.loads(self.rfile.read(n))
                box, rig = d["box"], d["rig"]
                if not isinstance(box, str) or not (rig is None or isinstance(rig, str)):
                    raise ValueError("bad request")
            except (ValueError, TypeError, KeyError):
                return self._body(400, "application/json", b'{"ok":false,"error":"bad request"}')
            ok = dew.pick(box, rig)
            self._body(200 if ok else 404, "application/json", json.dumps({"ok": ok}).encode())

        def _levels(self):
            """A choice about a rig's alert levels (arm/levels.py, command). Only the monitor's alerting changes;
            nothing goes to the rig. Same rules as Arm."""
            self.close_connection = True
            if not _private(self.client_address[0]):
                return self._body(403, "text/plain", b"only from the LAN or Tailscale")
            if (self.headers.get("Content-Type") or "").split(";")[0].strip() != "application/json":
                return self._body(415, "text/plain", b"send JSON")
            try:
                n = int(self.headers.get("Content-Length") or 0)
                if not 0 < n <= 2048:
                    raise ValueError("bad request")
                d = json.loads(self.rfile.read(n))
                if not isinstance(d, dict):
                    raise ValueError("bad request")
                levels.command(d)
            except json.JSONDecodeError:
                return self._body(400, "application/json", b'{"ok":false,"error":"bad request"}')
            except ValueError as e:
                return self._body(400, "application/json", json.dumps({"ok": False, "error": str(e)}).encode())
            self._body(200, "application/json", b'{"ok":true}')

        def _static(self, name: str, ctype: str, cache: str = "no-cache"):
            try:
                with open(os.path.join(STATIC, name), "rb") as f:
                    body = f.read()
            except OSError:
                return self._body(404, "text/plain", b"not found")
            self._body(200, ctype, body, cache)

        def _events(self):
            q = hub.add_client()
            if q is None:
                return self._body(503, "text/plain", b"too many viewers")
            try:
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("X-Accel-Buffering", "no")
                self._cors()
                self.end_headers()
                for msg in hub.hello():
                    self.wfile.write(f"data: {json.dumps(msg, separators=(',', ':'))}\n\n".encode())
                self.wfile.flush()
                while not stop.is_set():
                    try:
                        line = q.get(timeout=PING_S)
                        chunk = f"data: {line}\n\n"
                        while True:                     # send whatever else is waiting in one go
                            try:
                                chunk += f"data: {q.get_nowait()}\n\n"
                            except queue.Empty:
                                break
                    except queue.Empty:
                        chunk = ": ping\n\n"
                    if q not in hub.clients:            # dropped for falling behind
                        break
                    self.wfile.write(chunk.encode())
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, TimeoutError, OSError):
                pass
            finally:
                hub.remove_client(q)
            self.close_connection = True

    return Handler


class WebServer(threading.Thread):
    def __init__(self, hub: WebHub, host: str, port: int, stop: threading.Event, reports_dir: Optional[str] = None,
                 allow_origin: str = "", setup=None, setup_only: bool = False, progress_dirs=(), ios=None,
                 command=None, relays=None, planner=(), dew=None, levels=None, rigs=()):
        super().__init__(name="web", daemon=True)
        self.stop_event = stop
        self.httpd = ThreadingHTTPServer((host, port), _handler(hub, stop, reports_dir, allow_origin,
                                                                   setup, setup_only, tuple(progress_dirs), ios,
                                                                   command, relays, tuple(planner), dew, levels,
                                                                   tuple(rigs)))
        self.httpd.daemon_threads = True
        self.host, self.port = host, self.httpd.server_address[1]
        if setup is not None:
            setup.listen_port = self.port

    def run(self):
        log.info("web page on http://%s:%d/", self.host if self.host not in ("", "0.0.0.0") else "<this computer>",
                 self.port)
        self.httpd.serve_forever(poll_interval=0.5)

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()
