import unittest

from arm.monitor import RigMonitor, RigSettings
from arm.nina import NinaHistory, frame, nina_base, parse_time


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
