"""What a N.I.N.A. rig is imaging, from the Advanced API plugin (optional `nina_url` on a PHD2 rig).

PHD2 only knows about guiding, so for a N.I.N.A. rig the monitor can also read N.I.N.A.'s own
Advanced API plugin (free, from N.I.N.A.'s plugin list; it serves on port 1888 by default). It
works with any sequence, including Target Scheduler, because it reads the image history: every
saved frame with its target, filter, exposure, HFR and star count. From that the monitor shows the
target, filter and sub length, the frames taken of this target and in all tonight, the last frame's
HFR and stars, and the last autofocus. The same fields as an ASIAIR's plan (the state message's
`app`), so every display shows them the same way.

With `ts_url` it also reads Target Scheduler's own read-only API (Target Scheduler 5.x, turned on in its
profile preferences, "API Preferences"; port 8188 in its examples), which says how many frames each
target is meant to get: the rig then gets "27/40"-style progress as on an ASIAIR (frames taken of the
current target, each filter capped at what it wants, against what all its filters want). Target
Scheduler's target names are the ones N.I.N.A. saves with each frame, so the two are matched by name.

It also fetches a preview of each new light frame (N.I.N.A. stretches it and shrinks it to
1600 px, about 350 KB) for the web page and the iPhone app's rig screen, at /sub/<rig>.jpg.

Read-only: GET requests only (version, image-history, image, focuser/last-af; Target Scheduler's profiles,
projects and targets), every `nina_poll_s`. It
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
TS_REFRESH_S = 120          # Target Scheduler: the current target's counts are re-read this often
TS_RESCAN_S = 1800          # ...and every project at most this often, to find a target not seen yet


def nina_base(url: str) -> str:
    """The rig's nina_url, as the API's base: "http://host:1888" -> "http://host:1888/v2/api"."""
    if not isinstance(url, str) or not url.startswith(("http://", "https://")):
        raise ValueError(f"nina_url must be an http(s) URL, got {url!r}")
    u = url.rstrip("/")
    return u if u.endswith("/v2/api") else u + "/v2/api"


def ts_base(url: str) -> str:
    """The rig's ts_url, as the API's base: "http://host:8188" -> "http://host:8188/ts/v0"."""
    if not isinstance(url, str) or not url.startswith(("http://", "https://")):
        raise ValueError(f"ts_url must be an http(s) URL, got {url!r}")
    u = url.rstrip("/")
    return u if u.endswith("/ts/v0") else u + "/ts/v0"


def plan_counts(plans) -> Optional[tuple]:
    """A target's exposure plans as (taken, wanted): each filter's frames capped at what it wants."""
    done = total = 0
    for e in plans if isinstance(plans, list) else []:
        if not isinstance(e, dict):
            continue
        want = e.get("Desired")
        got = e.get("Acquired")
        if not isinstance(want, int) or isinstance(want, bool) or want <= 0:
            continue
        got = got if isinstance(got, int) and not isinstance(got, bool) and got > 0 else 0
        done += min(got, want)
        total += want
    return (done, total) if total else None


def _key(name) -> str:
    return " ".join(str(name or "").split()).casefold()


class TargetScheduler:
    """Target Scheduler's planned frames per target, looked up by the name N.I.N.A. saves with each frame.

    `get(path)` returns the API's JSON for a path under /ts/v0. Only the current target's project is
    re-read every TS_REFRESH_S; all active projects are read when a target isn't known yet, at most
    every TS_RESCAN_S.
    """

    def __init__(self, get):
        self.get = get
        self.where = {}             # target name (key) -> its project's id
        self.counts = {}            # target name (key) -> (taken, wanted)
        self.read_at = {}           # project id -> when its targets were read
        self.scanned: Optional[float] = None

    def _project(self, pid, now: float):
        targets = self.get(f"/projects/{urllib.parse.quote(str(pid))}/targets")
        self.read_at[pid] = now
        for t in sorted(targets if isinstance(targets, list) else [], key=lambda t: bool(t.get("Active"))):
            if isinstance(t, dict) and t.get("Name"):      # active targets last, so they win a shared name
                k = _key(t["Name"])
                self.where[k] = pid
                c = plan_counts(t.get("ExposurePlan"))
                if c:
                    self.counts[k] = c
                else:
                    self.counts.pop(k, None)

    def _scan(self, now: float):
        self.scanned = now
        profiles = self.get("/profiles")
        active = [p for p in profiles if isinstance(p, dict) and p.get("Active")] if isinstance(profiles, list) else []
        if not active:
            return
        projects = self.get(f"/profiles/{urllib.parse.quote(str(active[0].get('Id')))}/projects")
        for pr in projects if isinstance(projects, list) else []:
            if isinstance(pr, dict) and pr.get("Id") and pr.get("State") in ("Active", 1):
                self._project(pr["Id"], now)

    def lookup(self, target: Optional[str], now: float) -> Optional[tuple]:
        """(taken, wanted) for this target, or None if Target Scheduler doesn't plan it."""
        k = _key(target)
        if not k:
            return None
        pid = self.where.get(k)
        if pid is None:
            if self.scanned is None or now - self.scanned >= TS_RESCAN_S:
                self._scan(now)
        elif now - self.read_at.get(pid, 0) >= TS_REFRESH_S:
            self._project(pid, now)
        return self.counts.get(k)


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

    def info(self, now: float, planned: Optional[tuple] = None) -> dict:
        """The plan fields for the state message's `app` (see docs/mqtt-spec.md). `planned`: Target
        Scheduler's (taken, wanted) for the last frame's target, if it plans it."""
        tonight = [f for f in self.frames if now - f["t"] <= TONIGHT_S]
        last = tonight[-1] if tonight else None
        plan = None
        if last and last["target"]:
            plan = {"target": last["target"],
                    "target_done": sum(1 for f in tonight if f["target"] == last["target"]),
                    "target_total": None, "done": len(tonight), "total": None,
                    "target_index": None, "targets": len({f["target"] for f in tonight if f["target"]}),
                    "finished": False}
            if planned:
                plan["target_done"], plan["target_total"] = planned
        return {
            "plan": plan,
            "filter": last["filter"] if last else None,
            "exposure_s": last["exp"] if last else None,
            "last_frame": {"ts": round(last["t"]), "hfr": last["hfr"], "stars": last["stars"]} if last else None,
            "last_af": self.last_af,
        }


class NinaReader(threading.Thread):
    """Polls N.I.N.A.'s Advanced API. GET only: nothing in N.I.N.A. is ever changed."""

    def __init__(self, monitor, stop: threading.Event, on_sub=None, recorder=None):
        super().__init__(name=f"nina-{monitor.s.id}", daemon=True)
        self.m = monitor
        self.stop = stop
        self.base = nina_base(monitor.s.nina_url)
        self.hist = NinaHistory()
        self.version: Optional[str] = None
        self._was_up = None
        self.rec = recorder         # NightRecorder or None
        self.on_sub = on_sub        # (rig id, jpeg, frame time) for the web page; None: no previews
        self.sub_i: Optional[int] = None    # history index of the preview already sent
        ts_url = getattr(monitor.s, "ts_url", None)
        self.ts_base = ts_base(ts_url) if ts_url else None
        self.ts = TargetScheduler(self._ts_get) if self.ts_base else None
        self.planned: Optional[tuple] = None    # Target Scheduler's (taken, wanted) for the current target
        self.safety: Optional[dict] = None      # {"safe", "parked"}; None: no safety monitor connected
        self._ts_up = None

    def _get(self, path: str, timeout: float = 10, limit: int = 2_000_000):
        req = urllib.request.Request(self.base + path, headers={"User-Agent": "astro-rig-monitor"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = json.loads(r.read(limit).decode("utf-8", errors="replace"))
        if not isinstance(body, dict) or not body.get("Success"):
            raise ValueError(str(body.get("Error") if isinstance(body, dict) else "unexpected answer")[:80])
        return body.get("Response")

    def _ts_get(self, path: str):
        req = urllib.request.Request(self.ts_base + path, headers={"User-Agent": "astro-rig-monitor"})
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read(5_000_000).decode("utf-8", errors="replace"))

    def _planned(self, now: float):
        """Target Scheduler's counts for the newest frame's target; its API being down is never an error."""
        last = self.hist.frames[-1] if self.hist.frames else None
        if not self.ts or not last or now - last["t"] > TONIGHT_S:
            self.planned = None
            return
        try:
            self.planned = self.ts.lookup(last["target"], now)
            up = True
        except (OSError, ValueError) as e:
            log.debug("[%s] Target Scheduler API: %s", self.m.s.id, e)
            self.planned, up = None, False
        if up != self._ts_up:
            log.info("[%s] Target Scheduler API %s", self.m.s.id, "reachable" if up else "not reachable")
        self._ts_up = up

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
        self.safety = self._safety()
        try:
            self.hist.set_af(self._get("/equipment/focuser/last-af"))
        except (OSError, ValueError):
            pass                                  # no focuser or no autofocus yet

    def _safety(self) -> Optional[dict]:
        """The observatory's safety monitor, and whether the mount is parked. None when there's no
        safety monitor (or it isn't connected): then the monitor behaves as before."""
        try:
            sm = self._get("/equipment/safetymonitor/info")
        except (OSError, ValueError):
            return None
        if not isinstance(sm, dict) or not sm.get("Connected") or not isinstance(sm.get("IsSafe"), bool):
            return None
        parked = None
        try:
            mount = self._get("/equipment/mount/info")
            if isinstance(mount, dict) and mount.get("Connected"):
                parked = bool(mount.get("AtPark"))
        except (OSError, ValueError):
            pass
        return {"safe": sm["IsSafe"], "parked": parked}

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
            if up:
                self._planned(now)
            info = self.hist.info(now, self.planned) if up else None
            if info is not None:
                info["safety"] = self.safety
            self.m.set_nina(info, self.version, now)
            if self.rec:
                self.rec.nina(self.m.s.id, info, now)
            if up != self._was_up:
                log.info("[%s] N.I.N.A. Advanced API %s", self.m.s.id,
                         f"reachable (version {self.version})" if up else "not reachable")
            self._was_up = up
            self.stop.wait(self.m.s.nina_poll_s)
