"""Tests for the link with Astro Session Downloader: arm/suite.py."""

import json
import os
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock
import urllib.error
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from arm import suite  # noqa: E402
from arm.monitor import RigSettings  # noqa: E402
from arm.setup_web import SetupService  # noqa: E402
from arm.web import WebHub, WebServer  # noqa: E402

class OverHttp(unittest.TestCase):
    def setUp(self):
        rigs = [RigSettings(id="refractor", name="My Refractor", host="192.168.1.50", units="arcsec", app_port=4700),
                RigSettings(id="pc", name="PC", host="192.168.1.9", dialect="phd2")]
        self.stop = threading.Event()
        self.srv = WebServer(WebHub({}), "127.0.0.1", 0, self.stop, allow_origin="*", rigs=rigs)
        self.srv.start()

    def tearDown(self):
        self.stop.set()
        self.srv.close()

    def get(self, path, **headers):
        req = urllib.request.Request(f"http://127.0.0.1:{self.srv.port}{path}", headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, r.headers, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, e.headers, None

    def test_suite_lists_asiairs_only_and_stays_on_the_home_network(self):
        code, headers, got = self.get("/api/suite")
        self.assertEqual((code, got["app"], got["set_up"]), (200, "astro-rig-monitor", True))
        self.assertEqual(got["rigs"], [{"id": "refractor", "name": "My Refractor", "scope": "",
                                        "host": "192.168.1.50", "device": "asiair"}])
        self.assertIsNone(headers.get("Access-Control-Allow-Origin"))          # even with allow_origin set
        self.assertEqual(self.get("/api/suite", Host="evil.example.com")[0], 403)
        self.assertEqual(self.get("/api/suite", Host="rigs.local")[0], 200)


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

    def test_a_rig_thats_off_doesnt_hold_the_page_up(self):
        def slow(name):
            if name == "off.local":
                time.sleep(1.5)
                raise OSError("not found")
            return "192.168.1.51"
        with mock.patch.object(suite.socket, "gethostbyname", slow), mock.patch.dict(suite._resolved, clear=True):
            t = time.monotonic()
            got = suite.resolve_all(["off.local", "ON.local", "192.168.1.50"], wait_s=0.3)
            self.assertLess(time.monotonic() - t, 1.2)
        self.assertEqual(got, {"off.local": "off.local", "ON.local": "192.168.1.51", "192.168.1.50": "192.168.1.50"})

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
