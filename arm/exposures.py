"""Guiding during each main-camera picture, from the night recordings.

    GET /api/exposures?rig=<id, name or address>&since=<ISO UTC, default 3 days ago>
    -> [{"rig", "start", "end", "exposure_s", "target", "filter", "file", "rms_ra", "rms_dec", "rms_total",
         "units", "guide_scale", "guide_frames", "star_lost", "max_error", "dither_or_settle",
         "asiair_utc_offset_min", "approx"}, ...]

Made for Astro Session Downloader, which grades each night's frames: it matches a row by file name, or by
the time the exposure started. Read-only, and nothing is sent to a rig: everything comes from the files the
night recorder (arm/recorder.py) has already written.

The ASIAIR's app port says when each picture of a plan starts and ends and what file it's saved as. A
recording without those messages still has the plan's own frame_start and frame_complete, which include any
wait for a dither to settle, so those rows are marked "approx". Only ASIAIR rigs with app_port set have either.

The RMS is the spread about the average (as PHD2 and the ASIAIR work it out) over every guide frame inside
the exposure, dither and settling frames included, because the camera saw those too.
"""

import json
import math
import os
import re
import statistics
import threading
from bisect import bisect_left, bisect_right
from datetime import datetime, timedelta, timezone
from typing import Dict, Iterable, List, Optional, Tuple

from .monitor import FILTER_IN_NAME
from .progress import _open, recordings
from .recorder import night_of

SINCE_S = 3 * 86400         # asked for without "since"
MAX_SINCE_S = 31 * 86400    # never read more than this far back: each night is a big file
SAVE_S = 180                # a picture is saved within this long of its exposure ending
CUT_SHORT_S = 2             # an exposure that ends this much early was stopped: no picture to grade
PAD_S = 1.0                 # an exposure's end isn't stretched past its own length by more than this
_NAME_TIME = re.compile(r"_(\d{8}-\d{6})(?:_|\.)")

_cache: Dict[str, Tuple[tuple, list]] = {}
_lock = threading.Lock()


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _utc_offset_min(name: str, saved: float) -> Optional[int]:
    """The ASIAIR's clock against UTC, from the local time in a file name and when it was saved."""
    m = _NAME_TIME.search(name)
    if not m:
        return None
    try:
        local = datetime.strptime(m.group(1), "%Y%m%d-%H%M%S").replace(tzinfo=timezone.utc).timestamp()
    except ValueError:
        return None
    minutes = round((local - saved) / 900) * 15
    return minutes if abs(minutes) <= 14 * 60 else None


def subs_in(lines: Iterable[str]) -> List[dict]:
    """One dict per finished light frame in a recording: start and end (unix), the names, and the guide
    frames' figures in the units the rig sends."""
    guide: List[tuple] = []          # (t, ra, dec, dither or settle)
    lost: List[float] = []
    subs: List[dict] = []
    seen = set()
    shot: Optional[dict] = None      # the exposure under way
    frame: Optional[dict] = None     # the plan's frame under way
    waiting: Optional[dict] = None   # finished, file name still to come
    target, light = None, True

    for line in lines:
        try:
            rec = json.loads(line)
            is_app = "app" in rec
            ev = json.loads(rec["app"] if is_app else rec["raw"])
            t, event = float(rec["t"]), ev.get("Event")
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
        if not is_app:
            if event == "GuideStep":
                ra, dec = ev.get("RADistanceRaw"), ev.get("DECDistanceRaw")
                if _num(ra) and _num(dec):
                    guide.append((t, ra, dec, bool(ev.get("IsDither") or ev.get("IsSettle"))))
            elif event == "StarLost" and ev.get("ErrorCode") != 7:      # 7: no star chosen yet, after a stop
                lost.append(t)
            continue

        state = ev.get("state")
        if event in ("Sequence", "Exposure", "SaveImage"):
            stamp = (event, state, ev.get("Timestamp"))
            if ev.get("Timestamp") is not None and stamp in seen:       # the same message read twice
                continue
            seen.add(stamp)
        if event == "Sequence":
            prog = ev.get("progress") or {}
            seq = prog.get("cur_seq") or {}
            target = (prog.get("cur_target") or {}).get("target_name") or (ev.get("target") or {}).get("current_name") \
                or target
            light = str(seq.get("frame_type", "light")).lower() == "light"
            if state == "frame_start":
                frame = {"start": t, "target": target, "light": light, "seq": (target, seq.get("id")), "exact": False}
            elif state == "frame_complete":
                if frame and frame["light"] and not frame["exact"]:
                    waiting = {"start": frame["start"], "end": t, "target": frame["target"], "exposure_s": None,
                               "seq": frame["seq"], "approx": True}
                    subs.append(waiting)
                frame = None
            elif state in ("fail", "complete"):
                frame = None
        elif event == "Exposure" and ev.get("page") == "plan" and not ev.get("tag"):
            if state == "start":
                exp = ev.get("exp_us")
                shot = {"start": t, "exposure_s": round(exp / 1e6, 3) if _num(exp) and exp > 0 else None}
            elif state == "complete" and shot:
                end, exp = t, shot["exposure_s"]
                if exp is not None:
                    if end - shot["start"] < exp - CUT_SHORT_S:
                        shot = None
                        continue
                    end = min(end, shot["start"] + exp + PAD_S)         # leave the download out
                if light:
                    waiting = dict(shot, end=end, target=target, approx=False)
                    subs.append(waiting)
                if frame:
                    frame["exact"] = True
                shot = None
            elif state not in ("downloading", None):
                shot = None
        elif event == "SaveImage" and state == "complete":
            name = str(ev.get("filename") or "").replace("\\", "/").rsplit("/", 1)[-1]
            if waiting and name and not name.startswith("Preview_") and 0 <= t - waiting["end"] <= SAVE_S:
                waiting["file"] = name
                m = FILTER_IN_NAME.search(name)
                waiting["filter"] = m.group(1) if m else None
                waiting["offset"] = _utc_offset_min(name, t)
                waiting = None

    # A plan frame waits for the dither to settle before the shutter opens. Frames of one exposure line all
    # take the same time, so its quickest frame gives the real length, counted back from each frame's end.
    quickest: Dict[tuple, float] = {}
    for s in subs:
        if s["approx"]:
            took = s["end"] - s["start"]
            quickest[s["seq"]] = min(took, quickest.get(s["seq"], took))
    times = [g[0] for g in guide]
    for s in subs:
        if s["approx"]:
            s["start"] = s["end"] - quickest[s["seq"]]
        g = guide[bisect_left(times, s["start"]):bisect_right(times, s["end"])]
        s["guide_frames"] = len(g)
        s["star_lost"] = bisect_right(lost, s["end"]) - bisect_left(lost, s["start"])
        s["dither_or_settle"] = any(x[3] for x in g)
        if len(g) >= 2:
            s["ra"], s["dec"] = statistics.pstdev(x[1] for x in g), statistics.pstdev(x[2] for x in g)
        if g:
            s["max"] = max(math.hypot(x[1], x[2]) for x in g)
    return subs


def _cached(path: str) -> list:
    try:
        st = os.stat(path)
    except OSError:
        return []
    key = (st.st_mtime, st.st_size)
    with _lock:                      # one at a time: a night takes a moment to read
        hit = _cache.get(path)
        if hit and hit[0] == key:
            return hit[1]
        try:
            with _open(path) as f:
                subs = subs_in(f)
        except (OSError, EOFError, ValueError):
            return []
        _cache[path] = (key, subs)
        while len(_cache) > 64:
            _cache.pop(next(iter(_cache)))
        return subs


def parse_since(text: Optional[str], now: float) -> float:
    """"2026-12-24T18:00:00Z" as unix time; ValueError if it isn't a time."""
    if not text:
        return now - SINCE_S
    d = datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return max(d.timestamp(), now - MAX_SINCE_S)


def _iso(t: float) -> str:
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def find_rig(rigs, asked: str, resolve=None):
    """The rig with this id, name or address, or None. resolve(host) turns a host name into its IP address."""
    asked = (asked or "").strip().lower()
    if not asked:
        return None
    for key in (lambda r: r.id, lambda r: r.name, lambda r: r.host):
        for r in rigs:
            if (key(r) or "").lower() == asked:
                return r
    if resolve:
        for r in rigs:
            if r.dialect == "asiair" and r.host and resolve(r.host) == asked:
                return r
    return None


def rows(dirs: Iterable[str], rig, since: float) -> List[dict]:
    """The rig's light frames that ended after `since`, oldest first."""
    first = (datetime.strptime(night_of(since), "%Y-%m-%d") - timedelta(days=1)).strftime("%Y-%m-%d")
    # pixels with the guide scale never set: the figures can't be turned into arcsec
    known = rig.units == "arcsec" or rig.guide_scale != 1.0
    k = rig.to_arcsec if known else 1.0
    out = []
    for (night, rid), path in sorted(recordings(dirs).items()):
        if rid != rig.id or night < first:
            continue
        for s in _cached(path):
            if s["end"] < since:
                continue
            ra, dec = s.get("ra"), s.get("dec")
            out.append({
                "rig": rig.id, "start": _iso(s["start"]), "end": _iso(s["end"]), "exposure_s": s["exposure_s"],
                "target": s["target"], "filter": s.get("filter"), "file": s.get("file"),
                "rms_ra": None if ra is None else round(ra * k, 3), "rms_dec": None if dec is None else round(dec * k, 3),
                "rms_total": None if ra is None else round(math.hypot(ra, dec) * k, 3),
                "units": "arcsec" if known else "px",
                "guide_scale": rig.guide_scale if rig.units == "pixels" and known else None,
                "guide_frames": s["guide_frames"], "star_lost": s["star_lost"],
                "max_error": round(s["max"] * k, 3) if "max" in s else None,
                "dither_or_settle": s["dither_or_settle"], "asiair_utc_offset_min": s.get("offset"),
                "approx": s["approx"]})
    return sorted(out, key=lambda r: r["start"])
