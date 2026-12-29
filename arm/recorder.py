"""Night recorder: keeps each rig's guiding stream, one file per rig per night, for the morning report.

Same line format as tools/guide_logger.py ({"t": ..., "raw": "<event JSON>"} and connect notes),
so the report and tools/replay.py read either. Files go in <dir>/<night>/<rig>.jsonl, where
<night> is the date the evening started (anything before noon belongs to the night before).
Version and INDIServer chatter is left out (half the volume, never used). Nights older than
keep_days are deleted.
"""

import json
import logging
import os
import shutil
import threading
from datetime import datetime, timedelta
from typing import Dict, Optional, TextIO

log = logging.getLogger(__name__)

SKIP_EVENTS = ('"Event":"Version"', '"Event":"INDIServer"', '"Event": "Version"', '"Event": "INDIServer"')


APP_KEEP = ("AutoFocus", "WheelMove", "Sequence", "RestartGuide", "PiStatus", "PlateSolve", "Exposure", "SaveImage")


def night_of(t: float) -> str:
    """The night a moment belongs to, named by the evening's date: 02:00 on 13 Nov -> 2026-11-12."""
    return (datetime.fromtimestamp(t) - timedelta(hours=12)).strftime("%Y-%m-%d")


class NightRecorder:
    def __init__(self, directory: str, keep_days: int = 30):
        self.dir = directory
        self.keep_days = keep_days
        self.lock = threading.Lock()
        self.files: Dict[str, TextIO] = {}
        self.night: Dict[str, str] = {}
        self.pruned_for: Optional[str] = None
        self.nina_said: Dict[str, tuple] = {}       # rig -> (night, what was last written)
        os.makedirs(self.dir, exist_ok=True)

    def path(self, night: str, rig: str) -> str:
        return os.path.join(self.dir, night, f"{rig}.jsonl")

    def _file(self, rig: str, t: float) -> Optional[TextIO]:
        night = night_of(t)
        if self.night.get(rig) != night:
            old = self.files.pop(rig, None)
            if old:
                old.close()
            try:
                os.makedirs(os.path.join(self.dir, night), exist_ok=True)
                self.files[rig] = open(self.path(night, rig), "a", encoding="utf-8", buffering=1)
                self.night[rig] = night
            except OSError as e:
                log.warning("night recorder: can't open %s: %s", self.path(night, rig), e)
                return None
            self._prune(night)
        return self.files.get(rig)

    def _write(self, rig: str, t: float, obj: dict):
        with self.lock:
            f = self._file(rig, t)
            if f:
                try:
                    f.write(json.dumps(obj, separators=(",", ":")) + "\n")
                except OSError as e:
                    log.warning("night recorder: write failed: %s", e)

    def app_line(self, rig: str, text: str, t: float):
        """An ASIAIR app-port line, kept as {"t", "app"} beside the guiding lines. Only the events
        the report uses: progress chatter (focus points, exposures, temperatures...) is left out."""
        if not any(f'"Event":"{e}"' in text.replace(" ", "") for e in APP_KEEP):
            return
        if '"AutoFocus"' in text and '"working"' in text:
            return
        if '"PiStatus"' in text and "true" not in text:
            return                       # only a power or heat problem is worth keeping
        if '"PlateSolve"' in text and '"state":"complete"' not in text.replace(" ", ""):
            return                       # only the result (camera angle, field of view) is used
        if '"Exposure"' in text:
            flat = text.replace(" ", "")
            if '"page":"plan"' not in flat or '"state":"downloading"' in flat:
                return                   # each plan sub's start and end (shutter time, length); not focus or solve frames
        if '"SaveImage"' in text and '"state":"complete"' not in text.replace(" ", ""):
            return                       # each saved sub's file name, to match it with its guiding
        self._write(rig, t, {"t": round(t, 3), "app": text})

    def line(self, rig: str, text: str, t: float):
        if any(s in text for s in SKIP_EVENTS):
            return
        self._write(rig, t, {"t": round(t, 3), "raw": text})

    def tracker(self, rig: str, status: dict, t: float):
        """A tracker's status (arm/tracker.py), kept as {"t", "tracker"} when its run changes."""
        self._write(rig, t, {"t": round(t, 3), "tracker": status})

    def dew(self, rig: str, reading, t: float):
        """A dew controller reading (arm/dew.py) as {"t", "dew"}; "dew": null starts a gap."""
        self._write(rig, t, {"t": round(t, 3), "dew": reading})

    def nina(self, rig: str, info: Optional[dict], t: float):
        """What N.I.N.A.'s Advanced API says (arm/nina.py), as {"t", "nina"}, once per change and once per
        night's file: the safety monitor, and the last frame's time and length. "nina": null: not reachable."""
        night = night_of(t)
        keep = None if info is None else {k: info.get(k) for k in ("safety", "last_frame", "exposure_s")}
        if self.nina_said.get(rig) == (night, keep):
            return
        if keep is None and not os.path.exists(self.path(night, rig)):
            return                       # nothing recorded that this would end
        self.nina_said[rig] = (night, keep)
        self._write(rig, t, {"t": round(t, 3), "nina": keep})

    def connected(self, rig: str, t: float):
        self._write(rig, t, {"t": round(t, 3), "note": "connected"})

    def _prune(self, night: str):
        if self.pruned_for == night or self.keep_days <= 0:
            return
        self.pruned_for = night
        cutoff = (datetime.strptime(night, "%Y-%m-%d") - timedelta(days=self.keep_days)).strftime("%Y-%m-%d")
        for name in os.listdir(self.dir):
            full = os.path.join(self.dir, name)
            if len(name) == 10 and name[4] == "-" and name < cutoff and os.path.isdir(full):
                shutil.rmtree(full, ignore_errors=True)
                log.info("night recorder: removed %s (older than %d days)", name, self.keep_days)

    def close(self):
        with self.lock:
            for f in self.files.values():
                f.close()
            self.files.clear()
            self.night.clear()
