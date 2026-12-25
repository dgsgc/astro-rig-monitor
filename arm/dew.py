"""Dew heater readings for a rig (optional `dew_url` in the rig's settings).

A dew controller on the rig serves its status as JSON over HTTP. The monitor reads it every
`dew_poll_s` (GET only, nothing is ever sent to the controller), records it with the rig's
night, shows it with the rig, and raises a WARN when the straps can't keep up: the air is
within `dew_spread_warn` °C of its dew point, a strap has been at its maximum for `dew_full_s`,
and the spread is still falling (lower than it was `dew_full_s` ago); straps at full power
holding the spread steady are doing their job. A dew controller that can't be reached is
shown as offline, never as a fault: it isn't needed for guiding, and some boxes have weak WiFi.

Without a `dew_url` (or with "auto" in it) the box is found on the network and linked to its rig
by arm/dewboxes.py.

The JSON it reads (see docs/configuration.md, "Dew heaters"), every field optional:
    {"name": "...", "state": "OK", "t": 3.1, "rh": 88.0, "dp": 1.4, "spread": 1.7,
     "rssi": -64, "ch": [{"name": "Primary", "en": true, "duty": 100, "mode": "Auto", "max": 100}]}

Pure logic in DewWatch (takes `now`, for tests); DewReader is the polling thread.
"""

import json
import logging
import math
import threading
import time
import urllib.request
from collections import deque
from typing import List, Optional

from .stats import r2

log = logging.getLogger("arm.dew")

AUTO = "auto"
FALL_C = 0.1                # the spread must be at least this much lower than dew_full_s ago


def _num(v) -> Optional[float]:
    """A plain number, or None. NaN and infinity too: they'd make the web page's messages invalid JSON."""
    if not isinstance(v, (int, float)) or isinstance(v, bool):
        return None
    try:
        v = float(v)
    except OverflowError:
        return None
    return v if math.isfinite(v) else None


def dew_urls(setting) -> List[str]:
    """The rig's dew_url setting: one URL or a list tried in order (e.g. a .local name, then its IP)."""
    if not setting:
        return []
    urls = [setting] if isinstance(setting, str) else list(setting)
    for u in urls:
        if not isinstance(u, str) or not (u == AUTO or u.startswith(("http://", "https://"))):
            raise ValueError(f"dew_url must be http(s) URLs or \"auto\", got {u!r}")
    return urls


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None                 # the redirect then raises HTTPError, an OSError


_direct = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect)


def get_found(url: str) -> dict:
    """The status of a box found on the network: that address only, wherever it tries to send us."""
    return get_json(url, opener=_direct.open)


def get_json(url: str, timeout: float = 6, opener=urllib.request.urlopen) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "astro-rig-monitor"})
    with opener(req, timeout=timeout) as r:
        st = json.loads(r.read(200_000).decode("utf-8", errors="replace"))
    if not isinstance(st, dict):
        raise ValueError("not a JSON object")
    return st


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
    """Polls the rig's dew controller: the one in its settings, or the one linked to it on the
    network (boxes, arm/dewboxes.py). GET only: nothing is ever sent to it."""

    def __init__(self, monitor, stop: threading.Event, recorder=None, boxes=None):
        super().__init__(name=f"dew-{monitor.s.id}", daemon=True)
        self.m = monitor
        self.stop = stop
        self.rec = recorder
        self.boxes = boxes
        self.urls = dew_urls(monitor.s.dew_url) or [AUTO]
        self.wake = threading.Event()        # set when the rig's link changes: read it straight away
        self._linked = None
        self._was_online = None
        if boxes is not None:
            boxes.listen(monitor.s.id, self.wake.set)

    def _fetch(self) -> Optional[dict]:
        rid = self.m.s.id
        for i, entry in enumerate(self.urls):
            box = None
            if entry == AUTO:
                box = self.boxes.box_for(rid) if self.boxes else None
                if not box:
                    continue
            try:
                st = get_found(box.url) if box else get_json(entry)
            except (OSError, ValueError) as e:
                log.debug("[%s] dew %s: %s", rid, box.url if box else entry, e)
                if box:
                    self.boxes.check(box)      # it may have a new address
                continue
            if box:
                if not box.same(st):           # another box has that address now
                    self.boxes.check(box)
                    continue
            else:
                if self.boxes:                 # this box is spoken for: never ask about it
                    self.boxes.claim(rid, st)
                if i:                          # the one that answered goes first next time
                    self.urls.insert(0, self.urls.pop(i))
            return st
        return None

    def _follow_link(self, now: float):
        """A rig with no dew_url shows dew only while a box is linked to it; a new box starts afresh."""
        if self.boxes is None or AUTO not in self.urls:
            return
        linked = self.boxes.link_of(self.m.s.id)
        if linked != self._linked:
            if self.rec and self._was_online:
                self.rec.dew(self.m.s.id, None, now)       # the old box's readings end here
            self._was_online = None
            self._linked = linked
            self.urls = dew_urls(self.m.s.dew_url) or [AUTO]
            self.m.link_dew(bool(linked or self.m.s.dew_url), now)

    def step(self):
        self._follow_link(time.time())
        if self.m.dew is None:
            return
        linked = self._linked
        st = self._fetch()
        now = time.time()
        if self.boxes is not None and AUTO in self.urls and self.boxes.link_of(self.m.s.id) != linked:
            self.wake.set()                    # changed while reading: that reading isn't this link's
            return
        reading = parse_status(st) if st is not None else None
        self.m.set_dew(reading, now)
        online = reading is not None
        if online != self._was_online:
            log.info("[%s] dew controller %s", self.m.s.id, "reachable" if online else "not reachable")
        if self.rec and (online or self._was_online):
            self.rec.dew(self.m.s.id, reading, now)   # None marks the start of a gap
        self._was_online = online

    def run(self):
        while not self.stop.is_set():
            self.wake.clear()
            try:
                self.step()
            except Exception:                  # odd data from a box mustn't end the reading for the night
                log.exception("[%s] dew", self.m.s.id)
            if self.boxes is None:
                self.stop.wait(self.m.s.dew_poll_s)
            else:
                self.wake.wait(self.m.s.dew_poll_s)
