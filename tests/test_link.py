"""Tests for the link with Astro Session Downloader: arm/exposures.py and arm/suite.py."""

import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from arm import exposures, suite  # noqa: E402
from arm.monitor import RigSettings  # noqa: E402
from arm.recorder import night_of  # noqa: E402
from arm.setup_web import SetupService  # noqa: E402
from arm.web import WebHub, WebServer  # noqa: E402

T0 = datetime(2026, 12, 11, 22, 0, tzinfo=timezone.utc).timestamp()
NAME = "Light_M 31_300.0s_Bin1_533MM_B_gain100_20261211-220502_93.0deg_-5.5C_0001.fit"


class Night:
    """A made-up recording, written line by line."""

    def __init__(self):
        self.lines, self.n = [], 0

    def app(self, t, event, **kw):
        self.n += 1
        self.lines.append(json.dumps({"t": T0 + t, "app": json.dumps({"Event": event, "Timestamp": str(self.n), **kw})}))

    def raw(self, t, event, **kw):
        self.lines.append(json.dumps({"t": T0 + t, "raw": json.dumps({"Event": event, **kw})}))

    def seq(self, t, state, target="M 31", kind="light", sid=1):
        self.app(t, "Sequence", state=state, progress={"cur_target": {"target_name": target},
                                                       "cur_seq": {"frame_type": kind, "id": sid}})

    def guide(self, a, b, ra=0.3, dec=0.4, **kw):
        """Frames every 2 s that swing ±ra and ±dec about 1.0."""
        for i, t in enumerate(range(a, b, 2)):
            s = 1 if i % 2 else -1
            self.raw(t, "GuideStep", RADistanceRaw=1 + s * ra, DECDistanceRaw=1 + s * dec, IsDither=0, IsSettle=0, **kw)

    def subs(self):
        return exposures.subs_in(self.lines)


class Exposures(unittest.TestCase):
    def shot(self, n, at=0, exp=300, name=NAME):
        n.app(at, "Exposure", page="plan", state="start", exp_us=exp * 1000000)
        n.guide(at, at + exp)
        n.app(at + exp + 2, "Exposure", page="plan", state="complete")
        n.app(at + exp + 3, "SaveImage", state="complete", filename=name)

    def test_a_picture_gets_its_name_filter_and_guiding(self):
        n = Night()
        n.seq(0, "frame_start")
        self.shot(n, at=10)
        n.seq(314, "frame_complete")
        s, = n.subs()
        self.assertEqual((s["start"] - T0, s["file"], s["filter"], s["target"], s["approx"]), (10, NAME, "B", "M 31", False))
        self.assertLessEqual(s["end"] - s["start"], 301)                       # not the download
        self.assertAlmostEqual(s["ra"], 0.3, 2)                                # about the average, not about zero
        self.assertAlmostEqual(s["dec"], 0.4, 2)
        self.assertEqual(s["guide_frames"], 150)
        self.assertEqual(s["offset"], 0)

    def test_guiding_outside_the_exposure_is_left_out(self):
        n = Night()
        n.guide(-60, 10, ra=9)
        self.shot(n, at=10)
        n.guide(312, 340, ra=9)
        self.assertAlmostEqual(n.subs()[0]["ra"], 0.3, 2)

    def test_lost_star_and_settling_are_reported(self):
        n = Night()
        n.app(0, "Exposure", page="plan", state="start", exp_us=60000000)
        n.raw(2, "GuideStep", RADistanceRaw=3, DECDistanceRaw=4, IsDither=0, IsSettle=1)
        n.guide(4, 40)
        n.raw(41, "StarLost", ErrorCode=1)
        n.raw(42, "StarLost", ErrorCode=7)                                     # no star chosen: not a lost star
        n.app(61, "Exposure", page="plan", state="complete")
        s, = n.subs()
        self.assertEqual((s["star_lost"], s["dither_or_settle"], s["max"]), (1, True, 5.0))

    def test_what_isnt_a_finished_picture_is_left_out(self):
        n = Night()
        n.app(0, "Exposure", page="plan", tag="AutoFocus", state="start", exp_us=2000000)
        n.app(3, "Exposure", page="plan", tag="AutoFocus", state="complete")
        n.app(10, "Exposure", page="plan", state="start", exp_us=300000000)    # stopped half way
        n.app(100, "Exposure", page="plan", state="complete")
        n.seq(200, "frame_start", kind="dark")
        self.shot(n, at=201, exp=60, name="Dark_60.0s.fit")
        n.seq(270, "frame_complete", kind="dark")
        n.lines += ["", "{bad", '{"t": 1, "raw": "[]"}', '{"t": 1, "app": "null"}']
        self.assertEqual(n.subs(), [])

    def test_a_preview_doesnt_take_a_pictures_place(self):
        n = Night()
        self.shot(n, name="Preview_Sun_1.0s_Bin1_20261211-220502_1deg.fit")
        self.assertNotIn("file", n.subs()[0])

    def test_older_recordings_count_back_from_each_frames_end(self):
        """frame_start comes before a dither settles, so the start is worked out from the quickest frame."""
        n = Night()
        n.seq(0, "frame_start")
        n.seq(302, "frame_complete")
        n.seq(302, "frame_start")
        n.guide(302, 340, ra=9)                                                # settling, shutter still shut
        n.guide(340, 640)
        n.seq(642, "frame_complete")
        a, b = n.subs()
        self.assertTrue(a["approx"] and b["approx"])
        self.assertEqual(b["start"] - T0, 340)
        self.assertAlmostEqual(b["ra"], 0.3, 2)

    def test_a_message_heard_twice_counts_once(self):
        n = Night()
        self.shot(n)
        n.lines = [x for x in n.lines for _ in ((0, 1) if '"app"' in x else (0,))]
        self.assertEqual(len(n.subs()), 1)

    def test_since(self):
        self.assertEqual(exposures.parse_since(None, T0), T0 - 3 * 86400)
        self.assertEqual(exposures.parse_since("2026-12-11T21:00:00Z", T0), T0 - 3600)
        self.assertEqual(exposures.parse_since("2001-01-01T00:00:00Z", T0), T0 - 31 * 86400)
        with self.assertRaises(ValueError):
            exposures.parse_since("yesterday", T0)


class OverHttp(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        n = Night()
        Exposures.shot(self, n)
        nd = os.path.join(self.dir.name, night_of(T0))
        os.makedirs(nd)
        with open(os.path.join(nd, "refractor.jsonl"), "w") as f:
            f.write("\n".join(n.lines) + "\n")
        rigs = [RigSettings(id="refractor", name="My Refractor", host="192.168.1.50", units="arcsec", app_port=4700),
                RigSettings(id="pc", name="PC", host="192.168.1.9", dialect="phd2")]
        self.stop = threading.Event()
        self.srv = WebServer(WebHub({}), "127.0.0.1", 0, self.stop, allow_origin="*",
                             progress_dirs=(self.dir.name,), rigs=rigs)
        self.srv.start()

    def tearDown(self):
        self.stop.set()
        self.srv.close()
        self.dir.cleanup()

    def get(self, path, **headers):
        req = urllib.request.Request(f"http://127.0.0.1:{self.srv.port}{path}", headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, r.headers, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, e.headers, None

    def test_exposures_by_id_name_or_address(self):
        limit, exposures.MAX_SINCE_S = exposures.MAX_SINCE_S, 1e12             # the made-up night has its own date
        try:
            for rig in ("refractor", "My%20Refractor", "192.168.1.50"):
                code, _, got = self.get(f"/api/exposures?rig={rig}&since=2026-12-11T12:00:00Z")
                self.assertEqual((code, len(got)), (200, 1), rig)
            row = got[0]
            self.assertEqual((row["rig"], row["start"], row["file"]), ("refractor", "2026-12-11T22:00:00Z", NAME))
            self.assertEqual((row["rms_ra"], row["rms_dec"], row["rms_total"], row["units"]), (0.3, 0.4, 0.5, "arcsec"))
            self.assertEqual(self.get("/api/exposures?rig=refractor&since=2026-12-12T12:00:00Z")[2], [])
        finally:
            exposures.MAX_SINCE_S = limit
        self.assertEqual(self.get("/api/exposures?rig=nothing")[0], 404)
        self.assertEqual(self.get("/api/exposures?rig=refractor&since=soon")[0], 400)

    def test_suite_lists_asiairs_only_and_stays_on_the_home_network(self):
        code, headers, got = self.get("/api/suite")
        self.assertEqual((code, got["app"], got["set_up"]), (200, "astro-rig-monitor", True))
        self.assertEqual(got["rigs"], [{"id": "refractor", "name": "My Refractor", "scope": "",
                                        "host": "192.168.1.50", "device": "asiair"}])
        self.assertIsNone(headers.get("Access-Control-Allow-Origin"))          # even with allow_origin set
        self.assertEqual(self.get("/api/suite", Host="evil.example.com")[0], 403)
        self.assertEqual(self.get("/api/suite", Host="rigs.local")[0], 200)

    def test_pixels_without_a_scale_say_so(self):
        s = RigSettings(id="refractor", host="x", units="pixels")
        self.assertEqual(exposures.rows([self.dir.name], s, 0)[0]["units"], "px")
        s = RigSettings(id="refractor", host="x", units="pixels", guide_scale=2.0)
        self.assertEqual(exposures.rows([self.dir.name], s, 0)[0]["rms_total"], 1.0)


class FindDownloader(unittest.TestCase):
    ANSWER = {"app": "astro-session-downloader", "version": "1.3", "set_up": True, "page": "/", "rigs": [
        {"id": "a", "name": "Mini", "scope": "Refractor", "host": "192.168.1.50", "device": "asiair"},
        {"id": "b", "name": "Seestar", "scope": "", "host": "192.168.1.51", "device": "seestar"},
        {"id": "c", "name": "x", "scope": "", "host": "example.com", "device": "asiair"},
        {"id": "d", "name": "x", "scope": "", "host": "8.8.8.8", "device": "asiair"}, "junk"]}

    def test_only_its_asiairs_on_the_home_network(self):
        got = suite.find_downloader(lambda url: self.ANSWER)
        self.assertEqual(got["rigs"], [{"host": "192.168.1.50", "name": "Refractor"}])

    def test_anything_else_is_not_it(self):
        def refuses(url):
            raise OSError("refused")
        for get in (refuses, lambda u: [], lambda u: {"app": "other"}):
            self.assertIsNone(suite.find_downloader(get))

    def test_setup_page_leaves_known_rigs_marked(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "config.toml")
            svc = SetupService(path, downloader=lambda: suite.find_downloader(lambda u: self.ANSWER))
            self.assertFalse(svc.find_downloader({})["rigs"][0]["known"])
            with open(path, "w") as f:
                f.write('[rigs.refractor]\nhost = "192.168.1.50"\n')
            got = svc.find_downloader({})
            self.assertTrue(got["found"] and got["rigs"][0]["known"])
            svc.downloader = lambda: None
            self.assertEqual(svc.find_downloader({}), {"found": False})

    def test_before_setup_it_says_not_set_up(self):
        stop = threading.Event()
        srv = WebServer(WebHub({}), "127.0.0.1", 0, stop, setup_only=True)
        srv.start()
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{srv.port}/api/suite", timeout=5) as r:
                got = json.loads(r.read())
            self.assertEqual((got["set_up"], got["rigs"]), (False, []))
        finally:
            stop.set()
            srv.close()


if __name__ == "__main__":
    unittest.main()
