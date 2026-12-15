import unittest

from arm.monitor import RigMonitor, RigSettings
from arm.nina import TS_REFRESH_S, TS_RESCAN_S, NinaHistory, TargetScheduler, frame, nina_base, parse_time, plan_counts, ts_base


def entry(t, target="M42", flt="Ha", exp=300, kind="LIGHT"):
    return {"ImageType": kind, "Date": t, "TargetName": target, "Filter": flt, "ExposureTime": exp,
            "HFR": 1.9175605, "Stars": 8062}


class NinaTest(unittest.TestCase):
    def test_parse_time(self):
        self.assertEqual(parse_time("2026-12-09T00:22:00.0677950+02:00"), parse_time("2026-12-08T22:22:00.067795Z"))
        self.assertIsNone(parse_time("2026-12-09T00:22:00"))      # no zone: not trusted
        self.assertIsNone(parse_time(None))

    def test_base(self):
        self.assertEqual(nina_base("http://pc:1888/"), "http://pc:1888/v2/api")
        self.assertEqual(nina_base("http://pc:1888/v2/api"), "http://pc:1888/v2/api")
        with self.assertRaises(ValueError):
            nina_base("pc:1888")

    def test_frames_and_tonight(self):
        self.assertIsNone(frame(entry("2026-12-09T00:00:00+02:00", kind="FLAT")))
        h = NinaHistory()
        old = "2026-12-07T23:00:00+02:00"
        h.add([entry(old, "LBN 406", "LUM", 120)] +
              [entry(f"2026-12-09T00:{m:02d}:00+02:00", "Panel 10", "RED", 180) for m in range(0, 9, 3)] +
              [entry(f"2026-12-09T00:{m:02d}:00+02:00", "Panel 11", "BLUE", 180) for m in range(10, 30, 3)])
        now = parse_time("2026-12-09T00:31:00+02:00")
        info = h.info(now)
        self.assertEqual(info["plan"]["target"], "Panel 11")
        self.assertEqual((info["plan"]["target_done"], info["plan"]["done"], info["plan"]["targets"]), (7, 10, 2))
        self.assertIsNone(info["plan"]["target_total"])
        self.assertEqual((info["filter"], info["exposure_s"]), ("BLUE", 180.0))
        self.assertEqual((info["last_frame"]["hfr"], info["last_frame"]["stars"]), (1.92, 8062))
        self.assertIsNone(h.info(now + 24 * 3600)["plan"])          # nothing tonight

    def test_last_af(self):
        h = NinaHistory()
        h.set_af({"Timestamp": "2026-12-08T23:08:51.3878306+02:00", "Filter": "LUM",
                  "CalculatedFocusPoint": {"Position": 7443.42, "Value": 1.4629}})
        self.assertEqual((h.last_af["position"], h.last_af["hfr"], h.last_af["filter"]), (7443, 1.46, "LUM"))

    def test_in_the_state_message(self):
        s = RigSettings(id="n", dialect="phd2", host="pc", nina_url="http://pc:1888")
        m = RigMonitor(s, 1000.0)
        h = NinaHistory()
        h.add([entry("2026-12-09T00:10:00+02:00")])
        m.set_nina(h.info(parse_time("2026-12-09T00:20:00+02:00")), "2.2.15.4", 1000.0)
        app = m.state_payload(1000.0)["app"]
        self.assertEqual((app["source"], app["link"], app["plan"]["target"], app["filter"]), ("nina", "up", "M42", "Ha"))
        m.set_nina(None, None, 1030.0)
        app = m.state_payload(1030.0)["app"]
        self.assertEqual((app["link"], app["plan"]["target"]), ("down", "M42"))   # keeps what it last knew
        with self.assertRaises(ValueError):
            RigSettings(id="a", dialect="asiair", host="x", nina_url="http://pc:1888")


def ep(flt, want, got):
    return {"FilterName": flt, "Exposure": 180, "Desired": want, "Acquired": got, "Accepted": 0}


class FakeTS:
    """Target Scheduler's API as seen in a real one (5.9.6.1), with the calls counted."""
    def __init__(self):
        self.calls = []
        self.targets = {
            "p1": [{"Name": "CG13 Bran 11", "Active": True,
                    "ExposurePlan": [ep("LUM", 120, 28), ep("RED", 40, 28), ep("GREEN", 40, 27), ep("BLUE", 40, 26)]}],
            "p2": [{"Name": "Gum 12 Panel 1", "Active": True, "ExposurePlan": []},
                   {"Name": "Gum 12 Panel 4", "Active": True, "ExposurePlan": [ep("OIII", 60, 63), ep("Ha", 60, 35)]}],
            "p3": [{"Name": "Centaurus A", "Active": True, "ExposurePlan": [ep("LUM", 10, 1)]}],
        }

    def __call__(self, path):
        self.calls.append(path)
        if path == "/profiles":
            return [{"Id": "old", "Name": "Old", "Active": False}, {"Id": "prof", "Name": "Main", "Active": True}]
        if path == "/profiles/prof/projects":
            return [{"Id": "p1", "State": "Active"}, {"Id": "p2", "State": "Active"}, {"Id": "p3", "State": "Inactive"}]
        return self.targets[path.split("/")[2]]


class TargetSchedulerTest(unittest.TestCase):
    def test_counts(self):
        self.assertEqual(plan_counts([ep("OIII", 60, 63), ep("Ha", 60, 35)]), (95, 120))   # extra frames don't count
        self.assertIsNone(plan_counts([]))
        self.assertEqual(ts_base("http://pc:8188/"), "http://pc:8188/ts/v0")

    def test_lookup_by_name(self):
        api = FakeTS()
        ts = TargetScheduler(api)
        self.assertEqual(ts.lookup("CG13 Bran 11", 0.0), (109, 240))
        self.assertEqual(ts.lookup("gum 12  panel 4", 1.0), (95, 120))       # spaces and case don't matter
        self.assertIsNone(ts.lookup("Gum 12 Panel 1", 2.0))                   # no exposure plan
        n = len(api.calls)
        self.assertIsNone(ts.lookup("Centaurus A", 3.0))                     # inactive project: not read
        self.assertIsNone(ts.lookup("M 42", 4.0))                            # unknown: no rescan yet
        self.assertEqual(len(api.calls), n)
        api.targets["p1"][0]["ExposurePlan"][2]["Acquired"] = 28
        self.assertEqual(ts.lookup("CG13 Bran 11", 10.0), (109, 240))       # not re-read yet
        self.assertEqual(ts.lookup("CG13 Bran 11", TS_REFRESH_S + 1), (110, 240))
        self.assertEqual(api.calls[-1], "/projects/p1/targets")              # only its own project
        ts.lookup("M 42", TS_RESCAN_S + 1)
        self.assertEqual(api.calls[-1], "/projects/p2/targets")              # a full rescan

    def test_progress_in_the_plan(self):
        h = NinaHistory()
        h.add([entry("2026-12-09T00:10:00+02:00", "CG13 Bran 11", "GREEN", 180)])
        p = h.info(parse_time("2026-12-09T00:20:00+02:00"), (109, 240))["plan"]
        self.assertEqual((p["target_done"], p["target_total"], p["done"]), (109, 240, 1))
        with self.assertRaises(ValueError):
            RigSettings(id="n", dialect="phd2", host="pc", ts_url="http://pc:8188")   # needs nina_url
        RigSettings(id="n", dialect="phd2", host="pc", nina_url="http://pc:1888", ts_url="http://pc:8188")


class SubPreviewTest(unittest.TestCase):
    def test_once_per_new_frame_and_served(self):
        import time
        from unittest import mock
        from datetime import datetime, timezone
        from arm.nina import NinaReader
        from arm.web import WebHub

        m = RigMonitor(RigSettings(id="remote", host="h", dialect="phd2", nina_url="http://pc:1888"), 1000.0)
        hub = WebHub({"remote": "Remote"})
        r = NinaReader(m, None, on_sub=hub.set_sub)
        iso = lambda t: datetime.fromtimestamp(t, timezone.utc).isoformat()
        now = time.time()
        r.hist.add([entry(iso(now - 900), kind="FLAT"), entry(iso(now - 600)), entry(iso(now - 60))], 0)

        class Resp:
            headers = {"Content-Type": "image/jpeg"}
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self, n): return b"\xff\xd8jpeg"
        urls = []
        with mock.patch("urllib.request.urlopen", lambda req, timeout: urls.append(req.full_url) or Resp()):
            r._sub()
            r._sub()                                    # same frame: not fetched again
        self.assertEqual(len(urls), 1)
        self.assertIn("/v2/api/image/2?", urls[0])      # history index of the newest light frame
        self.assertEqual(hub.sub_image("remote"), b"\xff\xd8jpeg")
        self.assertEqual(hub.snapshot()["rigs"][0]["sub_at"], round(now - 60))
        self.assertIn({"t": "sub", "rig": "remote", "at": round(now - 60)}, hub.hello())
