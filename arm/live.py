"""iPhone Live Activity: every armed rig on the Lock Screen and in the Dynamic Island.

The Astro Rig Monitor iPhone app (ios/) gives the monitor its tokens through the web server
(POST /api/ios/register); after that the monitor pushes straight to the phone through Apple's
push service (arm/apns.py), so the phone can be anywhere.

- When the first rig is armed, the monitor starts the activity on every registered phone
  (push-to-start, iOS 17.2+). When every rig is disarmed (plan finished, dawn) it ends it.
- Each guiding rig's row carries its last 10 minutes of total RMS (from its trend message) and its
  alert level, for a small graph on the phone; the payload stays well under Apple's 4 KB.
- iOS ends an activity after 8 hours, so the monitor ends it and starts a fresh one before that.
- Routine updates go at low priority, at most one a minute and only when something shown
  changes; a rig rising to WARN or ALERT goes straight away at high priority, with an alert
  (a banner) on ALERT, and on WARN only if the phone's alerts or `[ios] sound` ask for WARN.
  Every few minutes a quiet refresh moves the "stale" time on, so if the monitor stops, the
  phone shows that the figures are old instead of showing old figures as if they were live.
- An activity started by hand in the app shows every rig, armed or not, and is left for the
  owner to stop; one the monitor started is ended by the monitor.
- Optional ordinary notifications (Settings > Alerts in the app): when a rig goes into ALERT
  (or WARN, if chosen), the phone also gets a Time Sensitive notification that stays in
  Notification Center, once each time the rig goes bad. A Live Activity alert only lights the
  screen for a moment.

Read-only like the rest of the monitor: nothing here talks to a rig.
"""

import json
import logging
import os
import threading
import time
from typing import Dict, List, Optional

from .apns import Apns

log = logging.getLogger(__name__)

STATE_LABEL = {"guiding": "Guiding", "dithering": "Dithering", "settling": "Settling", "star_lost": "Star lost",
               "stopped": "Stopped", "paused": "Paused", "looping": "Looping", "calibrating": "Calibrating",
               "busy": "Busy", "idle": "Idle", "unknown": "No data", "imaging": "Imaging",
               "focusing": "Refocusing", "done": "Done", "error": "Error"}
RANK = {"idle": 0, "ok": 1, "warn": 2, "alert": 3, "fault": 3}
STALE_S = 30            # same as the web page: no update for 30 s = "no data"
STEP_S = 5
MIN_GAP_S = 60          # routine updates at most this often
REFRESH_S = 300         # quiet refresh, so the stale time keeps moving on
STALE_AFTER_S = 900     # the phone greys the figures if nothing arrives for this long
START_WAIT_S = 900      # a push-to-start that hasn't reported its token by then is tried again
DISMISS_S = 1800        # an ended activity stays on the Lock Screen this long
ATTRIBUTES_TYPE = "RigActivityAttributes"    # the Swift type name in the app; must match


TREND_KEEP = 30         # the last 10 minutes of the rig's trend (one point every 20 s)


def rig_row(rid: str, name: str, s: Optional[dict], beat_ts: float, now: float,
            trend: Optional[list] = None) -> dict:
    """One rig as the phone shows it. Same rules as the web page, the Mac menu bar and the tray.
    `trend` is the rig's trend message's total RMS points; guiding rigs get the last 10 minutes
    (`trend`, None for a gap) and their alert level (`lim`) for the phone's small graph."""
    s = s or {}
    armed = bool(s.get("armed"))
    stale = not s or now - (s.get("ts") or 0) > STALE_S or now - beat_ts > STALE_S
    level = s.get("level") or "idle"
    look = ("fault" if armed else "idle") if stale else (level if level in ("ok", "warn", "alert") else "idle")
    figure = None
    tr = s.get("tracker") or {}
    if not stale and s.get("kind") == "tracker" and tr.get("frame") is not None and tr.get("total"):
        figure = f"{tr['frame']}/{tr['total']}"
    elif not stale and (s.get("screen") or {}).get("total") is not None:
        figure = f"{s['screen']['total']:.2f}"
    state = s.get("state") or ""
    if not s:
        text = "Waiting for data"
    elif stale:
        text = "No data"
    elif level in ("warn", "alert") and s.get("reason_text"):
        text = s["reason_text"]
    elif s.get("link") == "down":
        text = "Rig offline"
    elif state == "busy" and s.get("task"):
        text = s["task"]
    elif not armed and s.get("ended"):
        text = "Finished" if s["ended"] == "plan" else "Finished at dawn"
    else:
        text = STATE_LABEL.get(state, state.capitalize())
    row = {"id": rid, "name": s.get("name") or name, "look": look, "figure": figure, "text": text[:40],
           "armed": armed}
    if not stale and s.get("quiet"):
        row["quiet"] = True         # red on the Lock Screen, but no banner, sound or notification
    if trend and not stale and s.get("kind") != "tracker":
        pts = [None if v is None else round(float(v), 2) for v in trend[-TREND_KEEP:]]
        if any(v is not None for v in pts):
            row["trend"] = pts
            lim = (s.get("thresholds") or {}).get("alert")
            if lim:
                row["lim"] = round(float(lim), 2)
    return row


def pick(rows: List[dict], n: int) -> List[dict]:
    """Up to n rows in config order; when there are more, the worst ones win."""
    if len(rows) <= n:
        return rows
    keep = sorted(range(len(rows)), key=lambda i: (-RANK[rows[i]["look"]], i))[:n]
    return [rows[i] for i in sorted(keep)]


def loud(rows: List[dict]) -> List[dict]:
    """The rows worth a banner, sound or notification."""
    return [r for r in rows if not r.get("quiet")]


def worst(rows: List[dict]) -> str:
    w = "idle"
    for r in rows:
        if RANK[r["look"]] > RANK[w] or (r["look"] == "fault" and RANK[w] == RANK["fault"]):
            w = r["look"]
    return w


class LiveActivities:
    def __init__(self, settings, apns: Apns, rigs: Dict[str, str], stop: threading.Event,
                 clock=time.time, start: bool = True):
        self.s = settings
        self.apns = apns
        self.rigs = rigs                      # id -> name, in config order
        self.stop = stop
        self.clock = clock
        self.lock = threading.Lock()
        self.states: Dict[str, dict] = {}
        self.trends: Dict[str, list] = {}
        self.beat_ts = 0.0
        self.path = settings.devices_file
        self.devices: Dict[str, dict] = self._load()
        if start:
            threading.Thread(target=self._run, name="live-activity", daemon=True).start()

    # ---- what the monitor publishes (same call as MqttOut.publish; see web.Tee)

    def publish(self, topic: str, payload, retain: bool = False, qos: int = 0):
        parts = topic.split("/")
        if parts[0] == "bridge" and parts[-1] == "heartbeat" and isinstance(payload, dict):
            with self.lock:
                self.beat_ts = float(payload.get("ts") or self.clock())
        elif len(parts) == 3 and parts[0] == "rig" and parts[2] == "state" and isinstance(payload, dict):
            with self.lock:
                self.states[parts[1]] = payload
        elif len(parts) == 3 and parts[0] == "rig" and parts[2] == "trend" and isinstance(payload, dict):
            with self.lock:
                self.trends[parts[1]] = list(payload.get("total") or [])

    # ---- the phone's side (POST /api/ios/register)

    def register(self, body: dict) -> dict:
        dev = str(body.get("device") or "")[:64]
        if not dev:
            raise ValueError("device missing")
        env = "development" if body.get("env") == "development" else "production"
        now = self.clock()
        with self.lock:
            d = self.devices.setdefault(dev, {"name": "", "env": env, "start_token": None, "activity": None})
            d["env"] = env
            d["name"] = str(body.get("name") or d.get("name") or "")[:60]
            d["seen"] = now
            if body.get("start_token"):
                d["start_token"] = str(body["start_token"])[:200]
            if body.get("activity_id") and body.get("activity_token"):
                act = d.get("activity") or {}
                if act.get("id") != body["activity_id"]:
                    by_hand = bool(body.get("by_hand")) and not d.get("pending_start")
                    act = {"id": str(body["activity_id"])[:64], "started": now, "last_sent": 0, "last_key": None,
                           "last_worst": "idle", "auto": not by_hand}
                    d.pop("pending_start", None)
                act["token"] = str(body["activity_token"])[:200]
                d["activity"] = act
                log.info("iPhone %s: Live Activity %s registered (%s)", d["name"] or dev[:8], act["id"][:8],
                         "started by the monitor" if act["auto"] else "started in the app")
            if isinstance(body.get("active"), list) and d.get("activity") \
                    and d["activity"].get("id") not in body["active"]:
                log.info("iPhone %s: Live Activity %s has gone from the phone", d["name"] or dev[:8],
                         d["activity"].get("id", "")[:8])
                d["activity"] = None            # e.g. the app was reinstalled: start a fresh one
                d.pop("pending_start", None)
            if body.get("alert_token"):
                d["alert_token"] = str(body["alert_token"])[:200]
            if body.get("alerts") in ("off", "alert", "warn"):
                d["alerts"] = body["alerts"]
            if body.get("ended_activity") and (d.get("activity") or {}).get("id") == body["ended_activity"]:
                d["activity"] = None
            self._save()
            act = d.get("activity")
            return {"ok": True, "has_start_token": bool(d.get("start_token")), "alerts": d.get("alerts", "off"),
                    "activity": act["id"] if act else None, "rigs": len(self.rigs)}

    # ---- the loop

    def _run(self):
        while not self.stop.wait(STEP_S):
            try:
                self.step(self.clock())
            except Exception:
                log.exception("Live Activity step failed")

    def rows(self, now: float) -> List[dict]:
        with self.lock:
            states, trends, beat = dict(self.states), dict(self.trends), self.beat_ts
        return [rig_row(rid, name, states.get(rid), beat, now, trends.get(rid)) for rid, name in self.rigs.items()]

    def step(self, now: float):
        all_rows = self.rows(now)
        armed = [r for r in all_rows if r["armed"] or r["look"] == "fault"]
        with self.lock:
            devices = list(self.devices.items())
        for dev, d in devices:
            act = d.get("activity")
            shown = pick(armed if (act is None or act.get("auto", True)) else all_rows, self.s.rows)
            if act and act.get("token"):
                if act.get("auto", True) and not armed:
                    self._end(dev, d, act, shown or pick(all_rows, self.s.rows), now)
                elif now - act["started"] > self.s.restart_h * 3600 and armed:
                    self._end(dev, d, act, shown, now, dismiss_now=True)
                    self._start(dev, d, shown, now)
                else:
                    self._update(dev, d, act, shown, now)
            elif armed and d.get("start_token") and now - d.get("pending_start", 0) > START_WAIT_S:
                self._start(dev, d, shown, now)
            self._notify(dev, d, all_rows)
        with self.lock:
            self._save()

    # ---- pushes

    def _content(self, rows: List[dict], now: float) -> dict:
        return {"rigs": [{k: r[k] for k in ("id", "name", "look", "figure", "text", "trend", "lim") if k in r}
                         for r in rows],
                "worst": worst(rows), "ts": int(now)}

    def _alert(self, rows: List[dict]) -> dict:
        bad = [r for r in rows if r["look"] in ("warn", "alert", "fault")]
        if not bad:
            return {"title": "Imaging started", "body": ", ".join(r["name"] for r in rows) or "Astro Rig Monitor"}
        r = max(bad, key=lambda r: RANK[r["look"]])
        level = {"warn": "WARN", "alert": "ALERT", "fault": "No data"}[r["look"]]
        fig = f" · {r['figure']}″" if r["figure"] and "/" not in r["figure"] else ""
        return {"title": f"{r['name']}: {level}", "body": f"{r['text']}{fig}"}

    def _notify(self, dev: str, d: dict, rows: List[dict]):
        """Ordinary notification when a rig rises into the chosen level (see the module notes)."""
        seen = d.setdefault("notified", {})
        level, token = d.get("alerts", "off"), d.get("alert_token")
        need = RANK["warn"] if level == "warn" else RANK["alert"]
        for r in rows:
            if r.get("quiet"):
                continue        # not worth a notification; a later real ALERT still gets one
            cur, old = RANK[r["look"]], seen.get(r["id"], 0)
            if level != "off" and token and cur >= need and cur > old:
                status, reason = self.apns.send(token, self._note(r), d["env"], priority=10, push_type="alert")
                if status == 410 or reason in ("BadDeviceToken", "Unregistered"):
                    log.info("iPhone %s: notifications token has gone (%s)", d.get("name") or dev[:8], reason or status)
                    d["alert_token"] = None
                elif status != 200:
                    log.warning("iPhone %s: notification refused: %s %s", d.get("name") or dev[:8], status, reason)
                    continue                # try again next step
                else:
                    log.info("iPhone %s: notified %s %s", d.get("name") or dev[:8], r["id"], r["look"])
            seen[r["id"]] = cur

    def _note(self, r: dict) -> dict:
        level = {"warn": "WARN", "alert": "ALERT", "fault": "No data"}.get(r["look"], r["look"])
        fig = f" · {r['figure']}″" if r["figure"] and "/" not in r["figure"] else ""
        return {"aps": {"alert": {"title": f"{r['name']}: {level}", "body": f"{r['text']}{fig}"},
                        "sound": "default", "interruption-level": "time-sensitive", "thread-id": r["id"]}}

    def _lights_up(self, d: dict, look: str) -> bool:
        """Whether a rise to this level shows a banner: ALERT always; WARN only if the phone's alerts
        or the [ios] sound setting ask for WARN. A rise to WARN otherwise updates the activity
        straight away, without a banner."""
        need = RANK["warn"] if "warn" in (self.s.sound, d.get("alerts")) else RANK["alert"]
        return RANK[look] >= need

    def _sound(self, look: str) -> bool:
        need = RANK["warn"] if self.s.sound == "warn" else RANK["alert"]
        return RANK[look] >= need

    def _start(self, dev: str, d: dict, rows: List[dict], now: float):
        alert = self._alert(loud(rows))
        if self._sound(worst(loud(rows))):
            alert["sound"] = "default"
        payload = {"aps": {"timestamp": int(now), "event": "start", "attributes-type": ATTRIBUTES_TYPE,
                           "attributes": {"title": "Astro Rig Monitor"},
                           "content-state": self._content(rows, now), "stale-date": int(now + STALE_AFTER_S),
                           "input-push-token": 1,     # iOS 18+: hand the new activity's token to the app
                           "alert": alert}}
        status, reason = self.apns.send(d["start_token"], payload, d["env"], priority=10)
        d["pending_start"] = now
        if status == 200:
            log.info("iPhone %s: Live Activity started", d.get("name") or dev[:8])
        else:
            log.warning("iPhone %s: Live Activity start refused: %s %s", d.get("name") or dev[:8], status, reason)
            if status == 410 or reason in ("BadDeviceToken", "Unregistered"):
                d["start_token"] = None

    def _update(self, dev: str, d: dict, act: dict, rows: List[dict], now: float):
        key = json.dumps([(r["id"], r["look"], r["text"],
                           round(float(r["figure"]), 1) if r["figure"] and "/" not in r["figure"] else r["figure"],
                           [None if v is None else round(v, 1) for v in r.get("trend") or []])
                          for r in rows])
        w, wl = worst(rows), worst(loud(rows))
        rose = RANK[w] > RANK[act.get("last_worst", "idle")] and RANK[w] >= RANK["warn"]
        loud_rose = RANK[wl] > RANK[act.get("last_loud", "idle")] and RANK[wl] >= RANK["warn"]
        gap = now - act.get("last_sent", 0)
        if not rose and not (key != act.get("last_key") and gap >= MIN_GAP_S) and gap < REFRESH_S:
            act["last_worst"] = w if RANK[w] < RANK[act.get("last_worst", "idle")] else act.get("last_worst", w)
            act["last_loud"] = wl if RANK[wl] < RANK[act.get("last_loud", "idle")] else act.get("last_loud", wl)
            return
        aps = {"timestamp": int(now), "event": "update", "content-state": self._content(rows, now),
               "stale-date": int(now + STALE_AFTER_S)}
        if loud_rose and self._lights_up(d, wl):
            aps["alert"] = self._alert(loud(rows))
            if self._sound(wl):
                aps["alert"]["sound"] = "default"
        status, reason = self.apns.send(act["token"], {"aps": aps}, d["env"], priority=10 if rose else 5)
        if status == 200:
            act.update(last_sent=now, last_key=key, last_worst=w, last_loud=wl)
        elif status == 410 or reason in ("BadDeviceToken", "Unregistered"):
            log.info("iPhone %s: Live Activity has gone (%s)", d.get("name") or dev[:8], reason or status)
            d["activity"] = None
        else:
            log.warning("iPhone %s: update refused: %s %s", d.get("name") or dev[:8], status, reason)
            act["last_sent"] = now - MIN_GAP_S + 15      # try again in about 15 s

    def _end(self, dev: str, d: dict, act: dict, rows: List[dict], now: float, dismiss_now: bool = False):
        aps = {"timestamp": int(now), "event": "end", "content-state": self._content(rows, now),
               "dismissal-date": int(now + (0 if dismiss_now else DISMISS_S))}
        status, reason = self.apns.send(act["token"], {"aps": aps}, d["env"], priority=5)
        if status != 200:
            log.warning("iPhone %s: end refused: %s %s", d.get("name") or dev[:8], status, reason)
        else:
            log.info("iPhone %s: Live Activity ended", d.get("name") or dev[:8])
        d["activity"] = None
        d.pop("pending_start", None)

    # ---- storage (tokens only; nothing secret, but no use to anyone else either)

    def _load(self) -> Dict[str, dict]:
        try:
            with open(self.path) as f:
                return json.load(f).get("devices", {})
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as e:
            log.warning("couldn't read %s: %s", self.path, e)
            return {}

    def _save(self):
        text = json.dumps({"v": 1, "devices": self.devices}, indent=1)
        if text == getattr(self, "_saved", None):
            return
        tmp = self.path + ".tmp"
        try:
            with open(tmp, "w") as f:
                f.write(text)
            os.replace(tmp, self.path)
            self._saved = text
        except OSError as e:
            log.warning("couldn't save %s: %s", self.path, e)
