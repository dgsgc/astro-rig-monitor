"""What a N.I.N.A. rig is imaging, from the Advanced API plugin (optional `nina_url` on a PHD2 rig).

PHD2 only knows about guiding, so for a N.I.N.A. rig the monitor can also read N.I.N.A.'s own
Advanced API plugin (free, from N.I.N.A.'s plugin list; it serves on port 1888 by default). It
works with any sequence, including Target Scheduler, because it reads the image history: every
saved frame with its target, filter, exposure, HFR and star count. From that the monitor shows the
target, filter and sub length, the frames taken of this target and in all tonight, the last frame's
HFR and stars, and the last autofocus. The same fields as an ASIAIR's plan (the state message's
`app`), so every display shows them the same way.

It also fetches a preview of each new light frame (N.I.N.A. stretches it and shrinks it to
1600 px, about 350 KB) for the web page and the iPhone app's rig screen, at /sub/<rig>.jpg.

Read-only: GET requests only (version, image-history, image, focuser/last-af), every `nina_poll_s`. It
never starts, stops or changes anything in N.I.N.A. A rig whose API can't be reached just shows no
plan; it's never a fault, because guiding is still watched through PHD2.

Pure parsing in NinaHistory (takes `now`, for tests); NinaReader is the polling thread.
"""

import json
import logging
import re
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime
from typing import List, Optional

from .stats import r2

log = logging.getLogger("arm.nina")

TONIGHT_S = 18 * 3600       # frames count as tonight's if saved in the last 18 hours
KEEP = 2000                 # frames kept in memory (a long night of short subs is well under this)
SUB_SIZE = "1600x1200"      # the last sub's preview: at most this, JPEG
SUB_QUALITY = 75
SUB_MAX_BYTES = 3_000_000


def nina_base(url: str) -> str:
    """The rig's nina_url, as the API's base: "http://host:1888" -> "http://host:1888/v2/api"."""
    if not isinstance(url, str) or not url.startswith(("http://", "https://")):
        raise ValueError(f"nina_url must be an http(s) URL, got {url!r}")
    u = url.rstrip("/")
    return u if u.endswith("/v2/api") else u + "/v2/api"


def parse_time(s) -> Optional[float]:
    """N.I.N.A.'s dates ("2026-12-09T00:22:00.0677950+02:00", 7 decimals) as Unix time."""
    if not isinstance(s, str):
        return None
    s = re.sub(r"(\.\d{6})\d+", r"\1", s.strip()).replace("Z", "+00:00")
    try:
        d = datetime.fromisoformat(s)
    except ValueError:
        return None
    return d.timestamp() if d.tzinfo else None


def _num(v) -> Optional[float]:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v else None


def frame(e: dict, i: Optional[int] = None) -> Optional[dict]:
    """One image-history entry, or None if it isn't a light frame with a time."""
    if not isinstance(e, dict) or str(e.get("ImageType") or "").upper() != "LIGHT":
        return None
    t = parse_time(e.get("Date"))
    if t is None:
        return None
    return {"i": i, "t": t, "target": str(e.get("TargetName") or "")[:60] or None,
            "filter": str(e.get("Filter") or "")[:16] or None,
            "exp": _num(e.get("ExposureTime")), "hfr": r2(_num(e.get("HFR"))),
            "stars": int(e["Stars"]) if isinstance(e.get("Stars"), int) else None}


class NinaHistory:
    """The light frames seen so far, and what they say about tonight."""

    def __init__(self):
        self.frames: List[dict] = []
        self.count = 0              # image-history entries read (all types)
        self.last_af: Optional[dict] = None

    def add(self, entries: list, start: int = 0):
        """Image-history entries; `start` is the first one's index in N.I.N.A.'s history."""
        for k, e in enumerate(entries):
            f = frame(e, start + k)
            if f:
                self.frames.append(f)
        del self.frames[:-KEEP]

    def reset(self):
        self.frames, self.count = [], 0

    def set_af(self, af: Optional[dict]):
        if not isinstance(af, dict):
            return
        t = parse_time(af.get("Timestamp"))
        pt = af.get("CalculatedFocusPoint") or {}
        if t is None:
            return
        self.last_af = {"ts": round(t), "ok": True, "why": None,
                        "position": round(pt["Position"]) if _num(pt.get("Position")) is not None else None,
                        "hfr": r2(_num(pt.get("Value"))), "filter": str(af.get("Filter") or "")[:16] or None}

    def info(self, now: float) -> dict:
        """The plan fields for the state message's `app` (see docs/mqtt-spec.md)."""
        tonight = [f for f in self.frames if now - f["t"] <= TONIGHT_S]
        last = tonight[-1] if tonight else None
        plan = None
        if last and last["target"]:
            plan = {"target": last["target"],
                    "target_done": sum(1 for f in tonight if f["target"] == last["target"]),
                    "target_total": None, "done": len(tonight), "total": None,
                    "target_index": None, "targets": len({f["target"] for f in tonight if f["target"]}),
                    "finished": False}
        return {
            "plan": plan,
            "filter": last["filter"] if last else None,
            "exposure_s": last["exp"] if last else None,
            "last_frame": {"ts": round(last["t"]), "hfr": last["hfr"], "stars": last["stars"]} if last else None,
            "last_af": self.last_af,
        }


class NinaReader(threading.Thread):
    """Polls N.I.N.A.'s Advanced API. GET only: nothing in N.I.N.A. is ever changed."""

    def __init__(self, monitor, stop: threading.Event, on_sub=None):
        super().__init__(name=f"nina-{monitor.s.id}", daemon=True)
        self.m = monitor
        self.stop = stop
        self.base = nina_base(monitor.s.nina_url)
        self.hist = NinaHistory()
        self.version: Optional[str] = None
        self._was_up = None
        self.on_sub = on_sub        # (rig id, jpeg, frame time) for the web page; None: no previews
        self.sub_i: Optional[int] = None    # history index of the preview already sent

    def _get(self, path: str, timeout: float = 10, limit: int = 2_000_000):
        req = urllib.request.Request(self.base + path, headers={"User-Agent": "astro-rig-monitor"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = json.loads(r.read(limit).decode("utf-8", errors="replace"))
        if not isinstance(body, dict) or not body.get("Success"):
            raise ValueError(str(body.get("Error") if isinstance(body, dict) else "unexpected answer")[:80])
        return body.get("Response")

    def poll(self):
        if self.version is None:
            self.version = str(self._get("/version"))[:20]
        n = self._get("/image-history?count=true")
        if not isinstance(n, int):
            raise ValueError("image-history count missing")
        if n < self.hist.count:                 # N.I.N.A. was restarted: its history starts again
            self.hist.reset()
        if self.hist.count == 0 and n > 0:
            rows = self._get("/image-history?all=true", timeout=30, limit=20_000_000)
            self.hist.add(rows if isinstance(rows, list) else [], 0)
            self.hist.count = n
        for i in range(self.hist.count, min(n, self.hist.count + 50)):
            rows = self._get("/image-history?" + urllib.parse.urlencode({"index": i}))
            self.hist.add(rows if isinstance(rows, list) else [], i)
            self.hist.count = i + 1
        self._sub()
        try:
            self.hist.set_af(self._get("/equipment/focuser/last-af"))
        except (OSError, ValueError):
            pass                                  # no focuser or no autofocus yet

    def _sub(self):
        """A preview of the newest light frame, once per frame."""
        last = self.hist.frames[-1] if self.hist.frames else None
        if not self.on_sub or not last or last["i"] is None or last["i"] == self.sub_i:
            return
        if time.time() - last["t"] > TONIGHT_S:
            return
        self.sub_i = last["i"]          # once only, even if this fails
        q = urllib.parse.urlencode({"resize": "true", "size": SUB_SIZE, "quality": SUB_QUALITY,
                                    "stream": "true", "autoPrepare": "true"})
        req = urllib.request.Request(f"{self.base}/image/{last['i']}?{q}", headers={"User-Agent": "astro-rig-monitor"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                data = r.read(SUB_MAX_BYTES + 1)
                ctype = r.headers.get("Content-Type", "")
        except OSError as e:
            log.debug("[%s] N.I.N.A. sub preview: %s", self.m.s.id, e)
            return
        if not ctype.startswith("image/jpeg") or not data.startswith(b"\xff\xd8") or len(data) > SUB_MAX_BYTES:
            log.debug("[%s] N.I.N.A. sub preview: not a JPEG (%s, %d bytes)", self.m.s.id, ctype, len(data))
            return
        self.on_sub(self.m.s.id, data, last["t"])

    def run(self):
        while not self.stop.is_set():
            try:
                self.poll()
                up = True
            except (OSError, ValueError) as e:
                log.debug("[%s] N.I.N.A. API: %s", self.m.s.id, e)
                up = False
                self.version = None
            now = time.time()
            self.m.set_nina(self.hist.info(now) if up else None, self.version, now)
            if up != self._was_up:
                log.info("[%s] N.I.N.A. Advanced API %s", self.m.s.id,
                         f"reachable (version {self.version})" if up else "not reachable")
            self._was_up = up
            self.stop.wait(self.m.s.nina_poll_s)
