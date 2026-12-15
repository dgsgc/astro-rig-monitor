"""Tests for the dew controller readings (arm/dew.py). Run:  python -m unittest discover -s tests"""

import http.server
import json
import os
import sys
import threading
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from arm.dew import DewFinder, DewReader, DewWatch, dew_urls, match_box, parse_status  # noqa: E402
from arm.monitor import RigMonitor, RigSettings  # noqa: E402


def status(spread=5.0, duty=20, en=True, cap=100, **kw):
    st = {"name": "dew-test", "fw": "2.4.0", "state": "OK", "sensor": "SHT31",
          "t": 4.0, "rh": 80.0, "dp": 4.0 - spread if spread is not None else None,
          "spread": spread, "uptime": 100, "wifi": "STA", "ip": "x", "rssi": -60,
          "ch": [{"name": "Secondary", "en": en, "duty": duty, "mode": "Auto", "ovr": -1, "max": cap},
                 {"name": "Primary", "en": False, "duty": 0, "mode": "Off", "ovr": -1, "max": 40}]}
    st.update(kw)
    return st


def settings(**kw):
    return RigSettings(id="rig", host="h", dew_url="http://dew.local/api/status", **kw)


class ParseTests(unittest.TestCase):
    def test_fields(self):
        r = parse_status(status(spread=1.5, duty=100))
        self.assertEqual(r["spread"], 1.5)
        self.assertEqual(r["ch"][0], {"name": "Secondary", "en": True, "duty": 100, "max": 100, "mode": "Auto"})
        self.assertFalse(r["ch"][1]["en"])

    def test_nulls_and_junk(self):
        r = parse_status({"t": None, "spread": "x", "ch": [None, {"duty": True}]})
        self.assertIsNone(r["spread"])
        self.assertEqual(len(r["ch"]), 1)
        self.assertIsNone(r["ch"][0]["duty"])

    def test_urls(self):
        self.assertEqual(dew_urls(None), [])
        self.assertEqual(dew_urls("http://a/s"), ["http://a/s"])
        self.assertEqual(dew_urls(["http://a/s", "http://1.2.3.4/s"]), ["http://a/s", "http://1.2.3.4/s"])
        self.assertEqual(dew_urls(["auto", "http://1.2.3.4/s"]), ["auto", "http://1.2.3.4/s"])
        with self.assertRaises(ValueError):
            dew_urls("dew.local")
        with self.assertRaises(ValueError):
            RigSettings(id="r", host="h", dew_url=["http://a", 5])


class WatchTests(unittest.TestCase):
    def test_warns_after_full_power_near_dew_point(self):
        w = DewWatch(settings(), 0)
        for t in range(0, 601, 30):
            w.update(parse_status(status(spread=round(1.8 - t / 1000, 2), duty=100)), t)   # still falling
            self.assertEqual(w.warning(t), t >= 600, t)
        w.update(parse_status(status(spread=1.2, duty=80)), 630)   # strap backs off: clears at once
        self.assertFalse(w.warning(630))

    def test_no_warning_with_spread_ok_or_strap_below_max(self):
        w = DewWatch(settings(), 0)
        for t in range(0, 1200, 30):
            w.update(parse_status(status(spread=2.5, duty=100)), t)
        self.assertFalse(w.warning(1200))
        w = DewWatch(settings(), 0)
        for t in range(0, 1200, 30):
            w.update(parse_status(status(spread=0.5, duty=60)), t)
        self.assertFalse(w.warning(1200))

    def test_channel_at_its_own_cap_counts_as_max(self):
        w = DewWatch(settings(), 0)
        for t in range(0, 700, 30):
            w.update(parse_status(status(spread=round(1.8 - t / 1000, 2), duty=40, cap=40)), t)
        self.assertTrue(w.warning(690))

    def test_no_warning_while_the_straps_hold_the_spread(self):
        # full power near the dew point but the spread steady: the straps are keeping up
        w = DewWatch(settings(), 0)
        for t in range(0, 3600, 30):
            w.update(parse_status(status(spread=1.8 + (0.1 if t % 60 else 0), duty=100)), t)
            self.assertFalse(w.warning(t), t)

    def test_warning_stays_on_once_raised(self):
        w = DewWatch(settings(), 0)
        for t in range(0, 601, 30):
            w.update(parse_status(status(spread=round(1.8 - t / 1000, 2), duty=100)), t)
        self.assertTrue(w.warning(600))
        for t in range(630, 2000, 30):              # levels off at 1.2: still straining, still warned
            w.update(parse_status(status(spread=1.2, duty=100)), t)
        self.assertTrue(w.warning(1980))
        w.update(parse_status(status(spread=2.1, duty=100)), 2010)
        self.assertFalse(w.warning(2010))

    def test_rc6_night_of_11_december(self):
        # RC6's box that night: both straps at max from about 00:03, spread 1.9 drifting to 1.7 by 00:27
        w = DewWatch(settings(), 0)
        spreads = [1.9, 1.9, 1.8, 1.8, 1.8, 1.8, 1.9, 1.9, 2.0, 1.9, 1.9, 1.8, 1.8, 1.9, 1.9, 1.9, 1.9,
                   1.9, 1.9, 1.8, 1.8, 1.7, 1.7, 1.7, 1.7, 1.7]
        warned = None
        for i, sp in enumerate(spreads):
            w.update(parse_status(status(spread=sp, duty=100)), i * 60)
            if warned is None and w.warning(i * 60):
                warned = i
        self.assertIsNotNone(warned)
        self.assertGreaterEqual(warned, 10)

    def test_disabled_channel_ignored(self):
        w = DewWatch(settings(), 0)
        for t in range(0, 700, 30):
            w.update(parse_status(status(spread=1.0, duty=100, en=False)), t)
        self.assertFalse(w.warning(690))

    def test_gaps_keep_timer_but_stale_reading_never_warns(self):
        w = DewWatch(settings(), 0)
        w.update(parse_status(status(spread=1.5, duty=100)), 0)
        w.update(None, 30)
        w.update(None, 60)
        w.update(parse_status(status(spread=1.0, duty=100)), 600)
        self.assertTrue(w.warning(600))                 # a short WiFi gap doesn't restart the clock
        w.update(None, 630)
        self.assertTrue(w.warning(700))
        self.assertFalse(w.warning(600 + 181))          # nothing heard for 3 min: not known any more
        self.assertFalse(w.payload(781)["online"])

    def test_payload(self):
        w = DewWatch(settings(), 0)
        self.assertEqual(w.payload(0), {"online": False, "age": None})
        w.update(parse_status(status(spread=3.0, duty=35)), 10)
        p = w.payload(20)
        self.assertTrue(p["online"])
        self.assertEqual((p["age"], p["spread"], p["duty"], p["rh"]), (10, 3.0, 35, 80.0))
        self.assertEqual(p["ch"], [{"name": "Secondary", "duty": 35, "mode": "Auto"}])
        self.assertFalse(p["warn"])


class FindTests(unittest.TestCase):
    BOXES = {"refractor": "http://192.168.1.60/api/status", "dew-rc8": "http://192.168.1.61/api/status"}

    def test_match_by_rig_id_or_name(self):
        self.assertEqual(match_box(self.BOXES, "refractor"), "http://192.168.1.60/api/status")
        self.assertEqual(match_box(self.BOXES, "uk_rig3", "RC6"), "http://192.168.1.61/api/status")
        self.assertIsNone(match_box(self.BOXES, "newtonian", "Newtonian"))
        self.assertEqual(match_box({"dew-Newtonian": "u"}, "newtonian"), "u")

    def test_finder_looks_again_only_now_and_then(self):
        calls = []
        f = DewFinder(browse=lambda: calls.append(1) or dict(self.BOXES))
        self.assertEqual(f.find(0), self.BOXES)
        f.find(100)
        f.find(100, again=True)                     # a box stopped answering: look again (once a minute at most)
        f.find(130, again=True)
        f.find(800)
        self.assertEqual(len(calls), 3)

    def test_finder_without_zeroconf(self):
        def browse():
            raise ImportError("no zeroconf")
        self.assertEqual(DewFinder(browse=browse).find(0), {})

    def test_reader_uses_the_found_box(self):
        srv = http.server.HTTPServer(("127.0.0.1", 0), _BoxHandler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            url = f"http://127.0.0.1:{srv.server_port}/api/status"
            m = RigMonitor(RigSettings(id="uk_rig3", name="RC6", host="h", dew_url="auto"), 0)
            r = DewReader(m, threading.Event(), finder=DewFinder(browse=lambda: {"dew-rc8": url}))
            self.assertEqual(r._fetch()["name"], "dew-test")
            r2 = DewReader(RigMonitor(RigSettings(id="newtonian", host="h", dew_url="auto"), 0), threading.Event(),
                           finder=DewFinder(browse=lambda: {"dew-rc8": url}))
            self.assertIsNone(r2._fetch())
        finally:
            srv.shutdown()


class _BoxHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps(status()).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


class MonitorTests(unittest.TestCase):
    def test_dew_warning_on_armed_rig(self):
        m = RigMonitor(settings(), 0)
        m.armed = True
        m.link, m.last_rx = "up", 0
        m.state = "guiding"
        for t in range(0, 631, 30):
            m.last_rx = m.last_frame_ts = t
            m.set_dew(parse_status(status(spread=round(1.5 - t / 1000, 2), duty=100)), t)
            m.tick(t)
        p = m.state_payload(630)
        self.assertEqual((p["level"], p["reason"], p["reason_text"]), ("warn", "dew", "Dew strap at max"))
        self.assertTrue(p["dew"]["warn"])

    def test_no_dew_setting(self):
        m = RigMonitor(RigSettings(id="r", host="h"), 0)
        m.set_dew(parse_status(status()), 0)
        self.assertIsNone(m.state_payload(0)["dew"])


class _Handler(http.server.BaseHTTPRequestHandler):
    body = b"{}"

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(self.body)

    def log_message(self, *a):
        pass


class ReaderTests(unittest.TestCase):
    def test_falls_back_to_second_url_and_records(self):
        _Handler.body = json.dumps(status(spread=4.2, duty=10)).encode()
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        port = srv.server_address[1]
        try:
            s = RigSettings(id="rig", host="h", dew_poll_s=0.2,
                            dew_url=["http://127.0.0.1:1/api/status", f"http://127.0.0.1:{port}/api/status"])
            m = RigMonitor(s, 0)
            got = []

            class Rec:
                def dew(self, rig, reading, t):
                    got.append(reading)

            stop = threading.Event()
            r = DewReader(m, stop, Rec())
            r.start()
            for _ in range(50):
                if got:
                    break
                stop.wait(0.1)
            stop.set()
            r.join(5)
            self.assertTrue(got)
            self.assertEqual(got[0]["spread"], 4.2)
            self.assertTrue(r.urls[0].endswith(f":{port}/api/status"))   # the working one goes first
            self.assertEqual(m.dew.reading["ch"][0]["duty"], 10)
        finally:
            srv.shutdown()


if __name__ == "__main__":
    unittest.main()
