"""Tests for suggested alert levels (arm/levels.py)."""

import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from arm.config import load  # noqa: E402
from arm.levels import Levels, levels_path, suggest  # noqa: E402
from arm.monitor import RigMonitor, RigSettings  # noqa: E402
from arm.web import WebHub, WebServer  # noqa: E402


def night(median, minutes=200):
    return {"median": median, "per_min": [None] * minutes}


class LevelsTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = levels_path(os.path.join(self.dir.name, "config.toml"))

    def tearDown(self):
        self.dir.cleanup()

    def make(self, warn=1.0, alert=1.5, now=0.0):
        self.m = RigMonitor(RigSettings(id="r", name="R", host="h", warn=warn, alert=alert), 0)
        return Levels({"r": self.m}, self.path, clock=lambda: now)

    def after(self, lv, *medians, start=1):
        for k, v in enumerate(medians):
            lv.add_night("r", f"2026-12-{start + k:02d}", night(v))
        return lv

    def in_force(self):
        return self.m.s.warn, self.m.s.alert

    def test_the_sum(self):
        self.assertEqual(suggest(0.50), {"warn": 0.80, "alert": 1.20})
        self.assertEqual(suggest(0.20)["warn"], 0.60)           # never tighter than this
        self.assertEqual(suggest(3.0), {"warn": 1.50, "alert": 2.25})      # nor looser

    def test_a_rig_starts_at_1_and_1_5(self):
        s = RigSettings(id="r", host="h")
        self.assertEqual((s.warn, s.alert), (1.0, 1.5))

    def test_one_level_in_the_settings_file_gives_the_other(self):
        p = os.path.join(self.dir.name, "config.toml")
        for line, want in (("alert = 0.9", (0.6, 0.9)), ("warn = 2.0", (2.0, 3.0)), ("", (1.0, 1.5))):
            with open(p, "w") as f:
                f.write(f'[rigs.r]\nhost = "h"\n{line}\n')
            r = load(p).rigs[0]
            self.assertEqual((r.warn, r.alert), want)

    def test_nothing_until_three_good_nights(self):
        lv = self.after(self.make(), 0.5, 0.5)
        self.assertIsNone(lv.suggestion("r"))
        lv.add_night("r", "2026-12-03", night(0.5, minutes=59))         # too short to count
        lv.add_night("r", "2026-12-04", {"median": None, "per_min": []})
        self.assertIsNone(lv.suggestion("r"))
        lv.add_night("r", "2026-12-05", night(0.5))
        self.assertEqual(lv.suggestion("r"), {"warn": 0.80, "alert": 1.20})
        self.assertEqual(self.in_force(), (1.0, 1.5))                   # only suggested

    def test_the_same_night_twice_counts_once(self):
        lv = self.make()
        for _ in range(3):
            lv.add_night("r", "2026-12-01", night(0.5))
        self.assertEqual(len(lv.good_nights("r")), 1)

    def test_one_cloudy_night_does_not_set_the_tone(self):
        self.assertEqual(self.after(self.make(), 0.5, 2.0, 0.5).usual("r"), 0.5)

    def test_levels_about_right_are_left_alone(self):
        lv = self.after(self.make(0.8, 1.2), 0.5, 0.5, 0.53)
        self.assertIsNone(lv.suggestion("r"))
        self.assertIsNone(lv.note("r"))

    def test_accept_survives_a_restart(self):
        lv = self.after(self.make(), 0.5, 0.5, 0.5)
        lv.command({"rig": "r", "do": "use", "warn": 0.8, "alert": 1.2})
        self.assertEqual(self.in_force(), (0.8, 1.2))
        self.assertIsNone(lv.suggestion("r"))
        self.make()
        self.assertEqual(self.in_force(), (0.8, 1.2))

    def test_the_settings_file_wins_if_changed_later(self):
        lv = self.after(self.make(), 0.5, 0.5, 0.5)
        lv.command({"rig": "r", "do": "use", "warn": 0.8, "alert": 1.2})
        lv = self.make(0.9, 1.4)
        self.assertEqual(self.in_force(), (0.9, 1.4))
        self.assertFalse(lv.listing()["rigs"][0]["accepted"])

    def test_back_to_the_settings_file(self):
        lv = self.after(self.make(), 0.5, 0.5, 0.5)
        lv.command({"rig": "r", "do": "use", "warn": 0.8, "alert": 1.2})
        lv.command({"rig": "r", "do": "file"})
        self.assertEqual(self.in_force(), (1.0, 1.5))
        x = lv.listing()["rigs"][0]
        self.assertFalse(x["ask"])                                      # not asked again straight away...
        self.assertTrue(x["suggested"])                                 # ...but still in Settings

    def test_not_now(self):
        lv = self.after(self.make(), 0.5, 0.5, 0.5)
        self.assertTrue(lv.listing()["rigs"][0]["ask"])
        lv.command({"rig": "r", "do": "later"})
        self.assertFalse(lv.listing()["rigs"][0]["ask"])
        self.after(lv, 0.4, 0.4, 0.4, start=10)                         # clearly different now: ask again
        self.assertTrue(lv.listing()["rigs"][0]["ask"])

    def test_changed_equipment_starts_afresh(self):
        import datetime
        lv = self.after(self.make(now=datetime.datetime(2026, 12, 10, 15).timestamp()), 0.5, 0.5, 0.5)
        lv.command({"rig": "r", "do": "new_kit"})
        self.after(lv, 0.5, 0.5, start=8)                               # an old report arriving late
        self.assertEqual(lv.good_nights("r"), [])
        self.after(lv, 0.9, 0.9, 0.9, start=10)                         # that evening counts
        self.assertEqual(lv.usual("r"), 0.9)

    def test_refuses_what_it_did_not_suggest(self):
        lv = self.after(self.make(), 0.5, 0.5, 0.5)
        for bad in ({"rig": "r", "do": "use", "warn": 5, "alert": 9}, {"rig": "r", "do": "x"}, {"rig": "no", "do": "use"},
                    {"rig": ["r"], "do": "use"}, {}):
            with self.assertRaises(ValueError):
                lv.command(bad)
        self.assertEqual(self.in_force(), (1.0, 1.5))

    def test_a_damaged_file_never_sets_a_level(self):
        for text in ("", "[]", '{"rigs": []}', '{"rigs": {"r": 3}}', '{"rigs": {"r": {"nights": [1], "since": "x"}}}',
                     '{"rigs": {"r": {"accepted": {"warn": 3, "alert": 1, "file": [1.0, 1.5]}}}}',
                     '{"rigs": {"r": {"accepted": {"warn": NaN, "alert": 1, "file": [1.0, 1.5]}}}}'):
            with open(self.path, "w") as f:
                f.write(text)
            lv = self.make()
            self.assertEqual(self.in_force(), (1.0, 1.5), text)
            lv.listing()

    def test_report_note(self):
        self.assertIn("WARN 0.80 and ALERT 1.20", self.after(self.make(), 0.5, 0.5, 0.5).note("r"))
        os.remove(self.path)
        self.assertIn("finding out why", self.after(self.make(), 1.1, 1.1, 1.1).note("r"))

    def test_over_the_web(self):
        lv = self.after(self.make(), 0.5, 0.5, 0.5)
        hub, stop = WebHub({"r": "R"}), threading.Event()
        web = WebServer(hub, "127.0.0.1", 0, stop, levels=lv)
        web.start()
        lv.attach(hub.set_levels)

        def post(body, kind="application/json"):
            req = urllib.request.Request(f"http://127.0.0.1:{web.port}/api/levels", data=body, headers={"Content-Type": kind})
            try:
                with urllib.request.urlopen(req, timeout=5) as r:
                    return r.status
            except urllib.error.HTTPError as e:
                return e.code
        try:
            good = json.dumps({"rig": "r", "do": "use", "warn": 0.8, "alert": 1.2}).encode()
            self.assertEqual(post(good, "text/plain"), 415)
            self.assertEqual([post(b"{"), post(b"[]"), post(b'{"rig":"r"}')], [400, 400, 400])
            self.assertEqual(post(good), 200)
            got = [m for m in hub.hello() if m["t"] == "levels"][0]["d"]["rigs"][0]
            self.assertEqual((got["warn"], got["accepted"]), (0.8, True))
        finally:
            stop.set()
            web.close()


if __name__ == "__main__":
    unittest.main()
