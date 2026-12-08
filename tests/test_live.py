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
        self.assertEqual(len(self.apns.sent), n)                # changed, but under a minute
        self.step(60)
        self.assertEqual(self.apns.sent[-1][2], 5)
        n = len(self.apns.sent)

        self.feed(a=state(name="A", level="alert", reason_text="RMS high", total=2.1))
        self.step()
        tok, aps, prio = self.apns.sent[-1]
        self.assertEqual((tok, prio, aps["alert"]["sound"]), ("bb22", 10, "default"))
        self.assertEqual(aps["alert"]["title"], "A: ALERT")

        self.feed(a=state(level="warn", reason_text="RMS high", total=1.2))
        self.step(60)
        self.assertEqual(self.apns.sent[-1][2], 5)              # falling: a quiet update

        self.feed(a=state(armed=False, ended="plan"))
        self.step()
        self.assertEqual(self.apns.sent[-1][1]["event"], "end")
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

    def test_tokens_saved(self):
        self.live.register({"device": "phone1", "activity_id": "x", "activity_token": "dd44"})
        with open(self.settings.devices_file) as f:
            self.assertEqual(json.load(f)["devices"]["phone1"]["activity"]["token"], "dd44")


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
