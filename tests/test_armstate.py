import os
import tempfile
import unittest

from arm.armstate import ARM_KEEP_S, restore, save
from arm.monitor import RigMonitor, RigSettings
from arm.tracker import TrackerMonitor


def rigs(now):
    return {"a": RigMonitor(RigSettings(id="a", host="x"), now),
            "b": RigMonitor(RigSettings(id="b", host="y"), now),
            "t": TrackerMonitor(RigSettings(id="t", dialect="tracker", host="pi"), now)}


class ArmStateTest(unittest.TestCase):
    def test_armed_rigs_stay_armed_after_a_quick_restart(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "armed.json")
            before = rigs(1000.0)
            before["a"].command("arm", 1000.0)
            before["t"].command("arm", 1000.0)
            save(path, before, 1000.0)
            after = rigs(1100.0)
            self.assertEqual(sorted(restore(path, after, 1100.0)), ["a", "t"])
            self.assertEqual([after[i].armed for i in "abt"], [True, False, True])

    def test_an_old_file_or_none_arms_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "armed.json")
            self.assertEqual(restore(path, rigs(0.0), 0.0), [])       # no file yet
            before = rigs(1000.0)
            before["a"].command("arm", 1000.0)
            save(path, before, 1000.0)
            after = rigs(1000.0 + ARM_KEEP_S + 1)
            self.assertEqual(restore(path, after, 1000.0 + ARM_KEEP_S + 1), [])
            self.assertFalse(after["a"].armed)
            with open(path, "w") as f:
                f.write("not json")
            self.assertEqual(restore(path, rigs(1001.0), 1001.0), [])

    def test_a_disarmed_rig_stays_disarmed(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "armed.json")
            before = rigs(1000.0)
            before["a"].command("arm", 1000.0)
            before["a"].command("disarm", 1010.0)
            save(path, before, 1010.0)
            after = rigs(1020.0)
            restore(path, after, 1020.0)
            self.assertFalse(after["a"].armed)


class ArmFromWebTest(unittest.TestCase):
    def test_arm_and_disarm_over_http(self):
        import json
        import threading
        import urllib.error
        import urllib.request
        from arm.web import WebHub, WebServer
        mons = rigs(1000.0)
        stop = threading.Event()
        srv = WebServer(WebHub({"a": "A"}), "127.0.0.1", 0, stop,
                        command=lambda rid, act: mons[rid].command(act, 1000.0) if rid in mons else None)
        srv.start()
        self.addCleanup(lambda: (stop.set(), srv.close()))

        def post(path, ctype="application/json"):
            req = urllib.request.Request(f"http://127.0.0.1:{srv.port}{path}", data=b"{}", method="POST",
                                         headers={"Content-Type": ctype})
            try:
                with urllib.request.urlopen(req, timeout=5) as r:
                    return r.status, json.loads(r.read())
            except urllib.error.HTTPError as e:
                return e.code, None

        self.assertEqual(post("/api/rig/a/arm"), (200, {"ok": True}))
        self.assertTrue(mons["a"].armed)
        self.assertEqual(post("/api/rig/a/disarm")[0], 200)
        self.assertFalse(mons["a"].armed)
        self.assertEqual(post("/api/rig/a/arm", "text/plain")[0], 415)     # a plain form can't do it
        self.assertFalse(mons["a"].armed)
        self.assertEqual(post("/api/rig/nope/arm")[0], 404)
        self.assertEqual(post("/api/rig/a/ack")[0], 404)
