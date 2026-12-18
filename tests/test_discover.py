"""Tests for Find my rigs (arm/discover.py). Run:  python -m unittest discover -s tests"""

import json
import os
import socket
import sys
import threading
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from arm import discover  # noqa: E402

ASIAIR = '{"Event":"Version","Timestamp":"5438.1","name":"ASI AIR guider","svr_ver_string":"1.0","svr_ver_int":12}\r\n'
PHD2 = '{"Event":"Version","Timestamp":1.0,"Host":"OBS-PC","Inst":1,"PHDVersion":"2.6.14","PHDSubver":"","MsgVersion":1}\r\n'
FULL = '{"Event":"Alert","Msg":"Exceed the maximum number of connections","Type":"error"}\r\n'


class Classify(unittest.TestCase):
    def test_tells_rigs_apart(self):
        self.assertEqual(discover.classify(ASIAIR), {"dialect": "asiair", "busy": False})
        p = discover.classify(PHD2)
        self.assertEqual((p["dialect"], p["version"], p["computer"]), ("phd2", "PHD2 2.6.14", "OBS-PC"))
        self.assertEqual(discover.classify(FULL), {"dialect": "asiair", "busy": True})
        for other in ("", "SSH-2.0-OpenSSH_9.6\r\n", "HTTP/1.1 400 Bad Request\r\n", '{"Event":"GuideStep"}\n'):
            self.assertIsNone(discover.classify(other))

    def test_only_private_home_networks(self):
        nets = [str(n) for n in discover.subnets(["192.168.1.198", "100.86.221.37", "127.0.0.1", "10.0.0.5",
                                                     "192.168.1.20", "169.254.3.3", "8.8.8.8"])]
        self.assertEqual(nets, ["192.168.1.0/24", "10.0.0.0/24"])      # no Tailscale, loopback or public


class Knock(unittest.TestCase):
    def serve(self, text):
        """A one-shot server that says `text`, then records anything the client sends."""
        srv = socket.socket()
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        got = []

        def run():
            c, _ = srv.accept()
            c.sendall(text.encode())
            c.settimeout(1)
            try:
                while True:
                    d = c.recv(1024)
                    if not d:
                        break
                    got.append(d)
            except OSError:
                pass
            c.close()
            srv.close()
        t = threading.Thread(target=run, daemon=True)
        t.start()
        return srv.getsockname()[1], got, t

    def test_reads_and_sends_nothing(self):
        for text, want in ((ASIAIR, "asiair"), (PHD2, "phd2")):
            port, got, t = self.serve(text)
            r = discover.knock("127.0.0.1", port, read_s=1.0)
            t.join(3)
            self.assertEqual(r["dialect"], want)
            self.assertEqual(got, [])                       # nothing was ever sent

    def test_closed_port_is_nothing(self):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        self.assertIsNone(discover.knock("127.0.0.1", port))


class FindRigs(unittest.TestCase):
    def run_find(self, answers, bonjour=None, known=()):
        knocked = []

        def knock(host):
            knocked.append(host)
            return answers.get(host)
        r = discover.find_rigs(known=known, addresses=lambda: ["192.168.1.198"], browse=lambda: bonjour or {},
                               knock_fn=knock, docker=False)
        return r, knocked

    def test_finds_asiairs_and_phd2_and_leaves_known_rigs_alone(self):
        answers = {"192.168.1.65": {"dialect": "asiair", "busy": False},
                   "192.168.1.205": {"dialect": "asiair", "busy": True},
                   "192.168.1.30": {"dialect": "phd2", "busy": False, "version": "PHD2 2.6.14", "computer": "OBS-PC"}}
        r, knocked = self.run_find(answers, bonjour={"192.168.1.228": "ASIAIR"},
                                   known=[{"host": "192.168.1.50", "dialect": "asiair", "name": "Refractor"}])
        self.assertNotIn("192.168.1.50", knocked)       # already monitored
        self.assertNotIn("192.168.1.228", knocked)      # found by its announcement: never knocked on
        self.assertNotIn("192.168.1.198", knocked)      # this computer
        self.assertEqual(len(knocked), 254 - 3 + 1)     # and this computer itself, as 127.0.0.1
        self.assertEqual(knocked[0], "127.0.0.1")
        by = {x["host"]: x for x in r["rigs"]}
        self.assertTrue(by["192.168.1.50"]["known"])
        self.assertEqual((by["192.168.1.228"]["how"], by["192.168.1.228"]["name"]), ("bonjour", ""))
        self.assertTrue(by["192.168.1.205"]["busy"])
        self.assertEqual((by["192.168.1.30"]["dialect"], by["192.168.1.30"]["name"]), ("phd2", "OBS-PC"))
        self.assertIn("OBS-PC", by["192.168.1.30"]["label"])
        self.assertIsNone(r["note"])

    def test_docker_says_why(self):
        r = discover.find_rigs(docker=True, browse=lambda: self.fail("no browsing"), knock_fn=lambda h: self.fail(h))
        self.assertEqual(r["rigs"], [])
        self.assertIn("Docker", r["note"])

    def test_macos_permission_hint(self):
        if sys.platform != "darwin":
            self.skipTest("macOS only")
        r, _ = self.run_find({f"192.168.1.{i}": {"blocked": True} for i in range(1, 255)})
        self.assertIn("Local Network", r["note"])


if __name__ == "__main__":
    unittest.main()
