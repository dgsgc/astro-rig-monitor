"""Dew heater readings for a rig (optional `dew_url` in the rig's settings).

A dew controller on the rig serves its status as JSON over HTTP. The monitor reads it every
`dew_poll_s` (GET only, nothing is ever sent to the controller), records it with the rig's
night, shows it with the rig, and raises a WARN when the straps can't keep up: the air is
within `dew_spread_warn` °C of its dew point, a strap has been at its maximum for `dew_full_s`,
and the spread is still falling (lower than it was `dew_full_s` ago); straps at full power
holding the spread steady are doing their job. A dew controller that can't be reached is
shown as offline, never as a fault: it isn't needed for guiding, and some boxes have weak WiFi.

`dew_url = "auto"` (alone or in the list) finds the box on the network: Automatic Dew
Controller firmware 2.12 and later announces itself over Bonjour (_http._tcp with TXT adc=<fw>),
and the box whose name is the rig's id or name (with or without "adc-" or "dew-" in front)
is used. Needs the zeroconf package (in the Mac and Windows apps and the Docker image).

The JSON it reads (see docs/configuration.md, "Dew heaters"), every field optional:
    {"name": "...", "state": "OK", "t": 3.1, "rh": 88.0, "dp": 1.4, "spread": 1.7,
     "rssi": -64, "ch": [{"name": "Primary", "en": true, "duty": 100, "mode": "Auto", "max": 100}]}

Pure logic in DewWatch (takes `now`, for tests); DewReader is the polling thread.
"""

import json
import logging
import threading
import time
import urllib.request
from collections import deque
from typing import Dict, List, Optional

from .stats import r2

log = logging.getLogger("arm.dew")

AUTO = "auto"
FALL_C = 0.1                # the spread must be at least this much lower than dew_full_s ago
FIND_AGAIN_S = 600.0        # look for dew boxes on the network again this often


def _num(v) -> Optional[float]:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def dew_urls(setting) -> List[str]:
    """The rig's dew_url setting: one URL or a list tried in order (e.g. a .local name, then its IP)."""
    if not setting:
        return []
    urls = [setting] if isinstance(setting, str) else list(setting)
    for u in urls:
        if not isinstance(u, str) or not (u == AUTO or u.startswith(("http://", "https://"))):
            raise ValueError(f"dew_url must be http(s) URLs or \"auto\", got {u!r}")
    return urls


def _box_keys(name: str) -> set:
    n = (name or "").strip().lower()
    keys = {n}
    for prefix in ("adc-", "dew-", "adc_", "dew_"):
        if n.startswith(prefix):
            keys.add(n[len(prefix):])
    return {k for k in keys if k}


def match_box(boxes: Dict[str, str], rig_id: str, rig_name: str = "") -> Optional[str]:
    """The status URL of the box named after the rig (its id or name, "adc-"/"dew-" in front or not)."""
    want = {k for k in (rig_id.lower(), (rig_name or "").lower()) if k}
    for name, url in sorted(boxes.items()):
        if _box_keys(name) & want:
            return url
    return None


class DewFinder:
    """Automatic Dew Controller boxes on the network (Bonjour _http._tcp with TXT adc=...):
    box name (from its own /api/status) -> status URL. Shared by every rig; looked for at most
    every FIND_AGAIN_S, or sooner when asked to after a box stopped answering."""

    def __init__(self, browse=None):
        self.lock = threading.Lock()
        self.boxes: Dict[str, str] = {}
        self.at: Optional[float] = None
        self._browse = browse or browse_adc
        self._said_missing = False

    def find(self, now: float, again: bool = False) -> Dict[str, str]:
        with self.lock:
            if self.at is None or now - self.at >= FIND_AGAIN_S or (again and now - self.at >= 60):
                try:
                    self.boxes = self._browse()
                except ImportError:
                    if not self._said_missing:
                        log.warning("dew_url = \"auto\" needs the zeroconf package (pip install zeroconf)")
                        self._said_missing = True
                    self.boxes = {}
                except Exception as e:          # a network hiccup: keep what was found before
                    log.debug("dew box search: %s", e)
                self.at = now
            return dict(self.boxes)


def _get_json(url: str, timeout: float = 6) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "astro-rig-monitor"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        st = json.loads(r.read(200_000).decode("utf-8", errors="replace"))
    if not isinstance(st, dict):
        raise ValueError("not a JSON object")
    return st


def browse_adc(wait_s: float = 3.0) -> Dict[str, str]:
    """Look for dew boxes over Bonjour for wait_s, then ask each its name. Read-only."""
    from zeroconf import ServiceBrowser, ServiceListener, Zeroconf
    kind = "_http._tcp.local."
    found: List[str] = []

    class Listener(ServiceListener):
        def add_service(self, zc, type_, name):
            found.append(name)

        def update_service(self, zc, type_, name):
            pass

        def remove_service(self, zc, type_, name):
            pass

    zc = Zeroconf()
    try:
        ServiceBrowser(zc, kind, Listener())
        time.sleep(wait_s)
        urls = []
        for name in list(dict.fromkeys(found)):
            info = zc.get_service_info(kind, name, timeout=2000)
            if not info or b"adc" not in (info.properties or {}):
                continue
            addrs = [a for a in info.parsed_addresses() if ":" not in a]     # IPv4
            if addrs:
                port = "" if info.port in (80, None) else f":{info.port}"
                urls.append(f"http://{addrs[0]}{port}/api/status")
    finally:
        zc.close()
    boxes = {}
    for url in urls:
        try:
            name = str(_get_json(url).get("name") or "").strip()
        except (OSError, ValueError):
            continue
        if name:
            boxes[name] = url
    if boxes:
        log.info("dew boxes on the network: %s", ", ".join(f"{n} ({u.split('/')[2]})" for n, u in sorted(boxes.items())))
    return boxes


FINDER = DewFinder()


def parse_status(st: dict) -> dict:
    """The parts of a dew controller's status the monitor keeps."""
    chans = []
    for c in st.get("ch") or []:
        if not isinstance(c, dict):
            continue
        duty, cap = _num(c.get("duty")), _num(c.get("max"))
        chans.append({
            "name": str(c.get("name") or f"CH{len(chans) + 1}")[:16],
            "en": c.get("en") is not False,
            "duty": None if duty is None else round(duty),
            "max": 100 if cap is None else round(cap),
            "mode": str(c.get("mode") or "")[:10] or None,
        })
    return {
        "state": str(st.get("state") or "")[:10] or None,
        "t": r2(_num(st.get("t"))), "rh": r2(_num(st.get("rh"))),
        "dp": r2(_num(st.get("dp"))), "spread": r2(_num(st.get("spread"))),
        "rssi": _num(st.get("rssi")),
        "ch": chans,
    }


class DewWatch:
    def __init__(self, settings, now: float):
        self.s = settings
        self.reading: Optional[dict] = None
        self.read_at: Optional[float] = None
        self.online = False
        self.full_since: Optional[float] = None   # straps at max with spread below the warn level since
        self.warned = False                       # the WARN is on (it stays on while the straps strain)
        self.spreads: deque = deque()             # (time, spread) over the last dew_full_s and a bit

    def _fresh_s(self) -> float:
        return max(3 * self.s.dew_poll_s, 180.0)

    def update(self, reading: Optional[dict], now: float):
        """A new reading, or None when the controller couldn't be reached."""
        if reading is None:
            self.online = False
            return
        self.reading, self.read_at, self.online = reading, now, True
        spread = reading.get("spread")
        if spread is not None:
            self.spreads.append((now, spread))
        while self.spreads and now - self.spreads[0][0] > self.s.dew_full_s + 3 * self.s.dew_poll_s:
            self.spreads.popleft()
        if self._straining(reading):
            if self.full_since is None:
                self.full_since = now
            if not self.warned and now - self.full_since >= self.s.dew_full_s and self._falling(now):
                self.warned = True
        else:
            self.full_since = None
            self.warned = False

    def _falling(self, now: float) -> bool:
        """The spread is lower than it was dew_full_s ago (by FALL_C or more)."""
        then = [sp for t, sp in self.spreads if t <= now - self.s.dew_full_s]
        if not then or self.spreads[-1][0] != now:
            return False
        return self.spreads[-1][1] <= then[-1] - FALL_C

    def _straining(self, r: dict) -> bool:
        spread = r.get("spread")
        if spread is None or spread >= self.s.dew_spread_warn:
            return False
        return any(c["en"] and c["duty"] is not None and c["duty"] >= min(c["max"], 100) - 1
                   for c in r["ch"])

    def fresh(self, now: float) -> bool:
        return self.read_at is not None and now - self.read_at <= self._fresh_s()

    def warning(self, now: float) -> bool:
        """True once the straps have been at max for dew_full_s with the air near its dew point and the
        spread still falling, until the straps ease off or the spread recovers."""
        return self.fresh(now) and self.warned

    def payload(self, now: float) -> Optional[dict]:
        if self.reading is None:
            return {"online": False, "age": None}
        r = self.reading
        on = [c for c in r["ch"] if c["en"] and c["duty"] is not None]
        return {
            "online": self.online and self.fresh(now),
            "age": round(now - self.read_at),
            "state": r["state"], "t": r["t"], "rh": r["rh"], "dp": r["dp"], "spread": r["spread"],
            "duty": max((c["duty"] for c in on), default=None),
            "ch": [{"name": c["name"], "duty": c["duty"], "mode": c["mode"]} for c in on],
            "warn": self.warning(now),
            "spread_warn": self.s.dew_spread_warn,
        }


class DewReader(threading.Thread):
    """Polls the dew controller. GET only: nothing is ever sent to it."""

    def __init__(self, monitor, stop: threading.Event, recorder=None, finder=None):
        super().__init__(name=f"dew-{monitor.s.id}", daemon=True)
        self.m = monitor
        self.stop = stop
        self.rec = recorder
        self.urls = dew_urls(monitor.s.dew_url)
        self.finder = finder or FINDER
        self._found = None
        self._was_online = None

    def _resolve(self, url: str, failed: bool) -> Optional[str]:
        if url != AUTO:
            return url
        boxes = self.finder.find(time.time(), again=failed)
        got = match_box(boxes, self.m.s.id, self.m.s.name)
        if got != self._found:
            if got:
                log.info("[%s] dew box found on the network: %s", self.m.s.id, got)
            self._found = got
        return got

    def _fetch(self) -> Optional[dict]:
        failed = self._was_online is False
        for i, entry in enumerate(self.urls):
            url = self._resolve(entry, failed)
            if not url:
                continue
            try:
                st = _get_json(url)
                if i:                      # the one that answered goes first next time
                    self.urls.insert(0, self.urls.pop(i))
                return st
            except (OSError, ValueError) as e:
                log.debug("[%s] dew %s: %s", self.m.s.id, url, e)
                failed = True
        return None

    def run(self):
        while not self.stop.is_set():
            st = self._fetch()
            now = time.time()
            reading = parse_status(st) if st is not None else None
            self.m.set_dew(reading, now)
            online = reading is not None
            if online != self._was_online:
                log.info("[%s] dew controller %s", self.m.s.id, "reachable" if online else "not reachable")
            if self.rec and (online or self._was_online):
                self.rec.dew(self.m.s.id, reading, now)   # None marks the start of a gap
            self._was_online = online
            self.stop.wait(self.m.s.dew_poll_s)
