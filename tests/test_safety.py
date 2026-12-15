"""An observatory closing for the weather: N.I.N.A.'s safety monitor says unsafe and the mount parks."""
import os
import tempfile
import threading
import unittest

from arm.live import LiveActivities
from arm.config import IosSettings
from arm.monitor import RigMonitor, RigSettings

INFO = {"plan": None, "filter": None, "exposure_s": None, "last_frame": None, "last_af": None}


def nina(m, now, safe=True, parked=False, up=True):
    m.set_nina({**INFO, "safety": {"safe": safe, "parked": parked}} if up else None, "2.2" if up else None, now)


def guiding_rig():
    m = RigMonitor(RigSettings(id="k", host="x", dialect="phd2", planned_stop_grace_s=300), 1000.0)
    m.command("arm", 1000.0)
    m.set_link(True, 1000.0)
    m.feed_line('{"Event":"StartGuiding"}', 1000.0)
    nina(m, 1000.0)
    return m


class SafetyTest(unittest.TestCase):
    def test_unsafe_and_parked_is_red_and_notified_once(self):
        m = guiding_rig()
        m.feed_line('{"Event":"StarLost"}', 1100.0)                 # the roof closes over the scope
        nina(m, 1105.0, safe=False)
        p = m.state_payload(1106.0)
        self.assertEqual((p["level"], p["reason"], p["reason_text"], p["notify_once"]),
                         ("alert", "unsafe", "Unsafe: parking", True))
        m.feed_line('{"Event":"GuidingStopped"}', 1150.0)
        nina(m, 1200.0, safe=False, parked=True)
        m.tick(3000.0)                                               # hours later: still unsafe, not "stopped"
        p = m.state_payload(3000.0)
        self.assertEqual((p["level"], p["reason_text"], p["notify_once"]), ("alert", "Unsafe: parked", True))

    def test_unsafe_but_not_parked_alerts(self):
        m = guiding_rig()
        nina(m, 1100.0, safe=False)
        m.tick(1350.0)
        self.assertEqual(m.reason, "unsafe")
        m.tick(1410.0)                                               # 5 min and still not parked
        p = m.state_payload(1410.0)
        self.assertEqual((p["level"], p["reason_text"], p["notify_once"]), ("alert", "Unsafe, not parked", False))

    def test_reopening_gives_the_sequence_time(self):
        m = guiding_rig()
        m.feed_line('{"Event":"GuidingStopped"}', 1100.0)
        nina(m, 1100.0, safe=False, parked=True)
        nina(m, 5000.0, safe=True, parked=True)                      # roof reopens
        m.tick(5100.0)
        self.assertEqual(m.level, "ok")                              # unpark, slew, centre, guide...
        m.tick(5310.0)
        self.assertEqual((m.level, m.reason), ("alert", "stopped"))  # ...but not started after 5 min
        m.feed_line('{"Event":"StartGuiding"}', 5320.0)
        m.tick(5321.0)
        self.assertEqual(m.level, "ok")

    def test_a_short_api_outage_keeps_the_reading(self):
        m = guiding_rig()
        nina(m, 1100.0, safe=False, parked=True)
        nina(m, 1110.0, up=False)
        m.tick(1130.0)
        self.assertEqual(m.reason, "unsafe")

    def test_no_safety_monitor_changes_nothing(self):
        m = guiding_rig()
        m.set_nina({**INFO, "safety": None}, "2.2", 1050.0)
        m.feed_line('{"Event":"StarLost"}', 1100.0)
        m.tick(1200.0)
        self.assertEqual((m.level, m.reason), ("alert", "star_lost"))


class Recorder:
    def __init__(self):
        self.sent = []

    def send(self, token, payload, env="production", priority=5, push_type="liveactivity"):
        self.sent.append((push_type, payload))
        return 200, ""


class OnceOnThePhoneTest(unittest.TestCase):
    def test_one_notification_and_the_reason_instead_of_the_figure(self):
        d = tempfile.mkdtemp()
        rec, now = Recorder(), [1000.0]
        live = LiveActivities(IosSettings(devices_file=os.path.join(d, "dev.json")), rec, {"k": "Remote"},
                              threading.Event(), clock=lambda: now[0], start=False)
        live.register({"device": "p", "env": "development", "start_token": "aa" * 32,
                       "alert_token": "cc" * 32, "alerts": "alert"})

        def run(dt, **st):
            now[0] += dt
            live.publish("bridge/main/heartbeat", {"ts": now[0]})
            live.publish("rig/k/state", {"name": "Remote", "state": "guiding", "armed": True, "ts": now[0],
                                         "screen": {"total": 0.61}, **st})
            live.step(now[0])

        def rigs():
            return [p["aps"]["content-state"]["rigs"][0] for k, p in rec.sent if k == "liveactivity"]

        run(5, level="ok")
        live.register({"device": "p", "activity_id": "x", "activity_token": "bb" * 32})
        run(70, level="ok")
        self.assertEqual(rigs()[-1]["figure"], "0.61")                 # guiding: the figure
        rec.sent.clear()
        unsafe = dict(state="busy", task="Paused by NINA", level="alert", reason="unsafe", notify_once=True)
        run(70, reason_text="Unsafe: parking", **unsafe)
        self.assertEqual([k for k, _ in rec.sent].count("alert"), 1)    # notified once
        self.assertEqual((rigs()[-1]["figure"], rigs()[-1]["text"]), (None, "Unsafe: parking"))
        rec.sent.clear()
        for _ in range(5):
            run(400, reason_text="Unsafe: parked", **unsafe)
        self.assertNotIn("alert", [k for k, _ in rec.sent])             # and not again
        self.assertTrue(all("alert" not in p["aps"] for _, p in rec.sent))
        self.assertEqual(rigs()[-1]["text"], "Unsafe: parked")


class OnceForNtfyTest(unittest.TestCase):
    def test_no_reminders(self):
        from arm.config import NotifySettings
        from arm.notify import Notifier
        now = [0.0]
        n = Notifier(NotifySettings(enabled=True, ntfy_url="http://127.0.0.1:9/t", repeat_min=10),
                     clock=lambda: now[0], start=False)
        sent = []
        n._queue = lambda *a: sent.append(a)
        n.observe("k", {"name": "Remote", "level": "ok"})
        st = {"name": "Remote", "level": "alert", "reason": "unsafe", "notify_once": True}
        n.observe("k", {**st, "reason_text": "Unsafe: parking"})
        for _ in range(6):
            now[0] += 900
            n.observe("k", {**st, "reason_text": "Unsafe: parked"})
        self.assertEqual(len(sent), 1)
        n.observe("k", {"name": "Remote", "level": "alert", "reason": "unsafe_unparked"})
        self.assertEqual(len(sent), 2)                                  # a real problem still notifies


class FigureTest(unittest.TestCase):
    def test_figure_only_while_guiding_normally(self):
        from arm.live import rig_row
        base = {"name": "R", "armed": True, "ts": 100, "screen": {"total": 0.7}, "level": "ok", "state": "guiding"}
        row = lambda **k: rig_row("r", "R", {**base, **k}, 100, 100)
        self.assertEqual(row()["figure"], "0.70")
        self.assertEqual(row(level="warn", reason="rms_high")["figure"], "0.70")
        self.assertIsNone(row(state="star_lost", level="alert", reason="star_lost", reason_text="Star lost")["figure"])
        self.assertIsNone(row(state="stopped")["figure"])
        self.assertEqual(row(state="stopped")["text"], "Stopped")


if __name__ == "__main__":
    unittest.main()
