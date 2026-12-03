"""Dew heater readings for a rig (optional `dew_url` in the rig's settings).

A dew controller on the rig serves its status as JSON over HTTP. The monitor reads it every
`dew_poll_s` (GET only, nothing is ever sent to the controller), records it with the rig's
night, shows it with the rig, and raises a WARN when the straps can't keep up: the air is
within `dew_spread_warn` °C of its dew point and a strap has been at its maximum for
`dew_full_s`. A dew controller that can't be reached is shown as offline, never as a fault:
it isn't needed for guiding, and some boxes have weak WiFi.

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
from typing import List, Optional

from .stats import r2

log = logging.getLogger("arm.dew")


def _num(v) -> Optional[float]:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def dew_urls(setting) -> List[str]:
    """The rig's dew_url setting: one URL or a list tried in order (e.g. a .local name, then its IP)."""
    if not setting:
        return []
    urls = [setting] if isinstance(setting, str) else list(setting)
    for u in urls:
        if not isinstance(u, str) or not u.startswith(("http://", "https://")):
            raise ValueError(f"dew_url must be http(s) URLs, got {u!r}")
    return urls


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

    def _fresh_s(self) -> float:
        return max(3 * self.s.dew_poll_s, 180.0)

    def update(self, reading: Optional[dict], now: float):
        """A new reading, or None when the controller couldn't be reached."""
        if reading is None:
            self.online = False
            return
        self.reading, self.read_at, self.online = reading, now, True
        if self._straining(reading):
            if self.full_since is None:
                self.full_since = now
        else:
            self.full_since = None

    def _straining(self, r: dict) -> bool:
        spread = r.get("spread")
        if spread is None or spread >= self.s.dew_spread_warn:
            return False
        return any(c["en"] and c["duty"] is not None and c["duty"] >= min(c["max"], 100) - 1
                   for c in r["ch"])

    def fresh(self, now: float) -> bool:
        return self.read_at is not None and now - self.read_at <= self._fresh_s()

    def warning(self, now: float) -> bool:
        """True while the straps have been at max for dew_full_s with the air near its dew point."""
        return (self.fresh(now) and self.full_since is not None
                and now - self.full_since >= self.s.dew_full_s)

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

    def __init__(self, monitor, stop: threading.Event, recorder=None):
        super().__init__(name=f"dew-{monitor.s.id}", daemon=True)
        self.m = monitor
        self.stop = stop
        self.rec = recorder
        self.urls = dew_urls(monitor.s.dew_url)
        self._was_online = None

    def _fetch(self) -> Optional[dict]:
        for i, url in enumerate(self.urls):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "astro-rig-monitor"})
                with urllib.request.urlopen(req, timeout=6) as r:
                    st = json.loads(r.read(200_000).decode("utf-8", errors="replace"))
                if not isinstance(st, dict):
                    raise ValueError("not a JSON object")
                if i:                      # the one that answered goes first next time
                    self.urls.insert(0, self.urls.pop(i))
                return st
            except (OSError, ValueError) as e:
                log.debug("[%s] dew %s: %s", self.m.s.id, url, e)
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
