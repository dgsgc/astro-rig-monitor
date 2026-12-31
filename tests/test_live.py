"""iPhone Live Activity: the APNs token and the start / update / end decisions, with a fake APNs."""

import base64
import json
import os
import shutil
import subprocess
import tempfile
import threading
import unittest
from types import SimpleNamespace

from arm.apns import Apns, der_to_raw
from arm.config import IosSettings
from arm.live import LiveActivities, pick, rig_row


def state(level="ok", armed=True, total=0.6, ts=1000.0, **kw):
    return {"name": kw.pop("name", "Rig"), "armed": armed, "level": level, "state": "guiding", "ts": ts,
            "screen": {"total": total}, **kw}


class FakeApns:
    def __init__(self):
        self.sent = []
        self.reply = (200, "")

    def send(self, token, payload, env="production", priority=5, push_type="liveactivity"):
        self.sent.append((token, payload["aps"], priority))
        return self.reply


@unittest.skipUnless(shutil.which("openssl"), "needs openssl")
class TokenTest(unittest.TestCase):
    def test_signature_verifies(self):
        d = tempfile.mkdtemp()
        key = os.path.join(d, "k.p8")
        subprocess.run(["openssl", "ecparam", "-name", "prime256v1", "-genkey", "-noout", "-out", key + ".ec"],
                       check=True, capture_output=True)
        subprocess.run(["openssl", "pkcs8", "-topk8", "-nocrypt", "-in", key + ".ec", "-out", key],
                       check=True, capture_output=True)
        a = Apns(key, "ABC123DEFG", "TEAM123456", "io.example.app")
        tok = a.token()
        head, body, sig = tok.split(".")
        pad = lambda s: base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))
        self.assertEqual(json.loads(pad(head)), {"alg": "ES256", "kid": "ABC123DEFG"})
        self.assertEqual(json.loads(pad(body))["iss"], "TEAM123456")
        raw = pad(sig)
        self.assertEqual(len(raw), 64)
        # Back to DER and check it with openssl against the public key.
        def der_int(b):
            b = b.lstrip(b"\0")
            if b[0] & 0x80:
                b = b"\0" + b
            return b"\x02" + bytes([len(b)]) + b
        seq = der_int(raw[:32]) + der_int(raw[32:])
        der = b"\x30" + bytes([len(seq)]) + seq
        self.assertEqual(der_to_raw(der), raw)
        pub = os.path.join(d, "pub.pem")
        subprocess.run(["openssl", "ec", "-in", key, "-pubout", "-out", pub], check=True, capture_output=True)
        sigf = os.path.join(d, "sig")
        with open(sigf, "wb") as f:
            f.write(der)
        p = subprocess.run(["openssl", "dgst", "-sha256", "-verify", pub, "-signature", sigf],
                           input=f"{head}.{body}".encode(), capture_output=True)
        self.assertIn(b"Verified OK", p.stdout)
        self.assertIs(a.token(), a.token())     # cached


class RowTest(unittest.TestCase):
    def test_rows(self):
        r = rig_row("a", "A", state(total=0.634), 1000, 1005)
        self.assertEqual((r["look"], r["figure"], r["text"]), ("ok", "0.63", "Guiding"))
        r = rig_row("a", "A", state(), 1000, 1100)
        self.assertEqual((r["look"], r["figure"], r["text"]), ("fault", None, "No data"))
        r = rig_row("a", "A", state(armed=False), 1000, 1100)
        self.assertEqual(r["look"], "idle")
        r = rig_row("a", "A", state(level="alert", reason_text="Star lost 40 s"), 1000, 1001)
        self.assertEqual((r["look"], r["text"]), ("alert", "Star lost 40 s"))

    def test_trend_for_the_graph(self):
        pts = [None] * 5 + [0.512, 0.6] * 15
        r = rig_row("a", "A", state(thresholds={"alert": 1.5}), 1000, 1001, pts)
        self.assertEqual(len(r["trend"]), 30)
        self.assertEqual((r["trend"][-2:], r["lim"]), ([0.51, 0.6], 1.5))
        self.assertNotIn("trend", rig_row("a", "A", state(), 1000, 1100, pts))            # stale: no graph
        self.assertNotIn("trend", rig_row("a", "A", state(kind="tracker"), 1000, 1001, pts))
        self.assertNotIn("trend", rig_row("a", "A", state(), 1000, 1001, [None, None]))

    def test_pick_keeps_worst(self):
        rows = [{"look": l} for l in ("ok", "ok", "alert", "ok", "warn")]
        self.assertEqual([r["look"] for r in pick(rows, 4)], ["ok", "ok", "alert", "warn"])


class LiveTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp()
        self.settings = IosSettings(devices_file=os.path.join(d, "dev.json"))
        self.apns = FakeApns()
        self.now = 1000.0
        self.live = LiveActivities(self.settings, self.apns, {"a": "A", "b": "B"}, threading.Event(),
                                   clock=lambda: self.now, start=False)
        self.live.register({"device": "phone1", "env": "development", "start_token": "aa11"})

    def feed(self, **states):
        self.live.publish("bridge/main/heartbeat", {"ts": self.now})
        for rid, s in states.items():
            self.live.publish(f"rig/{rid}/state", {**s, "ts": self.now})

    def step(self, dt=5):
        self.now += dt
        self.live.publish("bridge/main/heartbeat", {"ts": self.now})
        for rid, s in list(self.live.states.items()):
            self.live.states[rid] = {**s, "ts": self.now}
        self.live.step(self.now)

    def test_night(self):
        self.feed(a=state(armed=False), b=state(armed=False))
        self.step()
        self.assertEqual(self.apns.sent, [])                    # nothing armed: nothing happens

        self.feed(a=state(name="A"), b=state(armed=False))
        self.step()
        tok, aps, prio = self.apns.sent[-1]
        self.assertEqual((tok, aps["event"], prio), ("aa11", "start", 10))
        self.assertEqual([r["id"] for r in aps["content-state"]["rigs"]], ["a"])   # armed rigs only
        self.assertEqual(aps["attributes-type"], "RigActivityAttributes")
        self.assertNotIn("sound", aps["alert"])

        self.step()
        self.assertEqual(len(self.apns.sent), 1)                # waiting for the activity's token
        self.live.register({"device": "phone1", "activity_id": "act1", "activity_token": "bb22"})
        self.assertTrue(self.live.devices["phone1"]["activity"]["auto"])

        self.step()
        self.assertEqual(self.apns.sent[-1][1]["event"], "update")
        n = len(self.apns.sent)
        self.feed(a=state(total=0.62))
        self.step()
        self.assertEqual(len(self.apns.sent), n)                # same at 0.1″: nothing sent
        self.feed(a=state(total=0.9))
        self.step()
        self.assertEqual(len(self.apns.sent), n)                # just changed
        self.step(60)
        self.assertEqual(len(self.apns.sent), n)                # changed, but under two minutes
        self.step(60)
        self.assertEqual(self.apns.sent[-1][2], 5)
        n = len(self.apns.sent)

        self.feed(a=state(name="A", level="alert", reason_text="RMS high", total=2.1))
        self.step()
        tok, aps, prio = self.apns.sent[-1]
        self.assertEqual((tok, prio, aps["alert"]["sound"]), ("bb22", 10, "default"))
        self.assertEqual(aps["alert"]["title"], "A: ALERT")

        self.feed(a=state(level="warn", reason_text="RMS high", total=1.2))
        self.step(120)
        self.assertEqual(self.apns.sent[-1][2], 5)              # falling: a quiet update

        self.feed(a=state(armed=False, ended="plan"))
        self.step()
        aps = self.apns.sent[-1][1]
        self.assertEqual((aps["event"], aps["content-state"]["rigs"][0]["text"]), ("update", "Finished"))
        self.step(1700)
        self.assertEqual(self.apns.sent[-1][1]["event"], "update")
        self.step(100)
        aps = self.apns.sent[-1][1]
        self.assertEqual((aps["event"], aps["dismissal-date"]), ("end", int(self.now)))
        self.assertIsNone(self.live.devices["phone1"]["activity"])

    def test_trend_goes_in_the_push(self):
        self.feed(a=state(name="A", thresholds={"alert": 1.5}), b=state(armed=False))
        self.live.publish("rig/a/trend", {"v": 1, "total": [0.5, None, 0.7]})
        self.step()
        rig = self.apns.sent[-1][1]["content-state"]["rigs"][0]
        self.assertEqual((rig["trend"], rig["lim"]), ([0.5, None, 0.7], 1.5))
        self.assertLess(len(json.dumps({"aps": self.apns.sent[-1][1]})), 4096)

    def test_rise_to_warn_no_banner_unless_asked(self):
        self.feed(a=state(name="A"))
        self.step()
        self.live.register({"device": "phone1", "activity_id": "act1", "activity_token": "bb22"})
        self.step()
        self.feed(a=state(name="A", level="warn", reason_text="RMS high", total=1.2))
        self.step()
        tok, aps, prio = self.apns.sent[-1]
        self.assertEqual((tok, prio), ("bb22", 10))             # straight away ...
        self.assertNotIn("alert", aps)                          # ... but no banner on WARN
        self.feed(a=state(name="A", level="alert", reason_text="RMS high", total=2.1))
        self.step()
        self.assertEqual(self.apns.sent[-1][1]["alert"]["title"], "A: ALERT")
        self.feed(a=state(name="A", level="ok"))
        self.step(60)
        self.live.register({"device": "phone1", "alerts": "warn"})
        self.feed(a=state(name="A", level="warn", reason_text="RMS high", total=1.2))
        self.step()
        self.assertEqual(self.apns.sent[-1][1]["alert"]["title"], "A: WARN")   # the phone asked for WARN

    def test_warn_sound_setting_and_dead_token(self):
        self.live.s.sound = "warn"
        self.feed(a=state(level="warn", reason_text="RMS high"))
        self.step()
        self.assertEqual(self.apns.sent[-1][1]["alert"]["sound"], "default")
        self.apns.reply = (410, "Unregistered")
        self.step(1000)
        self.assertIsNone(self.live.devices["phone1"]["start_token"])

    def test_restart_before_eight_hours(self):
        self.feed(a=state())
        self.step()
        self.live.register({"device": "phone1", "activity_id": "act1", "activity_token": "bb22"})
        self.step(7.6 * 3600)
        events = [s[1]["event"] for s in self.apns.sent[-2:]]
        self.assertEqual(events, ["end", "start"])

    def test_started_by_hand_shows_all_and_stays(self):
        self.live.register({"device": "phone1", "activity_id": "h1", "activity_token": "cc33", "by_hand": True})
        self.feed(a=state(armed=False), b=state(armed=False))
        self.step()
        aps = self.apns.sent[-1][1]
        self.assertEqual(aps["event"], "update")
        self.assertEqual(len(aps["content-state"]["rigs"]), 2)

    def test_app_reports_activity_gone(self):
        self.live.register({"device": "phone1", "activity_id": "x", "activity_token": "dd44"})
        self.live.register({"device": "phone1", "active": ["x"]})
        self.assertIsNotNone(self.live.devices["phone1"]["activity"])
        self.live.register({"device": "phone1", "active": []})
        self.assertIsNone(self.live.devices["phone1"]["activity"])

    # --- one entry and one panel per phone

    def night(self):
        self.feed(a=state(name="A"))
        self.step()

    def events(self, tok=None):
        return [s[1]["event"] for s in self.apns.sent if tok is None or s[0] == tok]

    def act(self, name, dev="phone1", **kw):
        self.live.register({"device": dev, "activity_id": name, "activity_token": "tok-" + name, **kw})

    def test_same_phone_under_a_new_id_is_one_entry(self):
        self.live.register({"device": "phone1", "alert_token": "ee55", "alerts": "alert"})
        self.live.register({"device": "phone2", "start_token": "aa11", "alert_token": "ee55", "alerts": "alert"})
        self.assertEqual(list(self.live.devices), ["phone2"])
        self.night()
        self.act("one", "phone2")
        for _ in range(200):                                    # used to start another every 15 min
            self.step(60)
        self.assertEqual(self.events("aa11"), ["start"])
        self.feed(a=state(name="A", level="alert", reason_text="Star lost"))
        self.step()
        self.assertEqual(len([s for s in self.apns.sent if s[0] == "ee55"]), 1)       # told once, not twice

    def test_new_id_keeps_the_running_activity(self):
        self.night()
        self.act("one")
        self.live.register({"device": "phone2", "start_token": "aa11"})
        self.assertEqual(self.live.devices["phone2"]["activity"]["id"], "one")
        self.step(1000)
        self.assertEqual(self.events("aa11"), ["start"])

    def test_two_phones_stay_two(self):
        self.live.register({"device": "phone2", "start_token": "other", "alert_token": "x"})
        self.live.register({"device": "phone3"})                # no tokens yet: matches nobody
        self.assertEqual(len(self.live.devices), 3)

    def test_duplicates_in_a_saved_file_are_joined(self):
        with open(self.settings.devices_file, "w") as f:
            json.dump({"v": 1, "devices": {
                "old": {"name": "P", "env": "production", "start_token": "aa11", "activity": None, "seen": 1},
                "new": {"name": "P", "env": "production", "start_token": "aa11", "seen": 2, "activity": {
                    "id": "one", "token": "t", "started": 1, "last_sent": 0, "auto": True}}}}, f)
        live = LiveActivities(self.settings, self.apns, {"a": "A"}, threading.Event(), start=False)
        self.assertEqual(list(live.devices), ["new"])
        self.assertEqual(live.devices["new"]["activity"]["id"], "one")

    def test_newer_activity_takes_over_and_the_older_is_ended(self):
        self.night()
        self.act("one")
        self.act("two")
        self.act("one")                                         # the app lists every one it has
        self.assertEqual(self.live.devices["phone1"]["activity"]["id"], "two")
        self.step()
        self.assertEqual((self.events("tok-one"), self.events("tok-two")), (["end"], ["update"]))
        self.act("one")
        self.step(400)
        self.assertEqual((self.events("tok-one"), self.events("tok-two")), (["end"], ["update", "update"]))

    def test_older_activity_that_cannot_be_ended_is_given_up(self):
        self.night()
        self.act("one")
        self.act("two")
        self.apns.reply = (500, "InternalServerError")
        for _ in range(20):
            self.step(1)
        self.assertEqual(self.events("tok-one").count("end"), 5)

    def test_ended_activity_is_not_taken_up_again(self):
        self.night()
        self.act("one")
        self.feed(a=state(armed=False, ended="plan"))
        self.step()
        self.step(1800)
        self.act("one")                                         # still on the Lock Screen for a while
        self.assertIsNone(self.live.devices["phone1"]["activity"])

    def test_unconfirmed_start_is_not_repeated_all_night(self):
        self.night()
        for _ in range(50):
            self.step(1000)
        self.assertEqual(self.events(), ["start"] * 2)
        self.live.register({"device": "phone1", "active": []})  # the app was opened
        self.step(1000)
        self.assertEqual(self.events(), ["start"] * 3)
        self.step(1000)
        self.step(1000)
        self.feed(a=state(armed=False))
        self.step()
        self.feed(a=state())                                    # the next night
        self.step(1000)
        self.assertEqual(self.events(), ["start"] * 5)

    def test_tokens_saved(self):
        self.live.register({"device": "phone1", "activity_id": "x", "activity_token": "dd44"})
        with open(self.settings.devices_file) as f:
            self.assertEqual(json.load(f)["devices"]["phone1"]["activity"]["token"], "dd44")


class ChannelApns(FakeApns):
    """One that can make channels, as Apple's service and the push relay do."""
    def __init__(self):
        super().__init__()
        self.made, self.deleted, self.why = [], [], ""

    def new_channel(self, env="production"):
        if self.why:
            return None, self.why
        self.made.append(f"chan-{len(self.made) + 1}")
        return self.made[-1], ""

    def send_channel(self, channel, payload, env="production", priority=5):
        self.sent.append((channel, payload["aps"], priority))
        return self.reply

    def delete_channel(self, channel, env="production"):
        self.deleted.append(channel)
        return 204, ""


class ChannelTest(LiveTest):
    """Away from home: the phone never reaches the monitor, and still gets its updates. (Runs the tests
    above as well, where they don't depend on the activity's own token.)"""
    def setUp(self):
        super().setUp()
        self.apns = self.live.apns = ChannelApns()

    def to(self, ch):
        return [a["event"] for t, a, p in self.apns.sent if t == ch]

    def test_updates_without_hearing_from_the_phone(self):
        self.night()
        tok, aps, _ = self.apns.sent[-1]
        self.assertEqual((tok, aps["event"], aps["input-push-channel"]), ("aa11", "start", "chan-1"))
        self.assertNotIn("input-push-token", aps)
        for i in range(100):
            self.feed(a=state(name="A", total=0.5 + (i % 5) / 5))
            self.step(120)
        self.assertEqual(self.to("aa11"), ["start"])            # one panel, however long it takes
        self.assertEqual(self.to("chan-1"), ["update"] * 100)
        self.feed(a=state(name="A", level="alert", reason_text="Star lost"))
        self.step()
        self.assertEqual((self.apns.sent[-1][0], self.apns.sent[-1][2]), ("chan-1", 10))
        self.feed(a=state(armed=False, ended="plan"))
        self.step()
        self.assertEqual(self.to("chan-1")[-1], "update")
        self.step(1800)
        self.assertEqual(self.to("chan-1")[-1], "end")
        self.assertEqual(self.apns.deleted, [])                 # kept for a phone that's off just now
        self.step(10 * 3600)
        self.step()
        self.assertEqual(self.apns.deleted, ["chan-1"])

    def test_fresh_one_before_eight_hours_has_its_own_channel(self):
        self.night()
        self.step(7.6 * 3600)
        self.assertEqual([(s[0], s[1]["event"]) for s in self.apns.sent[-2:]], [("chan-1", "end"), ("aa11", "start")])
        self.assertEqual(self.apns.sent[-1][1]["input-push-channel"], "chan-2")
        self.step(300)
        self.assertEqual(self.to("chan-2"), ["update"])

    def on_the_phone(self):
        """Channels of the panels still on the Lock Screen: started, and not ended with a time that has passed."""
        up = []
        for t, a, _ in self.apns.sent:
            if a["event"] == "start":
                up.append(a["input-push-channel"])
            elif a["event"] == "end" and a["dismissal-date"] <= self.now:
                up.remove(t)
        return up

    def test_short_runs_one_after_another_leave_one_panel(self):
        for run in range(7):                                        # flats, flat darks, darks ...
            self.feed(a=state(name="A"))
            self.step()
            self.assertEqual(self.on_the_phone(), [f"chan-{run + 1}"])
            self.step(20)
            self.feed(a=state(name="A", armed=False, ended="plan"))
            self.step()
            self.assertEqual(self.apns.sent[-1][1]["content-state"]["rigs"][0]["text"], "Finished")
            self.step(400)
            self.assertEqual(self.on_the_phone(), [f"chan-{run + 1}"])
        self.step(1800)
        self.assertEqual(self.on_the_phone(), [])
        n = len(self.apns.sent)
        self.step(3600)
        self.assertEqual(len(self.apns.sent), n)                    # and that's the end of it

    def test_stopping_the_monitor(self):
        self.night()
        self.live.close(self.now)
        self.assertEqual(self.to("chan-1"), [])                     # a night still going: left for the restart
        self.feed(a=state(name="A", armed=False, ended="plan"))
        self.step()
        self.step(600)
        self.live.close(self.now)
        aps = self.apns.sent[-1][1]
        self.assertEqual((aps["event"], aps["dismissal-date"] - int(self.now)), ("end", 1200))

    def test_finished_panel_is_known_after_a_restart(self):
        self.night()
        self.feed(a=state(name="A", armed=False, ended="plan"))
        self.step()
        states = dict(self.live.states)
        self.live = LiveActivities(self.settings, self.apns, {"a": "A", "b": "B"}, threading.Event(),
                                   clock=lambda: self.now, start=False)
        self.live.states = states
        self.step(1800)
        self.assertEqual(self.on_the_phone(), [])

    def test_opening_the_app_at_home(self):
        self.night()
        self.live.register({"device": "phone1", "active": []})      # still on its way
        self.assertIsNotNone(self.live.devices["phone1"]["activity"])
        self.live.register({"device": "phone1", "active": ["real"]})
        self.assertEqual(self.live.devices["phone1"]["activity"]["id"], "real")
        self.act("real")                                            # a token it doesn't need
        self.step(300)
        self.assertEqual((self.to("aa11"), self.to("chan-1"), self.to("tok-real")), (["start"], ["update"], []))
        self.live.register({"device": "phone1", "active": []})      # gone, or stale: ended, and a fresh one
        self.step()
        self.assertEqual((self.to("aa11"), self.to("chan-1")), (["start"] * 2, ["update", "end"]))

    def test_started_by_hand_takes_over(self):
        self.night()
        self.act("hand", by_hand=True)
        self.assertFalse(self.live.devices["phone1"]["activity"]["auto"])
        self.step()
        self.assertEqual((self.to("chan-1"), self.to("tok-hand")), (["end"], ["update"]))

    def test_no_channel_falls_back_to_the_token(self):
        self.apns.why = "400 BroadcastFeatureNotEnabled"
        self.night()
        self.assertEqual(self.apns.sent[-1][1]["input-push-token"], 1)
        self.act("one")
        self.step()
        self.assertEqual(self.to("tok-one"), ["update"])

    def test_refused_start_leaves_no_channel(self):
        self.apns.reply = (500, "InternalServerError")
        self.night()
        self.assertEqual((self.apns.deleted, self.live.devices["phone1"]["activity"]), (["chan-1"], None))

    def test_relay_busy(self):
        self.night()
        self.apns.reply = (429, "relay: slow down")
        for i in range(720):                                        # an hour
            self.feed(a=state(name="A", total=0.5 + (i % 5) / 5))
            self.step()
        self.assertLess(len(self.to("chan-1")), 12)                 # eases off
        n = len(self.apns.sent)
        self.feed(a=state(name="A", level="alert", reason_text="Star lost"))
        self.step()
        self.assertEqual(len(self.apns.sent), n + 1)                # an ALERT is tried straight away
        self.apns.reply = (200, "")
        self.step(15)
        self.assertEqual(self.apns.sent[-1][1]["alert"]["title"], "A: ALERT")

    def test_relay_asks_for_fewer(self):
        self.night()
        self.apns.gap = 600
        for i in range(60):
            self.feed(a=state(name="A", total=0.5 + (i % 5) / 5))
            self.step(60)
        self.assertEqual(len(self.to("chan-1")), 6)

    def test_first_start_after_updating_from_an_older_version(self):
        with open(self.settings.devices_file, "w") as f:
            json.dump({"v": 1, "devices": {"p": {"name": "P", "env": "production", "start_token": "aa11",
                                                 "activity": None, "pending_start": self.now, "starts": 2}}}, f)
        self.live = LiveActivities(self.settings, self.apns, {"a": "A"}, threading.Event(),
                                   clock=lambda: self.now, start=False)
        self.night()
        self.assertEqual(self.to("aa11"), ["start"])

    # these are about the activity's own token, the way without a channel
    test_night = test_rise_to_warn_no_banner_unless_asked = test_new_id_keeps_the_running_activity = None
    test_newer_activity_takes_over_and_the_older_is_ended = None
    test_older_activity_that_cannot_be_ended_is_given_up = test_ended_activity_is_not_taken_up_again = None
    test_unconfirmed_start_is_not_repeated_all_night = test_warn_sound_setting_and_dead_token = None


class AlertNotificationTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp()
        self.apns = FakeApns()
        self.now = 1000.0
        self.live = LiveActivities(IosSettings(devices_file=os.path.join(d, "dev.json")), self.apns, {"a": "A"},
                                   threading.Event(), clock=lambda: self.now, start=False)

    def run_with(self, **s):
        self.now += 5
        self.live.publish("bridge/main/heartbeat", {"ts": self.now})
        self.live.publish("rig/a/state", {**state(name="A", **s), "ts": self.now})
        self.live.step(self.now)
        return [x for x in self.apns.sent if "interruption-level" in x[1]]

    def test_off_by_default_then_once_per_rise(self):
        self.live.register({"device": "p", "alert_token": "ee55"})
        self.assertEqual(self.run_with(level="alert", reason_text="Star lost"), [])     # not switched on
        self.live.register({"device": "p", "alerts": "alert"})
        self.run_with(level="ok")
        sent = self.run_with(level="alert", reason_text="Star lost")
        self.assertEqual(len(sent), 1)
        tok, aps, prio = sent[0]
        self.assertEqual((tok, prio, aps["alert"]["title"], aps["sound"]), ("ee55", 10, "A: ALERT", "default"))
        self.assertEqual(len(self.run_with(level="alert", reason_text="Star lost")), 1)  # still red: no repeat
        self.run_with(level="warn", reason_text="RMS high")
        self.assertEqual(len(self.run_with(level="warn", reason_text="RMS high")), 1)   # WARN not chosen
        self.assertEqual(len(self.run_with(level="alert", reason_text="RMS high")), 2)  # red again

    def test_warn_choice(self):
        self.live.register({"device": "p", "alert_token": "ee55", "alerts": "warn"})
        self.assertEqual(len(self.run_with(level="warn", reason_text="RMS high")), 1)
        self.assertEqual(len(self.run_with(level="alert", reason_text="RMS high")), 2)  # worse still: again


class WebTest(unittest.TestCase):
    def test_register_endpoint(self):
        import urllib.request
        from arm.web import WebHub, WebServer
        got = []
        ios = SimpleNamespace(register=lambda b: got.append(b) or {"ok": True})
        stop = threading.Event()
        w = WebServer(WebHub({"a": "A"}), "127.0.0.1", 0, stop, ios=ios)
        w.start()
        try:
            req = urllib.request.Request(f"http://127.0.0.1:{w.port}/api/ios/register",
                                         data=json.dumps({"device": "p"}).encode(), method="POST")
            with urllib.request.urlopen(req, timeout=5) as r:
                self.assertEqual(json.load(r), {"ok": True})
            self.assertEqual(got, [{"device": "p"}])
        finally:
            w.close()


if __name__ == "__main__":
    unittest.main()
