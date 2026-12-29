"""The morning report on a night N.I.N.A.'s safety monitor closed the observatory."""
import json
import os
import tempfile
import unittest

from arm import report
from arm.monitor import RigMonitor, RigSettings
from arm.nina import NinaReader
from arm.recorder import NightRecorder, night_of

T = 1_796_000_000.0
SAFE, PARKING, PARKED = ({"safe": s, "parked": p} for s, p in ((True, False), (False, False), (False, True)))


def rig():
    return RigSettings(id="k", host="x", dialect="phd2", nina_url="http://pc:1888", planned_stop_grace_s=300)


def info(safety, frame=None):
    return {"plan": {"target": "M 31"}, "filter": "L", "exposure_s": 180.0, "last_af": None, "safety": safety,
            "last_frame": {"ts": frame, "hfr": 2.0, "stars": 100} if frame else None}


class Night:
    """Guides for 10 min, then the guiding stops for good; `readings` are (seconds, info or None)."""

    def __init__(self, d, readings, guide_s=600, end_s=4200):
        self.rec = NightRecorder(d)
        rows = [(1.0, '{"Event":"StartGuiding"}')]
        rows += [(2.0 + 2 * k, json.dumps({"Event": "GuideStep", "Frame": k + 1, "dx": 0.1, "dy": 0.1, "SNR": 30,
                                           "RADistanceRaw": 0.1 * (-1) ** k, "DECDistanceRaw": 0.1 * (-1) ** k}))
                 for k in range(guide_s // 2)]
        rows += [(guide_s + 2.0, '{"Event":"GuidingStopped"}')]
        rows += [(float(s), '{"Event":"LoopingExposures","Frame":1}') for s in range(guide_s + 10, end_s, 10)]
        both = [(s, self.rec.line, r) for s, r in rows] + [(s, self.rec.nina, r) for s, r in readings]
        for s, write, what in sorted(both, key=lambda r: r[0]):
            write("k", what, T + s)
        self.rec.close()
        self.path = self.rec.path(night_of(T), "k")

    def lines(self):
        with open(self.path, encoding="utf-8") as f:
            return [json.loads(x) for x in f]


class UnsafeInTheReport(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = tmp.name

    def night(self, *readings, **k):
        n = Night(self.d, readings, **k)
        page, (a,) = report.build([(rig(), n.path)])
        return n, a, page

    def test_closed_time_is_unsafe_not_an_alert(self):
        _, a, page = self.night((5, info(SAFE)), (605, info(PARKING)), (660, info(PARKED)))
        self.assertEqual(a["alerts"], [])
        self.assertEqual(len(a["closed"]), 1)
        self.assertAlmostEqual(a["closed"][0][0], T + 605, delta=2)
        self.assertEqual(a["pauses"], [])                       # not listed twice
        self.assertIn("Unsafe: closed for", page)
        self.assertIn('class="closed"', page)
        self.assertNotIn("ALERT for", page)

    def test_without_the_readings_nothing_changes(self):
        _, a, page = self.night()
        self.assertEqual([r for _, _, r in a["alerts"]], [{"stopped"}])
        self.assertEqual(a["closed"], [])
        self.assertNotIn("unsafe</span>", page)

    def test_not_parked_is_still_an_alert(self):
        _, a, page = self.night((5, info(SAFE)), (605, info(PARKING)))
        self.assertEqual([r for _, _, r in a["alerts"]], [{"unsafe_unparked"}])
        self.assertIn("unsafe, not parked", page)

    def test_not_restarting_after_reopening_is_still_an_alert(self):
        _, a, _ = self.night((5, info(SAFE)), (605, info(PARKED)), (2000, info(SAFE)))
        self.assertAlmostEqual(a["closed"][0][1], T + 2000, delta=2)
        self.assertEqual([r for _, _, r in a["alerts"]], [{"stopped"}])
        self.assertGreaterEqual(a["alerts"][0][0], T + 2299)      # the sequence gets its 5 minutes

    def test_a_short_api_outage_keeps_unsafe_and_a_long_one_drops_it(self):
        _, a, _ = self.night((5, info(SAFE)), (605, info(PARKED)), (1000, None), (1040, info(PARKED)), (2000, None))
        self.assertEqual(len(a["closed"]), 1)
        self.assertAlmostEqual(a["closed"][0][1], T + 2061, delta=3)

    def test_picture_times_are_replayed(self):
        steady = [(s, info(SAFE, T + s)) for s in range(100, 6000, 200)]
        _, a, _ = self.night(*steady, guide_s=6000, end_s=6100)
        self.assertNotIn("no_picture", set().union(*(r for _, _, r in a["alerts"])))

    def test_pictures_stopping_shows_in_the_report(self):
        _, a, _ = self.night((100, info(SAFE, T + 100)), guide_s=6000, end_s=6100)
        self.assertIn("no_picture", set().union(*(r for _, _, r in a["alerts"])))


class Recorded(unittest.TestCase):
    def test_only_changes_and_no_file_for_a_rig_that_is_off(self):
        with tempfile.TemporaryDirectory() as d:
            rec = NightRecorder(d)
            rec.nina("k", None, T)
            self.assertFalse(os.path.exists(rec.path(night_of(T), "k")))
            for s, i in ((1, info(SAFE)), (11, info(SAFE)), (21, info(PARKED)), (31, None), (41, None)):
                rec.nina("k", i, T + s)
            rec.nina("k", info(PARKED), T + 86400)                # the next night's file says it again
            rec.nina("k", info(PARKED), T + 86410)
            rec.close()
            with open(rec.path(night_of(T), "k"), encoding="utf-8") as f:
                got = [json.loads(x)["nina"] for x in f]
            self.assertEqual([g and g["safety"] for g in got], [SAFE, PARKED, None])
            self.assertNotIn("plan", got[0])
            with open(rec.path(night_of(T + 86400), "k"), encoding="utf-8") as f:
                self.assertEqual(len(f.readlines()), 1)

    def test_the_reader_records_what_it_tells_the_monitor(self):
        import threading
        stop, said = threading.Event(), []

        class Rec:
            def nina(self, rid, i, t):
                said.append((rid, i))
                stop.set()
        r = NinaReader(RigMonitor(rig(), T), stop, recorder=Rec())
        r.poll = lambda: setattr(r, "safety", PARKED)
        r.run()
        self.assertEqual((said[0][0], said[0][1]["safety"]), ("k", PARKED))


if __name__ == "__main__":
    unittest.main()
