"""Suggested alert levels, from how each rig really guides.

Every rig starts at WARN 1.00 and ALERT 1.50, which suit most. After NIGHTS good nights the monitor knows what the rig
usually does and suggests levels to match: WARN at 1.6 times its usual total RMS (kept between 0.60 and 1.50) and
ALERT at 1.5 times WARN. "Usual" is the middle one of the last few nights' typical (median) minutes, so one night of
cloud can't set the tone. It's only offered when it would change WARN by 0.10 or more.

Nothing here changes a level by itself. Levels someone accepts on the web page are kept in `levels.json` beside the
settings file, which is never rewritten. If `warn` or `alert` is changed in the settings file afterwards, the file
wins. The nights come from the morning report (arm/morning.py), so without [report] nothing is suggested.
"""

import json
import logging
import math
import os
import statistics
import threading
import time
from datetime import datetime
from typing import Callable, Dict, Optional

log = logging.getLogger("arm.levels")

FILE = "levels.json"
NIGHTS = 3                  # good nights before there's a suggestion
NIGHT_MINUTES = 60          # guided minutes that make a night count
KEEP_NIGHTS = 10
WARN_X, ALERT_X = 1.6, 1.5  # WARN / usual RMS, ALERT / WARN
WARN_MIN, WARN_MAX = 0.60, 1.50
WORTH = 0.10                # a smaller change to WARN isn't worth asking about


def levels_path(config_path: str) -> str:
    return os.path.join(os.path.dirname(os.path.abspath(config_path)), FILE)


def _r05(v: float) -> float:
    """To the nearest 0.05, halves up."""
    return round(math.floor(v * 20 + 0.5 + 1e-9) / 20, 2)


def suggest(usual: float) -> dict:
    warn = _r05(min(max(WARN_X * usual, WARN_MIN), WARN_MAX))
    return {"warn": warn, "alert": _r05(ALERT_X * warn)}


def _num(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


class Levels:
    def __init__(self, monitors: dict, path: Optional[str], clock: Callable[[], float] = time.time):
        self.monitors = {k: m for k, m in monitors.items() if m.s.dialect != "tracker"}
        self.file = {k: [m.s.warn, m.s.alert] for k, m in self.monitors.items()}   # as in the settings file
        self.path = path
        self.clock = clock
        self.lock = threading.RLock()
        self.on_change: Optional[Callable[[dict], None]] = None
        self.data: Dict[str, dict] = self._load()
        for rid in self.monitors:
            got = self.data.setdefault(rid, {"nights": {}}).get("accepted")
            if got and got["file"] == self.file[rid]:
                self._apply(rid, got["warn"], got["alert"])
            elif got:
                log.info("[%s] the levels in the settings file changed: using those", rid)
                del self.data[rid]["accepted"]

    # --- keeping it ---------------------------------------------------------------------------

    def _load(self) -> dict:
        if not self.path or not os.path.exists(self.path):
            return {}
        try:
            with open(self.path, encoding="utf-8") as f:
                rigs = json.load(f)["rigs"]
            return {k: self._clean(v) for k, v in rigs.items() if isinstance(v, dict)}
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            log.warning("couldn't read %s (%s): using the levels in the settings file", self.path, e)
            return {}

    @staticmethod
    def _clean(v: dict) -> dict:
        """One rig's entry with only its well-formed parts: a damaged file must never set a level."""
        nights = v.get("nights") if isinstance(v.get("nights"), dict) else {}
        out: dict = {"nights": {k: n for k, n in nights.items() if _num(n) and n > 0}}
        a = v.get("accepted")
        if isinstance(a, dict) and _num(a.get("warn")) and _num(a.get("alert")) and 0 < a["warn"] < a["alert"]:
            out["accepted"] = {"warn": a["warn"], "alert": a["alert"], "file": a.get("file")}
        for k in ("since", "later"):
            if _num(v.get(k)):
                out[k] = v[k]
        return out

    def _save(self):
        if not self.path:
            return
        try:
            with open(self.path + ".new", "w", encoding="utf-8") as f:
                json.dump({"v": 1, "rigs": self.data}, f, indent=1)
            os.replace(self.path + ".new", self.path)
        except OSError as e:
            log.warning("couldn't save %s: %s", self.path, e)

    def _apply(self, rid: str, warn: float, alert: float):
        m = self.monitors[rid]
        with m.lock:
            m.s.warn, m.s.alert = warn, alert

    def _changed(self):
        if self.on_change:
            self.on_change(self.listing())

    def attach(self, on_change: Callable[[dict], None]):
        self.on_change = on_change
        self._changed()

    # --- what it suggests ---------------------------------------------------------------------

    def good_nights(self, rid: str) -> list:
        """The usual RMS of each of the last few good nights since the rig's equipment changed."""
        d = self.data[rid]
        out = []
        for night in sorted(d["nights"]):
            try:
                dusk = datetime.strptime(night, "%Y-%m-%d").replace(hour=18).timestamp()
            except ValueError:
                continue
            if dusk > d.get("since", 0):
                out.append(d["nights"][night])
        return out[-NIGHTS:]

    def usual(self, rid: str) -> Optional[float]:
        n = self.good_nights(rid)
        return round(statistics.median(n), 2) if len(n) == NIGHTS else None

    def suggestion(self, rid: str) -> Optional[dict]:
        """Levels to match how the rig guides, or None (too few nights, or what it has is about right)."""
        u = self.usual(rid)
        if u is None:
            return None
        got = suggest(u)
        return got if abs(got["warn"] - self.monitors[rid].s.warn) >= WORTH - 1e-6 else None

    def _ask(self, rid: str) -> bool:
        """Bring the suggestion up on the main page? Not if someone said Not now to about the same one."""
        got, later = self.suggestion(rid), self.data[rid].get("later")
        return bool(got) and (later is None or abs(got["warn"] - later) >= WORTH - 1e-6)

    def listing(self) -> dict:
        """For the web page."""
        with self.lock:
            return {"need": NIGHTS, "rigs": [{
                "id": rid, "warn": m.s.warn, "alert": m.s.alert, "accepted": "accepted" in self.data[rid],
                "file": {"warn": self.file[rid][0], "alert": self.file[rid][1]},
                "nights": len(self.good_nights(rid)), "usual": self.usual(rid),
                "suggested": self.suggestion(rid), "ask": self._ask(rid)} for rid, m in self.monitors.items()]}

    def note(self, rid: str) -> Optional[str]:
        """The morning report's line about this rig's levels, or None if they suit it."""
        with self.lock:
            got = self.suggestion(rid) if rid in self.monitors else None
            if not got:
                return None
            u, now = self.usual(rid), self.monitors[rid].s.warn
        text = (f"This rig usually guides at about {u:.2f}″, so WARN {got['warn']:.2f} and ALERT {got['alert']:.2f} would "
                "suit it better. To use them, open Settings → Alert levels on the monitor's page.")
        if got["warn"] > now and u >= 1.0:
            text += " That's on the high side, so it may be worth finding out why first."
        return text

    # --- what changes it ----------------------------------------------------------------------

    def add_night(self, rid: str, night: str, analysis: dict):
        """A finished night's figures (arm/report.py analyse), from the morning report."""
        median = analysis.get("median")
        if rid not in self.monitors or not median or len(analysis["per_min"]) < NIGHT_MINUTES:
            return
        with self.lock:
            nights = self.data[rid]["nights"]
            nights[night] = round(median, 3)
            for old in sorted(nights)[:-KEEP_NIGHTS]:
                del nights[old]
            self._save()
        self._changed()

    def command(self, body: dict):
        """A choice made on the web page. ValueError says what's wrong with it."""
        rid, do = body.get("rig"), body.get("do")
        if not isinstance(rid, str) or rid not in self.monitors:
            raise ValueError("no such rig")
        put = None
        with self.lock:
            d = self.data[rid]
            if do == "use":
                got = self.suggestion(rid)
                if not got or [body.get("warn"), body.get("alert")] != [got["warn"], got["alert"]]:
                    raise ValueError("the suggestion has changed: look again")
                put = [got["warn"], got["alert"]]
                d.pop("accepted", None)
                if put != self.file[rid]:
                    d["accepted"] = {"warn": put[0], "alert": put[1], "file": self.file[rid]}
                d.pop("later", None)
            elif do == "file":                  # back to the settings file's levels
                d.pop("accepted", None)
                put = self.file[rid]
                d["later"] = suggest(self.usual(rid))["warn"] if self.usual(rid) else None      # don't ask again at once
                if d["later"] is None:
                    del d["later"]
            elif do == "later":
                got = self.suggestion(rid)
                if got:
                    d["later"] = got["warn"]
            elif do == "new_kit":               # earlier nights stop counting; the recordings stay
                d["nights"], d["since"] = {}, round(self.clock())
                d.pop("later", None)
            else:
                raise ValueError("bad request")
            self._save()
        if put:
            self._apply(rid, *put)
            log.info("[%s] levels now WARN %.2f, ALERT %.2f (%s)", rid, *put,
                     "the settings file's" if do == "file" else "accepted on the web page")
        self._changed()
