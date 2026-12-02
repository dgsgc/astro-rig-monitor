"""Frames captured per ASIAIR plan target, from the night recordings.

The ASIAIR's app port sends a Sequence event as each frame of a plan finishes,
with the plan target's name ("NGC 7000_1-2" for a mosaic panel) and the frame
type. The recorder keeps those events, so counting the finished light frames
in every recorded night (and the gzipped archive, if one is set) gives how much
each target or panel has had. Served as /progress.json for the Astro Target Planner,
which ticks off panels by name.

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


def frames_in(path: str) -> dict:
    """{target name: [light frames, last finish time]} for one recording file."""
    out: Dict[str, list] = {}
    seen = set()
    try:
        with _open(path) as f:
            for line in f:
                if "Sequence" not in line or "frame_complete" not in line:
                    continue
                try:
                    rec = json.loads(line)
                    ev = json.loads(rec["app"])
                except (ValueError, KeyError, TypeError):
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
    return out


def _cached(path: str) -> dict:
    try:
        st = os.stat(path)
    except OSError:
        return {}
    key = (st.st_mtime, st.st_size)
    with _lock:
        hit = _cache.get(path)
        if hit and hit[0] == key:
            return hit[1]
    result = frames_in(path)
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


def captured(dirs: Iterable[str], rig_names: Optional[Dict[str, str]] = None) -> dict:
    """Light frames per plan target name, over every recorded night.

    {"targets": {name: {"frames": n, "nights": k, "last": unix time, "rigs": [names]}}}
    """
    targets: Dict[str, dict] = {}
    for (night, rig), path in sorted(recordings(dirs).items()):
        for name, (n, last) in _cached(path).items():
            e = targets.setdefault(name, {"frames": 0, "nights": 0, "last": 0, "rigs": []})
            e["frames"] += n
            e["nights"] += 1
            e["last"] = max(e["last"], round(last))
            label = (rig_names or {}).get(rig, rig)
            if label not in e["rigs"]:
                e["rigs"].append(label)
    return {"app": "astro-rig-monitor", "kind": "progress", "targets": targets}
