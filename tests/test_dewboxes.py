"""Tests for finding dew boxes and linking them to rigs (arm/dewboxes.py)."""

import json
import os
import sys
import tempfile
import threading
import time
import types
import unittest
import urllib.error
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from arm.dew import DewReader  # noqa: E402
from arm.dewboxes import DewBoxes, Finder, boxes_path, name_keys  # noqa: E402
from arm.monitor import RigMonitor, RigSettings  # noqa: E402
from arm.web import WebHub, WebServer  # noqa: E402


def rig(rid, name=None, **kw):
    return RigSettings(id=rid, name=name, host="h", **kw)


def url(n):
    return f"http://192.168.1.{n}/api/status"


def how(b, key):
    return b.owner.get(key)


class LinkTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "dew-boxes.json")

    def tearDown(self):
        self.dir.cleanup()

    def boxes(self, *rigs, **kw):
        return DewBoxes(rigs or [rig("refractor", "Refractor"), rig("rig3", "RC8")], self.path, **kw)

    def test_name_keys(self):
        self.assertEqual(name_keys("ADC-RC8"), {"adc-rc8", "rc8"})
        self.assertEqual(name_keys("dew_x"), {"dew_x", "x"})
        self.assertEqual(name_keys(""), set())

    def test_links_by_id_or_name_with_no_settings(self):
        b = self.boxes()
        b.seen({"name": "adc-rc8"}, url(61))
        b.seen({"name": "Refractor"}, url(60))
        self.assertEqual(how(b, "adc-rc8"), ("name", "rig3"))
        self.assertEqual(how(b, "refractor"), ("name", "refractor"))
        self.assertEqual(b.box_for("rig3").url, url(61))
        self.assertFalse(os.path.exists(self.path))          # nothing to remember: the name decides each time

    def test_no_match_asks_and_the_answer_is_remembered(self):
        b = self.boxes()
        b.seen({"name": "adc-1a2b"}, url(62))
        self.assertEqual(how(b, "adc-1a2b"), ("ask", None))
        self.assertIsNone(b.box_for("rig3"))
        self.assertTrue(b.pick("adc-1a2b", "rig3"))
        self.assertEqual(b.box_for("rig3").name, "adc-1a2b")
        again = self.boxes()                                 # the monitor restarts; the box has a new address
        self.assertEqual(again.link_of("rig3"), "adc-1a2b")  # known before it's heard
        again.seen({"name": "adc-1a2b"}, url(99))
        self.assertEqual(again.box_for("rig3").url, url(99))

    def test_dismiss_change_and_forget(self):
        b = self.boxes()
        b.seen({"name": "adc-1a2b"}, url(62))
        b.pick("adc-1a2b", None)
        self.assertEqual(how(b, "adc-1a2b"), ("dismissed", None))
        self.assertEqual(how_after_restart(self, "adc-1a2b"), ("dismissed", None))
        b.pick("adc-1a2b", "refractor")
        self.assertEqual(how(b, "adc-1a2b"), ("picked", "refractor"))
        b.pick("adc-1a2b", "")
        self.assertEqual(how(b, "adc-1a2b"), ("ask", None))
        self.assertEqual(json.load(open(self.path))["boxes"], [])

    def test_a_name_link_can_be_undone(self):
        b = self.boxes()
        b.seen({"name": "adc-rc8"}, url(61))
        b.pick("adc-rc8", None)
        self.assertIsNone(b.box_for("rig3"))
        b.pick("adc-rc8", "")
        self.assertEqual(how(b, "adc-rc8"), ("name", "rig3"))

    def test_two_boxes_for_one_rig_ask(self):
        b = self.boxes()
        b.seen({"name": "adc-rc8"}, url(61))
        b.seen({"name": "dew-rc8"}, url(62))
        self.assertEqual(how(b, "adc-rc8"), ("ask", None))
        self.assertEqual(how(b, "dew-rc8"), ("ask", None))
        b.pick("dew-rc8", "rig3")
        self.assertEqual(how(b, "adc-rc8"), ("ask", None))   # the rig is taken: still not guessed
        self.assertEqual(b.box_for("rig3").name, "dew-rc8")

    def test_one_box_for_two_rigs_asks(self):
        b = self.boxes(rig("rc8", "Old"), rig("rig3", "RC8"))
        b.seen({"name": "adc-rc8"}, url(61))
        self.assertEqual(how(b, "adc-rc8"), ("ask", None))

    def test_picking_a_taken_rig_moves_it(self):
        b = self.boxes()
        for n, u in (("a", 1), ("b", 2)):
            b.seen({"name": n}, url(u))
        b.pick("a", "rig3")
        b.pick("b", "rig3")
        self.assertEqual(b.box_for("rig3").name, "b")
        self.assertEqual(how(b, "a"), ("ask", None))

    def test_dew_url_always_wins(self):
        r = rig("rig3", "RC8", dew_url=["http://adc-main.local/api/status", url(70)])
        with open(self.path, "w") as f:                      # even over an old pick
            json.dump({"boxes": [{"name": "adc-main", "id": "", "rig": "refractor"}]}, f)
        b = self.boxes(rig("refractor"), r)
        self.assertEqual(b.open, ["refractor"])
        b.seen({"name": "adc-main"}, url(71))                # by its .local name
        self.assertEqual(how(b, "adc-main"), ("settings", "rig3"))
        self.assertIsNone(b.box_for("refractor"))
        b.seen({"name": "other"}, url(70))                   # by its address
        self.assertEqual(how(b, "other"), ("settings", "rig3"))
        self.assertFalse(b.pick("other", "refractor"))
        b.seen({"name": "adc-rc8"}, url(80))                 # named after a rig that has a dew_url: not asked
        self.assertEqual(how(b, "adc-rc8"), ("settings", "rig3"))
        self.assertFalse(b.pick("adc-1", "rig3"))

    def test_a_box_reached_under_another_name_is_not_asked_about(self):
        b = self.boxes(rig("refractor"), rig("rig3", dew_url="http://dew.home.lan/api/status"))
        b.seen({"name": "adc-1a2b"}, url(62))
        self.assertEqual(how(b, "adc-1a2b"), ("ask", None))
        b.claim("rig3", {"name": "adc-1a2b"})
        self.assertEqual(how(b, "adc-1a2b"), ("settings", "rig3"))

    def test_auto_with_a_fixed_address_after_it(self):
        b = self.boxes(rig("rig3", "RC8", dew_url=["auto", url(61)]))
        b.seen({"name": "adc-rc8"}, url(61))
        self.assertEqual(how(b, "adc-rc8"), ("name", "rig3"))
        b.seen({"name": "adc-zz"}, url(61))                  # renamed: still at the address in the settings
        self.assertEqual(how(b, "adc-zz"), ("settings", "rig3"))
        self.assertNotIn("adc-rc8", b.boxes)

    def test_dew_find_off(self):
        b = self.boxes(rig("refractor"), rig("rig3", "RC8", dew_find=False))
        self.assertEqual(b.open, ["refractor"])
        b.seen({"name": "adc-rc8"}, url(61))
        self.assertEqual(how(b, "adc-rc8"), ("ask", None))
        self.assertFalse(b.pick("adc-rc8", "rig3"))

    def test_id_survives_a_rename(self):
        b = self.boxes()
        b.seen({"name": "adc-1a2b", "id": "AABBCC"}, url(62))
        b.pick("aabbcc", "rig3")
        b.seen({"name": "main-scope", "id": "aabbcc"}, url(62))
        self.assertEqual(how(b, "aabbcc"), ("picked", "rig3"))
        self.assertEqual(json.load(open(self.path))["boxes"][0]["name"], "main-scope")

    def test_a_pick_by_name_gains_the_id_after_a_firmware_update(self):
        b = self.boxes()
        b.seen({"name": "adc-1a2b"}, url(62))
        b.pick("adc-1a2b", "rig3")
        b.seen({"name": "adc-1a2b", "id": "aabbcc"}, url(62))
        self.assertEqual(list(b.boxes), ["aabbcc"])
        self.assertEqual(b.box_for("rig3").id, "aabbcc")
        self.assertEqual(json.load(open(self.path))["boxes"], [{"name": "adc-1a2b", "id": "aabbcc", "rig": "rig3"}])

    def test_renamed_without_an_id_asks_again(self):
        b = self.boxes()
        b.seen({"name": "adc-1a2b"}, url(62))
        b.pick("adc-1a2b", "rig3")
        b.seen({"name": "newname"}, url(62))
        self.assertEqual(how(b, "newname"), ("ask", None))

    def test_pick_for_a_rig_that_is_gone_asks_again(self):
        with open(self.path, "w") as f:
            json.dump({"boxes": [{"name": "x", "id": "", "rig": "sold"}]}, f)
        b = self.boxes()
        b.seen({"name": "x"}, url(5))
        self.assertEqual(how(b, "x"), ("ask", None))

    def test_damaged_file_is_ignored(self):
        for text in ("{", "[]", '{"boxes": 5}', '{"boxes": [3, {"rig": 4, "name": "x"}]}'):
            with open(self.path, "w") as f:
                f.write(text)
            self.boxes().seen({"name": "y"}, url(5))

    def test_a_pick_overtaken_by_dew_url_frees_its_old_rig(self):
        with open(self.path, "w") as f:
            json.dump({"boxes": [{"name": "a", "id": "", "rig": "refractor"}]}, f)
        b = self.boxes(rig("refractor", "Refractor"), rig("rig3", dew_url=url(5)))
        self.assertEqual(b.link_of("refractor"), "a")
        b.seen({"name": "a"}, url(5))
        self.assertIsNone(b.link_of("refractor"))            # no lasting "Dew offline" there
        b.seen({"name": "adc-refractor"}, url(6))
        self.assertEqual(b.link_of("refractor"), "adc-refractor")

    def test_two_boxes_with_one_name_are_not_linked(self):
        b = self.boxes()
        b.seen({"name": "rc8"}, url(5), "s1")
        self.assertIsNone(b.twin_of({"name": "rc8"}, url(9), "s1"))      # the same box at a new address
        twin = b.twin_of({"name": "rc8"}, url(6), "s2")
        b.seen({"name": "rc8"}, url(6), "s2", twin=twin)
        self.assertEqual(how(b, "rc8"), ("twin", None))
        self.assertIsNone(b.link_of("rig3"))
        self.assertFalse(b.pick("rc8", "rig3"))
        b.seen({"name": "rc8"}, url(5), "s1")                            # heard again: still two
        self.assertEqual(how(b, "rc8"), ("twin", None))
        b.seen({"name": "other"}, url(6), "s2")                          # renamed
        self.assertEqual(b.box_for("rig3").url, url(5))
        self.assertEqual(how(b, "other"), ("ask", None))

    def test_one_of_a_pair_switched_off(self):
        b = self.boxes()
        b.seen({"name": "rc8"}, url(5), "s1")
        b.seen({"name": "rc8"}, url(6), "s2", twin=b.boxes["rc8"])
        b.gone("s2")
        self.assertEqual(b.box_for("rig3").url, url(5))
        self.assertTrue(b.box_for("rig3").online)

    def test_attach_sends_remembered_boxes(self):
        b = self.boxes()
        b.seen({"name": "x"}, url(5))
        b.pick("x", None)
        got = []
        self.boxes().attach(got.append)
        self.assertEqual(got[0]["boxes"][0]["how"], "dismissed")

    def test_listing_and_changes(self):
        got = []
        b = self.boxes(on_change=got.append)
        b.seen({"name": "x"}, url(5), service="x._http")
        b.seen({"name": "x"}, url(5), service="x._http")
        self.assertEqual(len(got), 1)                        # nothing new: not sent again
        self.assertEqual(got[0], {"boxes": [{"key": "x", "name": "x", "online": True, "how": "ask", "rig": None}],
                                  "rigs": ["refractor", "rig3"]})
        b.gone("x._http")
        self.assertFalse(got[-1]["boxes"][0]["online"])
        b.pick("x", "rig3")
        off = self.boxes().listing()["boxes"]                # after a restart, the box switched off
        self.assertEqual(off, [{"key": "x", "name": "x", "online": False, "how": "picked", "rig": "rig3"}])

    def test_pick_rejects_unknown(self):
        b = self.boxes()
        self.assertFalse(b.pick("nope", "rig3"))
        self.assertFalse(b.pick("", None))

    def test_path_sits_beside_the_settings(self):
        self.assertEqual(boxes_path(os.path.join("a", "config.toml")), os.path.abspath(os.path.join("a", "dew-boxes.json")))


def how_after_restart(t, key):
    b = t.boxes()
    b.seen({"name": key}, url(62))
    return b.owner[key]


class Rec:
    def __init__(self):
        self.got = []

    def dew(self, rid, reading, t):
        self.got.append(reading and reading["spread"])


class ReaderTests(unittest.TestCase):
    def test_rig_gets_dew_only_while_linked(self):
        from unittest import mock
        s = rig("rig3", "RC8")
        m, boxes, rec = RigMonitor(s, 0), DewBoxes([s]), Rec()
        r = DewReader(m, threading.Event(), rec, boxes=boxes)
        r.step()
        self.assertIsNone(m.state_payload(time.time())["dew"])           # no box: no "Dew offline"
        answers = {url(5): {"name": "x", "spread": 3.0, "ch": []}}

        def get(u):
            if u not in answers:
                raise OSError("no answer")
            return answers[u]

        with mock.patch("arm.dew.get_found", get):
            boxes.seen({"name": "x"}, url(5), "svc")
            self.assertTrue(r.wake.is_set())                              # read at once, not at the next poll
            r.step()
            self.assertIsNone(m.dew)
            boxes.pick("x", "rig3")
            r.step()
            self.assertEqual(m.state_payload(time.time())["dew"]["spread"], 3.0)
            answers[url(5)] = {"name": "someone-else", "spread": 9.0}     # its address went to another box
            r.step()
            self.assertFalse(m.state_payload(time.time())["dew"]["online"])
            self.assertEqual(m.dew.reading["spread"], 3.0)
            answers[url(5)] = {"name": "x", "spread": 2.5}
            r.step()
            boxes.pick("x", None)
            r.step()
            self.assertIsNone(m.state_payload(time.time())["dew"])
        self.assertEqual(rec.got, [3.0, None, 2.5, None])

    def test_auto_falls_back_to_the_fixed_address_and_a_link_goes_first(self):
        from unittest import mock
        s = rig("rig3", "RC8", dew_url=["auto", url(7)])
        m, boxes = RigMonitor(s, 0), DewBoxes([s])
        r = DewReader(m, threading.Event(), boxes=boxes)
        with mock.patch("arm.dew.get_json", lambda u: {"name": "other", "spread": 2.0}), \
                mock.patch("arm.dew.get_found", lambda u: {"name": "adc-rc8", "spread": 1.0}):
            r.step()
            self.assertEqual(m.dew.reading["spread"], 2.0)
            boxes.seen({"name": "adc-rc8"}, url(8))
            r.step()
            self.assertEqual(m.dew.reading["spread"], 1.0)


class FakeZc:
    """Stands in for the zeroconf package."""

    def __init__(self, services):
        self.services, self.browsers, self.made = services, [], 0
        self.IPVersion = types.SimpleNamespace(V4Only=1)

    def Zeroconf(self, ip_version=None):
        self.made += 1
        return self

    def ServiceBrowser(self, zc, kind, listener):
        self.browsers.append(listener)
        self.live = getattr(self, "live", 0) + 1
        for n in self.services:
            listener.add_service(zc, kind, n)
        return types.SimpleNamespace(cancel=lambda: setattr(self, "live", self.live - 1))

    def get_service_info(self, kind, name, timeout=0):
        return self.services.get(name)

    def close(self):
        pass


def service(ip, adc=True, port=80):
    return types.SimpleNamespace(properties={b"adc": b"2.14.2"} if adc else {b"x": b"1"}, port=port,
                                 server="box.local.", parsed_addresses=lambda: [ip, "fe80::1"])


def until(fn, s=8):
    end = time.time() + s
    while time.time() < end:
        if fn():
            return True
        time.sleep(0.02)
    return False


class FinderTests(unittest.TestCase):
    def run_finder(self, services, read, **kw):
        boxes = DewBoxes([rig("rig3", "RC8")])
        stop = threading.Event()
        zc = FakeZc(services)
        f = Finder(boxes, stop, zeroconf_mod=zc, addresses=lambda: ["192.168.1.2"], read=read)
        f.start()
        self.addCleanup(lambda: (stop.set(), f.join(5)))
        return boxes, zc, f

    def test_finds_boxes_at_start_and_later_and_leaves_others_alone(self):
        asked = []

        def read(u):
            asked.append(u)
            return {"name": "adc-rc8" if ".5/" in u else "late"}

        services = {"a": service("192.168.1.5"), "printer": service("192.168.1.6", adc=False),
                    "far": service("8.8.8.8")}
        boxes, zc, f = self.run_finder(services, read)
        self.assertTrue(until(lambda: boxes.box_for("rig3")))
        services["b"] = service("192.168.1.7", port=8081)
        zc.browsers[0].add_service(zc, "", "b")
        self.assertTrue(until(lambda: "late" in boxes.boxes))
        self.assertEqual(asked, [url(5), "http://192.168.1.7:8081/api/status"])
        zc.browsers[0].remove_service(zc, "", "a")
        self.assertFalse(boxes.boxes["adc-rc8"].online)

    def test_tries_again_when_the_box_is_still_starting(self):
        tries = []

        def read(u):
            tries.append(1)
            if len(tries) == 1:
                raise OSError("not yet")
            return {"name": "adc-rc8"}

        boxes, _, _ = self.run_finder({"a": service("192.168.1.5")}, read)
        self.assertTrue(until(lambda: boxes.box_for("rig3")))
        self.assertEqual(len(tries), 2)

    def test_tries_again_when_bonjour_has_no_details_yet(self):
        services = {"a": None}
        boxes, _, _ = self.run_finder(services, lambda u: {"name": "adc-rc8"})
        time.sleep(0.3)
        services["a"] = service("192.168.1.5")
        self.assertTrue(until(lambda: boxes.box_for("rig3")))

    def test_same_name_twice_or_just_moved(self):
        dead = set()

        def read(u):
            if u in dead:
                raise OSError("gone")
            return {"name": "rc8"}

        services = {"a": service("192.168.1.5")}
        boxes, zc, _ = self.run_finder(services, read)
        self.assertTrue(until(lambda: boxes.box_for("rig3")))
        dead.add(url(5))
        services["b"] = service("192.168.1.6")
        zc.browsers[0].add_service(zc, "", "b")
        self.assertTrue(until(lambda: boxes.box_for("rig3").url == url(6)))
        services["c"] = service("192.168.1.7")
        zc.browsers[0].add_service(zc, "", "c")
        self.assertTrue(until(lambda: boxes.owner["rc8"][0] == "twin"))

    def test_a_changed_network_starts_again(self):
        from unittest import mock
        ips, services = [["192.168.1.2"]], {"a": service("192.168.1.5")}
        boxes = DewBoxes([rig("rig3", "RC8")])
        stop, zc = threading.Event(), FakeZc(services)
        with mock.patch("arm.dewboxes.NETWORK_CHECK_S", 0.1):
            f = Finder(boxes, stop, zeroconf_mod=zc, addresses=lambda: ips[0], read=lambda u: {"name": "x"})
            f.start()
            self.assertTrue(until(lambda: "x" in boxes.boxes))
            services.clear()
            ips[0] = ["10.0.0.2"]
            self.assertTrue(until(lambda: zc.made == 2 and not boxes.boxes["x"].online))
            self.assertEqual(zc.live, 1)                     # the old browser was stopped
            stop.set()
            f.join(5)
        self.assertEqual(zc.live, 0)

    def test_a_redirect_is_refused(self):
        import http.server
        from arm.dew import get_found
        hits = []

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                hits.append(self.path)
                self.send_response(302)
                self.send_header("Location", "/elsewhere")
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *a):
                pass

        srv = http.server.HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)
        with self.assertRaises(OSError):
            get_found(f"http://127.0.0.1:{srv.server_port}/api/status")
        self.assertEqual(hits, ["/api/status"])

    def test_look_up_again_is_limited(self):
        boxes, zc, f = self.run_finder({}, lambda u: {})
        until(lambda: zc.made)
        f.todo = types.SimpleNamespace(put=lambda x: got.append(x), get=f.todo.get)
        got = []
        f.look_up("a", again=True)
        f.look_up("a", again=True)
        self.assertEqual(len(got), 1)


class WebTests(unittest.TestCase):
    def setUp(self):
        self.hub = WebHub({"rig3": "RC8"})
        self.boxes = DewBoxes([rig("rig3", "RC8")], on_change=self.hub.set_dew_boxes)
        self.srv = WebServer(self.hub, "127.0.0.1", 0, threading.Event(), dew=self.boxes)
        self.srv.start()
        self.addCleanup(self.srv.close)
        self.boxes.seen({"name": "x"}, url(5))

    def post(self, body, ctype="application/json"):
        req = urllib.request.Request(f"http://127.0.0.1:{self.srv.port}/api/dew/link", data=body,
                                     headers={"Content-Type": ctype})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status
        except urllib.error.HTTPError as e:
            return e.code

    def test_link(self):
        self.assertIn("dew_boxes", [m["t"] for m in self.hub.hello()])
        self.assertEqual(self.post(b'{"box":"x","rig":"rig3"}'), 200)
        self.assertEqual(self.boxes.box_for("rig3").name, "x")
        self.assertEqual(self.post(b'{"box":"x","rig":null}'), 200)
        self.assertIsNone(self.boxes.box_for("rig3"))

    def test_refusals(self):
        self.assertEqual(self.post(b'{"box":"x","rig":"rig3"}', "text/plain"), 415)
        self.assertEqual(self.post(b'{"box":"nope","rig":"rig3"}'), 404)
        for bad in (b"{", b"[]", b'{"box":"x"}', b'{"box":1,"rig":null}', b'{"box":"x","rig":5}', b"5", b"x" * 3000):
            self.assertEqual(self.post(bad), 400, bad[:20])


if __name__ == "__main__":
    unittest.main()
