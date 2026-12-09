"""Frames captured per ASIAIR plan target, from the night recordings.

The ASIAIR's app port sends a Sequence event as each frame of a plan finishes,
with the plan target's name ("NGC 7000_1-2" for a mosaic panel) and the frame
type. The recorder keeps those events, so counting the finished light frames
in every recorded night (and the gzipped archive, if one is set) gives how much
each target or panel has had. Served as /progress.json for the Astro Target Planner,
which ticks off panels by name.

Each rig's latest plate solve (camera angle, field of view, focal length) is read from the
same recordings, so the planner can use the angle the camera really sits at.

Only ASIAIR rigs with app_port set report this; PHD2 and N.I.N.A. rigs don't.
"""

import gzip
import json
import os
import threading
from typing import Dict, Iterable, Optional, Tuple

_cache: Dict[str, Tuple[Tuple[float, int], dict]] = {}
_lock = threading.Lock()


def _open(path: str):
    return gzip.open(path, "rt", encoding="utf-8") if path.endswith(".gz") else open(path, encoding="utf-8")


def _solve(ev: dict, t: float) -> Optional[dict]:
    """A finished ASIAIR plate solve as {angle, fov, focal, ra, dec, t}, or None."""
    res = ev.get("result") or {}
    angle = res.get("angle")
    if not isinstance(angle, (int, float)) or isinstance(angle, bool):
        return None
    out = {"angle": round(float(angle) % 360, 2), "t": round(t)}
    fov = res.get("fov")
    if isinstance(fov, list) and len(fov) == 2 and all(isinstance(x, (int, float)) and x > 0 for x in fov):
        out["fov"] = [round(float(fov[0]), 4), round(float(fov[1]), 4)]
    if isinstance(res.get("focal_len"), (int, float)) and res["focal_len"] > 0:
        out["focal"] = round(float(res["focal_len"]), 1)
    rd = res.get("ra_dec")
    if isinstance(rd, list) and len(rd) == 2 and all(isinstance(x, (int, float)) for x in rd):
        out["ra"], out["dec"] = round(float(rd[0]) * 15, 4), round(float(rd[1]), 4)
    return out


def scan(path: str) -> Tuple[dict, Optional[dict]]:
    """({target name: [light frames, last finish time]}, latest plate solve) for one recording file."""
    out: Dict[str, list] = {}
    solve: Optional[dict] = None
    seen = set()
    try:
        with _open(path) as f:
            for line in f:
                is_solve = "PlateSolve" in line and "complete" in line
                if not is_solve and ("Sequence" not in line or "frame_complete" not in line):
                    continue
                try:
                    rec = json.loads(line)
                    ev = json.loads(rec["app"])
                except (ValueError, KeyError, TypeError):
                    continue
                if is_solve:
                    if ev.get("Event") == "PlateSolve" and ev.get("state") == "complete":
                        got = _solve(ev, rec.get("t", 0))
                        if got and (solve is None or got["t"] >= solve["t"]):
                            solve = got
                    continue
                if ev.get("Event") != "Sequence" or ev.get("state") != "frame_complete":
                    continue
                prog = ev.get("progress") or {}
                seq = prog.get("cur_seq") or {}
                name = (prog.get("cur_target") or {}).get("target_name") or (ev.get("target") or {}).get("current_name")
                if not name or str(seq.get("frame_type", "light")).lower() != "light":
                    continue
                stamp = (name, ev.get("Timestamp"))
                if stamp in seen:                  # the same event read twice
                    continue
                seen.add(stamp)
                t = rec.get("t", 0)
                entry = out.setdefault(name, [0, 0])
                entry[0] += 1
                entry[1] = max(entry[1], t)
    except (OSError, EOFError, ValueError):
        pass
    return out, solve


def frames_in(path: str) -> dict:
    """{target name: [light frames, last finish time]} for one recording file."""
    return scan(path)[0]


def _cached(path: str) -> Tuple[dict, Optional[dict]]:
    try:
        st = os.stat(path)
    except OSError:
        return {}, None
    key = (st.st_mtime, st.st_size)
    with _lock:
        hit = _cache.get(path)
        if hit and hit[0] == key:
            return hit[1]
    result = scan(path)
    with _lock:
        _cache[path] = (key, result)
    return result


def recordings(dirs: Iterable[str]) -> Dict[Tuple[str, str], str]:
    """{(night, rig): file} across the directories; a plain file wins over an archived copy."""
    found: Dict[Tuple[str, str], str] = {}
    for d in dirs:
        if not d or not os.path.isdir(d):
            continue
        for night in sorted(os.listdir(d)):
            nd = os.path.join(d, night)
            if len(night) != 10 or night[4] != "-" or not os.path.isdir(nd):
                continue
            for name in os.listdir(nd):
                if name.endswith(".jsonl") or name.endswith(".jsonl.gz"):
                    rig = name.split(".jsonl")[0]
                    key = (night, rig)
                    if key not in found or (found[key].endswith(".gz") and not name.endswith(".gz")):
                        found[key] = os.path.join(nd, name)
    return found


def planner_rigs(rigs) -> list:
    """The rigs as the Astro Target Planner adds them: [name, kind, address, lat, lon] each. kind is "asiair",
    "nina" (PHD2 rigs: the planner sends to N.I.N.A. on that PC) or "tracker"; address is the controller's host
    (for N.I.N.A. the host in nina_url, else the PHD2 host)."""
    from urllib.parse import urlparse
    out = []
    for r in rigs:
        kind = {"asiair": "asiair", "phd2": "nina", "tracker": "tracker"}.get(r.dialect)
        if kind is None:
            continue
        host = r.host or ""
        if kind == "nina" and getattr(r, "nina_url", None):
            host = urlparse(r.nina_url).hostname or host
        out.append([r.name or r.id, kind, host, r.lat, r.lon])
    return out


def captured(dirs: Iterable[str], rig_names: Optional[Dict[str, str]] = None) -> dict:
    """Light frames per plan target name, over every recorded night.

    {"targets": {name: {"frames": n, "nights": k, "last": unix time, "rigs": [names]}},
     "solves": {rig name: {"angle": ASIAIR degrees, "fov": [w, h] degrees, "focal": mm, "ra", "dec", "t"}}}
    """
    targets: Dict[str, dict] = {}
    solves: Dict[str, dict] = {}
    for (night, rig), path in sorted(recordings(dirs).items()):
        frames, solve = _cached(path)
        label = (rig_names or {}).get(rig, rig)
        if solve and (label not in solves or solve["t"] >= solves[label]["t"]):
            solves[label] = solve
        for name, (n, last) in frames.items():
            e = targets.setdefault(name, {"frames": 0, "nights": 0, "last": 0, "rigs": []})
            e["frames"] += n
            e["nights"] += 1
            e["last"] = max(e["last"], round(last))
            if label not in e["rigs"]:
                e["rigs"].append(label)
    return {"app": "astro-rig-monitor", "kind": "progress", "targets": targets, "solves": solves}
