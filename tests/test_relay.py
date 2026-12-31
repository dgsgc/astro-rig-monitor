"""Push relay: the monitor's relay client, and that every push arm/live.py makes passes the
relay's own checks (relay/worker.js, run with node when it's installed)."""

import json
import os
import shutil
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from arm.apns import DEFAULT_RELAY, RelayApns
from arm.config import IosSettings
from arm.live import LiveActivities

HERE = os.path.dirname(os.path.abspath(__file__))
WORKER = os.path.join(HERE, "..", "relay", "worker.js")


class FakeRelay(BaseHTTPRequestHandler):
    got = []
    answer = (200, {"status": 200, "reason": ""})

    def do_GET(self):
        self._reply(200, {"ok": True})

    def do_POST(self):
        FakeRelay.got.append(json.loads(self.rfile.read(int(self.headers["content-length"]))))
        self._reply(*FakeRelay.answer)

    def _reply(self, code, body):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


class ClientTest(unittest.TestCase):
    def setUp(self):
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), FakeRelay)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.relay = RelayApns(f"http://127.0.0.1:{self.srv.server_address[1]}/")
        FakeRelay.got.clear()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()

    def test_send_passes_apples_answer_back(self):
        self.relay.check()
        FakeRelay.answer = (200, {"status": 410, "reason": "Unregistered"})
        self.assertEqual(self.relay.send("ab12", {"aps": {}}, "development", 10, "alert"), (410, "Unregistered"))
        self.assertEqual(FakeRelay.got[-1], {"token": "ab12", "env": "development", "priority": 10,
                                             "push_type": "alert", "payload": {"aps": {}}})

    def test_channels(self):
        FakeRelay.answer = (200, {"status": 201, "reason": "", "channel": "abcd1234=="})
        self.assertEqual(self.relay.new_channel("development"), ("abcd1234==", ""))
        self.assertEqual(FakeRelay.got[-1], {"env": "development"})
        FakeRelay.answer = (200, {"status": 200, "reason": "", "gap": 300})
        self.assertEqual(self.relay.send_channel("abcd1234==", {"aps": {}}, priority=10), (200, ""))
        self.assertEqual(FakeRelay.got[-1], {"channel": "abcd1234==", "env": "production", "priority": 10,
                                             "push_type": "liveactivity", "payload": {"aps": {}}})
        self.assertEqual(self.relay.gap, 300)
        self.relay.delete_channel("abcd1234==")
        self.assertEqual(FakeRelay.got[-1], {"env": "production", "delete": "abcd1234=="})
        FakeRelay.answer = (404, {"error": "not found"})            # a relay from before channels
        self.assertEqual(self.relay.new_channel(), (None, "404 relay: not found"))

    def test_relay_refusal(self):
        FakeRelay.answer = (429, {"error": "slow down"})
        self.assertEqual(self.relay.send("ab12", {"aps": {}}), (429, "relay: slow down"))

    def test_unreachable(self):
        r = RelayApns("http://127.0.0.1:9/")
        self.assertEqual(r.send("ab", {"aps": {}})[0], 0)
        with self.assertRaises(ValueError):
            r.check()

    def test_defaults(self):
        self.assertEqual(RelayApns().url, DEFAULT_RELAY)
        IosSettings(enabled=True)                       # nothing needed for the relay
        with self.assertRaises(ValueError):
            IosSettings(enabled=True, key_file="k.p8")  # own key needs its IDs


class Recorder:
    def __init__(self):
        self.sent = []

    def send(self, token, payload, env="production", priority=5, push_type="liveactivity"):
        self.sent.append({"token": token, "env": env, "priority": priority, "push_type": push_type,
                          "payload": payload})
        return 200, ""


class ChannelRecorder(Recorder):
    def new_channel(self, env="production"):
        return "dHN0LXNyY2gtY2hubA==", ""

    def send_channel(self, channel, payload, env="production", priority=5):
        self.sent.append({"channel": channel, "env": env, "priority": priority, "push_type": "liveactivity",
                          "payload": payload})
        return 200, ""


@unittest.skipUnless(shutil.which("node"), "needs node")
class RelayAcceptsMonitorPushes(unittest.TestCase):
    def test_every_push_kind_passes(self):
        self.every_push_kind(Recorder())

    def test_every_push_kind_passes_with_a_channel(self):
        rec = ChannelRecorder()
        self.every_push_kind(rec)
        self.assertEqual([x["payload"]["aps"]["event"] for x in rec.sent if "channel" in x],
                         ["update", "update", "update", "end"])

    def every_push_kind(self, rec):
        d = tempfile.mkdtemp()
        now = [1000.0]
        live = LiveActivities(IosSettings(devices_file=os.path.join(d, "dev.json"), sound="warn"), rec,
                              {"a": "Refractor", "b": "Tracker"}, threading.Event(),
                              clock=lambda: now[0], start=False)
        live.register({"device": "p", "env": "development", "start_token": "aa" * 32,
                       "alert_token": "cc" * 32, "alerts": "warn"})

        def run(dt, **states):
            now[0] += dt
            live.publish("bridge/main/heartbeat", {"ts": now[0]})
            for rid, s in states.items():
                live.publish(f"rig/{rid}/state", {"state": "guiding", "ts": now[0], **s})
            live.step(now[0])

        live.publish("rig/a/trend", {"total": [None] * 10 + [0.6, 0.71, 0.58] * 10})   # the Live Activity graph
        a = {"name": "Refractor", "armed": True, "level": "ok", "screen": {"total": 0.61},
             "thresholds": {"warn": 1.0, "alert": 1.5}}
        t = {"name": "Tracker", "armed": True, "level": "ok", "kind": "tracker", "tracker": {"frames": 12, "of": 40}}
        run(5, a=a, b=t)                                            # start
        live.register({"device": "p", "activity_id": "x", "activity_token": "bb" * 32})
        run(130, a={**a, "screen": {"total": 0.9}}, b=t)                  # quiet update
        run(70, a={**a, "level": "alert", "reason_text": "Star lost for 40 s, not recovered"}, b=t)  # rise + alert
        run(70, a={**a, "armed": False, "ended": "plan"}, b={**t, "armed": False})              # finished
        run(1800, a={**a, "armed": False, "ended": "plan"}, b={**t, "armed": False})            # end
        kinds = {(x["push_type"], x["payload"]["aps"].get("event")) for x in rec.sent}
        self.assertTrue(any("trend" in r and "lim" in r for x in rec.sent
                            for r in x["payload"]["aps"].get("content-state", {}).get("rigs", [])))
        self.assertTrue({("liveactivity", "start"), ("liveactivity", "update"), ("liveactivity", "end"),
                         ("alert", None)} <= kinds, kinds)
        path = os.path.join(d, "pushes.json")
        with open(path, "w") as f:
            json.dump(rec.sent, f)
        js = ("import(process.argv[1]).then(m => { const all = JSON.parse(require('fs').readFileSync(process.argv[2]));"
              " const bad = all.map(r => m.check(r)).filter(Boolean); console.log(JSON.stringify(bad)); });")
        p = subprocess.run(["node", "-e", js, "file://" + os.path.abspath(WORKER), path],
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(json.loads(p.stdout), [])

    def test_relay_refuses_other_pushes(self):
        bad = [{"token": "ab" * 32, "env": "production", "priority": 10, "push_type": "alert",
                "payload": {"aps": {"alert": {"title": "x"}, "badge": 9}}},
               {"token": "ab" * 32, "env": "production", "priority": 10, "push_type": "background",
                "payload": {"aps": {"content-available": 1}}},
               {"token": "ab" * 32, "env": "production", "priority": 10, "push_type": "liveactivity",
                "payload": {"aps": {"event": "update", "timestamp": 1, "attributes-type": "Other",
                                    "content-state": {"rigs": [], "worst": "ok", "ts": 1}}}},
               {"channel": "dHN0LXNyY2gtY2hubA==", "env": "production", "priority": 10, "push_type": "alert",
                "payload": {"aps": {"alert": {"title": "x"}}}},
               {"channel": "dHN0LXNyY2gtY2hubA==", "token": "ab" * 32, "env": "production", "priority": 10,
                "push_type": "liveactivity",
                "payload": {"aps": {"event": "update", "timestamp": 1,
                                    "content-state": {"rigs": [], "worst": "ok", "ts": 1}}}},
               {"channel": "a\r\nb: c12345", "env": "production", "priority": 10, "push_type": "liveactivity",
                "payload": {"aps": {"event": "update", "timestamp": 1,
                                    "content-state": {"rigs": [], "worst": "ok", "ts": 1}}}}]
        js = ("import(process.argv[1]).then(m => console.log(JSON.stringify(JSON.parse(process.argv[2]).map(r => m.check(r)))));")
        p = subprocess.run(["node", "-e", js, "file://" + os.path.abspath(WORKER), json.dumps(bad)],
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertTrue(all(json.loads(p.stdout)), p.stdout)


if __name__ == "__main__":
    unittest.main()
