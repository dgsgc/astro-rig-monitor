"""iPhone Live Activity: every armed rig on the Lock Screen and in the Dynamic Island.

The Astro Rig Monitor iPhone app (ios/) gives the monitor its tokens through the web server
(POST /api/ios/register); after that the monitor pushes straight to the phone through Apple's
push service (arm/apns.py), so the phone can be anywhere.

- When the first rig is armed, the monitor starts the activity on every registered phone
  (push-to-start, iOS 17.2+). When every rig is disarmed (plan finished, dawn) the activity shows
  that for HOLD_S and is then taken off. If a rig is armed again before that, the finished one is taken
  off as the new one starts, so a row of short runs (flats, darks) leaves one panel, not one each.
  (It's kept running until then because iOS takes no more pushes for an activity that has ended.)
- Each guiding rig's row carries its last 10 minutes of total RMS (from its trend message) and its
  alert level, for a small graph on the phone; the payload stays well under Apple's 4 KB.
- Each activity the monitor starts has its own channel (Apple's broadcast pushes): the start push names
  it, the phone subscribes by itself and the updates go to the channel, so the phone needn't reach the
  monitor, and a phone that's away from home gets them too. If a channel can't be made, the monitor falls
  back to the activity's own token, which the app can only hand over on the monitor's network.
- iOS ends an activity after 8 hours, so the monitor ends it and starts a fresh one before that.
- Routine updates go at low priority, at most one every 2 minutes and only when something shown
  changes; a rig rising to WARN or ALERT goes straight away at high priority, with an alert
  (a banner) on ALERT, and on WARN only if the phone's alerts or `[ios] sound` ask for WARN.
  Every few minutes a quiet refresh moves the "stale" time on, so if the monitor stops, the
  phone shows that the figures are old instead of showing old figures as if they were live.
- An activity started by hand in the app shows every rig, armed or not, and is left for the
  owner to stop; one the monitor started is ended by the monitor.
- One panel per phone. When a newer activity takes over, the older one is ended, and an activity that has
  been replaced or ended is never taken up again when the app lists it. A phone can come back under a new
  device id (iOS gives the TestFlight and App Store apps different ones): two entries with the same token
  are one phone and become one entry. A start the phone never confirms is tried only START_TRIES times,
  as each try may put another panel on the Lock Screen that can't be updated.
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
MIN_GAP_S = 120         # routine updates at most this often (the push relay can ask for longer)
RETRY_S = 15            # an update that was refused is tried again after this, then twice as long each time ...
RETRY_MAX_S = 900       # ... up to this
CHANNEL_KEEP_S = 9 * 3600   # an ended activity's channel is deleted after this (a phone that was off still gets the end)
CHANNEL_GONE = ("BadChannelId", "ChannelNotRegistered", "InvalidChannelId")
REFRESH_S = 300         # quiet refresh, so the stale time keeps moving on
STALE_AFTER_S = 900     # the phone greys the figures if nothing arrives for this long
START_WAIT_S = 900      # a push-to-start that hasn't reported its token by then is tried again
CONFIRM_S = 120         # a start may take this long to show up on the phone
START_TRIES = 2         # ...this many starts in all, until the phone is heard from or every rig is disarmed
END_TRIES = 5           # an older activity that can't be ended is given up after this many goes
KEEP_OLD = 20           # replaced and ended activities remembered per phone
HOLD_S = 1800           # a finished activity stays on the Lock Screen this long, unless a new one starts
ATTRIBUTES_TYPE = "RigActivityAttributes"    # the Swift type name in the app; must match


TREND_KEEP = 30         # the last 10 minutes of the rig's trend (one point every 20 s)


# While guiding normally the phone shows the rig's total RMS; otherwise (idle, paused, star lost,
# closed for the weather...) the figure gives way to what's going on (the row's text).
GUIDING_STATES = {"guiding", "dithering", "settling"}


def showing_figure(s: dict) -> bool:
    if s.get("state") not in GUIDING_STATES or s.get("link") == "down":
        return False
    return s.get("level") not in ("warn", "alert") or s.get("reason") == "rms_high"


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
    elif not stale and (s.get("screen") or {}).get("total") is not None and showing_figure(s):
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
        self.thread: Optional[threading.Thread] = None
        self.devices: Dict[str, dict] = self._load()
        for d in self.devices.values():
            if not d.get("channels"):           # saved by 1.0.9 or earlier: its failed starts don't count
                d["channels"] = True
                if not d.get("activity"):
                    d.pop("starts", None)
                    d.pop("pending_start", None)
        for dev in sorted(self.devices, key=lambda k: -(self.devices[k].get("seen") or 0)):
            if dev in self.devices:
                self._one_entry(dev)          # the one heard from last stays
        if start:
            self.thread = threading.Thread(target=self._run, name="live-activity", daemon=True)
            self.thread.start()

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
            d = self.devices.setdefault(dev, {"name": "", "env": env, "start_token": None, "activity": None,
                                              "channels": True})
            d["env"] = env
            d["name"] = str(body.get("name") or d.get("name") or "")[:60]
            d["seen"] = now
            if body.get("start_token"):
                d["start_token"] = str(body["start_token"])[:200]
            if body.get("alert_token"):
                d["alert_token"] = str(body["alert_token"])[:200]
            self._one_entry(dev)
            if isinstance(body.get("active"), list):
                d.pop("starts", None)           # the app is open: it can be started again
                body = {**body, "active": [str(a)[:64] for a in body["active"]]}
                self._name_channel_activity(d, body["active"], now)
            old = next((o for o in d.get("old", []) if o["id"] == str(body.get("activity_id") or "")[:64]), None)
            if old and body.get("activity_token"):
                old["token"] = str(body["activity_token"])[:200]      # replaced or ended: only good for ending it
            elif body.get("activity_id") and body.get("activity_token") \
                    and not ((d.get("activity") or {}).get("channel") and not body.get("by_hand")):
                act = d.get("activity") or {}
                if act.get("id") != str(body["activity_id"])[:64]:
                    self._retire(d, act)
                    by_hand = bool(body.get("by_hand")) and not d.get("pending_start")
                    act = {"id": str(body["activity_id"])[:64], "started": now, "last_sent": 0, "last_key": None,
                           "last_worst": "idle", "auto": not by_hand}
                    d.pop("pending_start", None)
                    d.pop("starts", None)
                act["token"] = str(body["activity_token"])[:200]
                d["activity"] = act
                log.info("iPhone %s: Live Activity %s registered (%s)", d["name"] or dev[:8], act["id"][:8],
                         "started by the monitor" if act["auto"] else "started in the app")
            if isinstance(body.get("active"), list) and d.get("activity") \
                    and d["activity"].get("id") not in body["active"]:
                log.info("iPhone %s: Live Activity %s has gone from the phone", d["name"] or dev[:8],
                         d["activity"].get("id", "")[:8])
                # with a channel it's ended as well: the app doesn't list a panel that has gone stale
                self._retire(d, d["activity"], ended=not d["activity"].get("channel"))
                d["activity"] = None            # e.g. the app was reinstalled: start a fresh one
                d.pop("pending_start", None)
            if body.get("alerts") in ("off", "alert", "warn"):
                d["alerts"] = body["alerts"]
            if body.get("ended_activity") and (d.get("activity") or {}).get("id") == body["ended_activity"]:
                self._retire(d, d["activity"], ended=True)
                d["activity"] = None
            self._save()
            act = d.get("activity")
            return {"ok": True, "has_start_token": bool(d.get("start_token")), "alerts": d.get("alerts", "off"),
                    "activity": act["id"] if act else None, "rigs": len(self.rigs)}

    def _retire(self, d: dict, act: dict, ended: bool = False):
        """Remember an activity that's no longer the phone's current one; step() ends it unless it already has."""
        if act.get("id"):
            d["old"] = [o for o in d.get("old", []) if o["id"] != act["id"]][-(KEEP_OLD - 1):]
            o = {"id": act["id"], "token": None if ended else act.get("token"), "done": ended}
            if act.get("channel"):
                o.update(channel=act["channel"], delete_at=self.clock() + CHANNEL_KEEP_S)
            d["old"].append(o)

    def _name_channel_activity(self, d: dict, active: List[str], now: float):
        """The app lists the activities on the phone. One started with a channel hands over no token, so this
        is where its real id is learned (until then it goes by its channel), or that it isn't there any more."""
        act = d.get("activity") or {}
        if not act.get("channel") or act["id"] != act["channel"]:
            return
        known = {o["id"] for o in d.get("old", [])}
        new = [a for a in active if a not in known]
        if len(new) == 1:
            act["id"] = new[0]
        elif new or now - act["started"] < CONFIRM_S:
            active.append(act["id"])            # can't tell which it is, or it's still on its way: leave it be

    def _one_entry(self, dev: str):
        """Take in any other entry with one of this one's tokens: the same phone under an earlier device id."""
        d = self.devices[dev]
        for other, o in list(self.devices.items()):
            if other == dev or not any(d.get(k) and d.get(k) == o.get(k) for k in ("start_token", "alert_token")):
                continue
            log.info("iPhone %s: was saved twice, under an earlier id too; now one entry", d.get("name") or dev[:8])
            del self.devices[other]
            known = {x["id"] for x in d.get("old", [])}
            d["old"] = ([x for x in o.get("old", []) if x["id"] not in known] + d.get("old", []))[-KEEP_OLD:]
            theirs, mine = o.get("activity"), d.get("activity")
            if theirs and not mine:
                d["activity"] = theirs
            elif theirs and theirs.get("id") != mine.get("id"):
                self._retire(d, theirs)
            for k in ("start_token", "alert_token", "alerts", "pending_start", "starts"):
                if d.get(k) is None and o.get(k) is not None and not (k == "pending_start" and d.get("activity")):
                    d[k] = o[k]
            seen = d.setdefault("notified", {})
            for rid, rank in (o.get("notified") or {}).items():
                seen[rid] = max(rank, seen.get(rid, 0))         # already told once

    # ---- the loop

    def _run(self):
        while not self.stop.wait(STEP_S):
            try:
                self.step(self.clock())
            except Exception:
                log.exception("Live Activity step failed")
        try:
            self.close(self.clock())
        except Exception:
            log.exception("Live Activity close failed")

    def close(self, now: float):
        """The monitor is stopping: nothing would take a finished activity off later, so end it now, with
        the time it had left. One for a night still going is left alone (it's taken up again on a restart)."""
        rows = pick(self.rows(now), self.s.rows)
        with self.lock:
            devices = list(self.devices.items())
        for dev, d in devices:
            act = d.get("activity") or {}
            if "idle_since" in act and (act.get("token") or act.get("channel")):
                self._end(dev, d, act, rows, now, stay_s=max(0, HOLD_S - (now - act["idle_since"])))
        with self.lock:
            self._save()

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
            self._end_old(dev, d, now)
            if not armed:
                d.pop("starts", None)
            act = d.get("activity")
            shown = pick(armed if (act is None or act.get("auto", True)) else all_rows, self.s.rows)
            if act and (act.get("token") or act.get("channel")):
                if act.get("auto", True) and not armed:
                    shown = pick(all_rows, self.s.rows)
                    if "idle_since" not in act:
                        act.update(idle_since=now, last_sent=0)     # "Finished" goes straight away
                    if now - act["idle_since"] >= HOLD_S:
                        self._end(dev, d, act, shown, now)
                    else:
                        self._update(dev, d, act, shown, now)
                elif "idle_since" in act and armed:
                    self._end(dev, d, act, shown, now)      # a new run: a fresh panel in place of the finished one
                    self._start(dev, d, shown, now)
                elif now - act["started"] > self.s.restart_h * 3600 and armed:
                    self._end(dev, d, act, shown, now)
                    self._start(dev, d, shown, now)
                else:
                    self._update(dev, d, act, shown, now)
            elif armed and d.get("start_token") and now - d.get("pending_start", 0) > START_WAIT_S \
                    and d.get("starts", 0) < START_TRIES:
                self._start(dev, d, shown, now)
            self._notify(dev, d, all_rows)
        with self.lock:
            self._save()

    # ---- pushes

    def _send(self, d: dict, act: dict, aps: dict, priority: int):
        """To the activity's channel, or to its own token if it was started without one."""
        if act.get("channel"):
            return self.apns.send_channel(act["channel"], {"aps": aps}, d["env"], priority=priority)
        return self.apns.send(act["token"], {"aps": aps}, d["env"], priority=priority)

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
        alert = self._alert(rows)
        if self._sound(worst(rows)):
            alert["sound"] = "default"
        channel, why = None, ""
        if hasattr(self.apns, "new_channel"):
            channel, why = self.apns.new_channel(d["env"])
            if not channel:
                log.warning("iPhone %s: no channel for the Live Activity (%s); it can only be updated once the "
                            "phone has reached the monitor", d.get("name") or dev[:8], why)
        payload = {"aps": {"timestamp": int(now), "event": "start", "attributes-type": ATTRIBUTES_TYPE,
                           "attributes": {"title": "Astro Rig Monitor"},
                           "content-state": self._content(rows, now), "stale-date": int(now + STALE_AFTER_S),
                           # iOS 18+: subscribe to the channel, or hand the new activity's token to the app
                           **({"input-push-channel": channel} if channel else {"input-push-token": 1}),
                           "alert": alert}}
        status, reason = self.apns.send(d["start_token"], payload, d["env"], priority=10)
        d["pending_start"] = now
        if status == 200:
            d["starts"] = d.get("starts", 0) + 1
            log.info("iPhone %s: Live Activity started%s", d.get("name") or dev[:8], " (own channel)" if channel else "")
            if channel:
                d["activity"] = {"id": channel, "channel": channel, "started": now, "last_sent": now,
                                 "last_key": None, "last_worst": worst(rows), "auto": True}
                d.pop("pending_start", None)    # nothing to wait for
        else:
            if channel:
                self.apns.delete_channel(channel, d["env"])
            log.warning("iPhone %s: Live Activity start refused: %s %s", d.get("name") or dev[:8], status, reason)
            if status == 410 or reason in ("BadDeviceToken", "Unregistered"):
                d["start_token"] = None

    def _update(self, dev: str, d: dict, act: dict, rows: List[dict], now: float):
        key = json.dumps([(r["id"], r["look"], r["text"],
                           round(float(r["figure"]), 1) if r["figure"] and "/" not in r["figure"] else r["figure"],
                           [None if v is None else round(v, 1) for v in r.get("trend") or []])
                          for r in rows])
        w = worst(rows)
        rose = RANK[w] > RANK[act.get("last_worst", "idle")] and RANK[w] >= RANK["warn"]
        gap = now - act.get("last_sent", 0)
        if now < act.get("retry_at", 0) and not (rose and RANK[w] > act.get("refused_rank", 0)):
            return                              # the last one was refused: wait, unless this is worse news
        min_gap = max(MIN_GAP_S, getattr(self.apns, "gap", 0))
        if not rose and not (key != act.get("last_key") and gap >= min_gap) and gap < max(REFRESH_S, min_gap):
            act["last_worst"] = w if RANK[w] < RANK[act.get("last_worst", "idle")] else act.get("last_worst", w)
            return
        aps = {"timestamp": int(now), "event": "update", "content-state": self._content(rows, now),
               "stale-date": int(now + STALE_AFTER_S)}
        if rose and self._lights_up(d, w):
            aps["alert"] = self._alert(rows)
            if self._sound(w):
                aps["alert"]["sound"] = "default"
        status, reason = self._send(d, act, aps, 10 if rose else 5)
        if status == 200:
            act.update(last_sent=now, last_key=key, last_worst=w)
            act.pop("retry_at", None)
            act.pop("refused", None)
            act.pop("refused_rank", None)
        elif status == 410 or reason in ("BadDeviceToken", "Unregistered") + CHANNEL_GONE:
            log.info("iPhone %s: Live Activity has gone (%s)", d.get("name") or dev[:8], reason or status)
            self._retire(d, act, ended=True)
            d["activity"] = None
        else:
            log.warning("iPhone %s: update refused: %s %s", d.get("name") or dev[:8], status, reason)
            if rose and RANK[w] > act.get("refused_rank", 0):
                act.update(refused=0, refused_rank=RANK[w])
            act["refused"] = act.get("refused", 0) + 1
            act["retry_at"] = now + min(RETRY_S * 2 ** (act["refused"] - 1), RETRY_MAX_S)

    def _end_old(self, dev: str, d: dict, now: float):
        """Take activities that a newer one has replaced off the phone."""
        for o in d.get("old", []):
            if o.get("channel") and o.get("done") and now >= o.get("delete_at", 0):
                status, reason = self.apns.delete_channel(o["channel"], d["env"])
                if status in (200, 204) or reason in CHANNEL_GONE or o.get("delete_tries", 0) >= END_TRIES:
                    del o["channel"]
                else:
                    o["delete_tries"] = o.get("delete_tries", 0) + 1
                    o["delete_at"] = now + 3600
            if o.get("done") or not (o.get("token") or o.get("channel")):
                continue
            aps = {"timestamp": int(now), "event": "end", "content-state": self._content([], now),
                   "dismissal-date": int(now)}
            status, reason = self._send(d, o, aps, 5)
            o["tries"] = o.get("tries", 0) + 1
            if status == 200:
                log.info("iPhone %s: older Live Activity %s ended", d.get("name") or dev[:8], o["id"][:8])
            elif status != 410 and reason not in ("BadDeviceToken", "Unregistered") + CHANNEL_GONE and o["tries"] < END_TRIES:
                continue                    # try again next step
            o["done"] = True

    def _end(self, dev: str, d: dict, act: dict, rows: List[dict], now: float, stay_s: float = 0):
        aps = {"timestamp": int(now), "event": "end", "content-state": self._content(rows, now),
               "dismissal-date": int(now + stay_s)}
        status, reason = self._send(d, act, aps, 5)
        if status != 200:
            log.warning("iPhone %s: end refused: %s %s", d.get("name") or dev[:8], status, reason)
        else:
            log.info("iPhone %s: Live Activity ended", d.get("name") or dev[:8])
        self._retire(d, act, ended=status == 200)
        d["activity"] = None
        d.pop("pending_start", None)
        d.pop("starts", None)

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
