"""Which rigs are armed, kept across a restart of the monitor.

A rig arms itself when guiding starts. If the monitor restarts while a rig is already guiding (an
update, a settings change, the computer waking), no new "guiding started" comes, so without this the
rig would stay disarmed, and silent, until its next start. The monitor writes the armed rigs to
`armed.json` beside the settings file every ARM_SAVE_S and when it stops, and on starting again re-arms
those that were armed, if the file is at most ARM_KEEP_S old. A rig disarmed by hand, or by dawn or
the end of its plan, stays disarmed. An older file is ignored: the night may have moved on.

The same file keeps each guiding rig's start time and its trend line, so after a quick restart the
page still says "Guiding · 3 h" and the sparkline isn't empty, and a planned pause (autofocus, filter
change, flip) that was running, so it keeps its longer grace instead of alerting "Guiding stopped".
"""

import json
import logging
import os
import threading
import time

from .monitor import TREND_STEP_S, RigMonitor

log = logging.getLogger("arm.armstate")

ARM_FILE = "armed.json"
ARM_SAVE_S = 30.0
ARM_KEEP_S = 15 * 60


def arm_path(config_path: str) -> str:
    return os.path.join(os.path.dirname(os.path.abspath(config_path)), ARM_FILE)


def save(path: str, monitors: dict, now: float):
    data = {"ts": round(now), "armed": sorted(i for i, m in monitors.items() if getattr(m, "armed", False)),
            "rigs": {}}
    for i, m in monitors.items():
        if not isinstance(m, RigMonitor):     # guided rigs only (trackers keep two trend lines)
            continue
        with m.lock:
            data["rigs"][i] = {"guiding_since": m.guiding_since if m.state in ("guiding", "star_lost") else None,
                               # a planned pause (autofocus, filter change, flip) still running
                               "planned_since": m.state_since if m.planned else None, "task": m.task,
                               "trend": list(m.trend), "next_bucket": m._next_bucket}
    tmp = path + ".tmp"
    try:
        with open(tmp, "w") as f:
            json.dump(data, f)
        os.replace(tmp, path)
    except OSError as e:
        log.debug("couldn't save %s: %s", path, e)


def restore(path: str, monitors: dict, now: float) -> list:
    """Re-arm the rigs that were armed when the monitor stopped, if that was recent. Returns their ids."""
    try:
        with open(path) as f:
            data = json.load(f)
        ts = float(data["ts"])
        ids = [str(i) for i in data.get("armed") or []]
    except (OSError, ValueError, KeyError, TypeError):
        return []
    if not 0 <= now - ts <= ARM_KEEP_S:
        return []
    for i, r in (data.get("rigs") or {}).items():
        m = monitors.get(i)
        if not isinstance(m, RigMonitor) or not isinstance(r, dict):
            continue
        try:
            with m.lock:
                if r.get("planned_since") and i in ids:
                    # Mid-pause when it stopped: after reconnecting PHD2 only says "Stopped", so
                    # carry on with the planned pause and its grace, from when it began.
                    m._set_state("busy", now, task=r.get("task"), planned=True)
                    m.state_since = float(r["planned_since"])
                if r.get("guiding_since"):
                    m.resume_guiding_since = float(r["guiding_since"])     # used if guiding is back soon
                    m.resume_until = now + ARM_KEEP_S
                trend, nb = list(r.get("trend") or []), float(r["next_bucket"])
                missed = int((now - nb) // TREND_STEP_S) + 1 if now >= nb else 0
                trend = (trend + [None] * missed)[-m.trend.maxlen:]
                m.trend.clear()
                m.trend.extend([None] * (m.trend.maxlen - len(trend)) + trend)
                m._next_bucket = nb + missed * TREND_STEP_S
        except (TypeError, ValueError, KeyError):
            continue
    done = [i for i in ids if i in monitors and monitors[i].command("arm", now)]
    if done:
        log.info("still armed from before the restart %d s ago: %s", round(now - ts), ", ".join(done))
    return done


class ArmSaver(threading.Thread):
    def __init__(self, path: str, monitors: dict, stop: threading.Event):
        super().__init__(name="arm-state", daemon=True)
        self.path, self.monitors, self.stop = path, monitors, stop

    def run(self):
        while not self.stop.wait(ARM_SAVE_S):
            save(self.path, self.monitors, time.time())
