"""Announcing the web page on the network (arm/bonjour.py), with a stand-in for dns-sd."""

import os
import stat
import tempfile
import threading
import time
import unittest

from arm.bonjour import SERVICE, Announcer, command


class CommandTest(unittest.TestCase):
    def test_dns_sd(self):
        cmd = command(8080, "Astro Rig Monitor on box", which=lambda t: "/usr/bin/dns-sd" if t == "dns-sd" else None)
        self.assertEqual(cmd[:6], ["/usr/bin/dns-sd", "-R", "Astro Rig Monitor on box", SERVICE, "local", "8080"])
        self.assertIn("path=/", cmd)

    def test_avahi(self):
        cmd = command(8091, "x", which=lambda t: "/usr/bin/avahi-publish-service" if t.startswith("avahi") else None)
        self.assertEqual(cmd[:4], ["/usr/bin/avahi-publish-service", "x", SERVICE, "8091"])

    def test_relay_key(self):
        dns = lambda t: "/usr/bin/dns-sd" if t == "dns-sd" else None      # noqa: E731
        self.assertNotIn("relay=1", command(8080, "x", which=dns))
        self.assertIn("relay=1", command(8080, "x", which=dns, relay=True))

    def test_none(self):
        self.assertIsNone(command(8080, "x", which=lambda t: None))


class AnnouncerTest(unittest.TestCase):
    @unittest.skipIf(os.name == "nt", "the stand-in dns-sd is a shell script")
    def test_runs_until_stopped(self):
        d = tempfile.mkdtemp()
        tool = os.path.join(d, "dns-sd")
        mark = os.path.join(d, "ran")
        with open(tool, "w") as f:
            f.write(f"#!/bin/sh\necho \"$@\" > {mark}\nexec sleep 60\n")
        os.chmod(tool, os.stat(tool).st_mode | stat.S_IEXEC)
        stop = threading.Event()
        a = Announcer(8080, stop, name="Test monitor", which=lambda t: tool if t == "dns-sd" else None)
        a.start()
        for _ in range(50):
            if os.path.exists(mark):
                break
            time.sleep(0.1)
        with open(mark) as f:
            self.assertIn("-R Test monitor _arm._tcp local 8080", f.read())
        stop.set()
        a.join(10)
        self.assertFalse(a.is_alive())
        self.assertIsNotNone(a.proc.poll())          # the tool was stopped too

    def test_nothing_to_run(self):
        a = Announcer(8080, threading.Event(), which=lambda t: None)
        a.start()
        a.join(5)
        self.assertIsNone(a.proc)


if __name__ == "__main__":
    unittest.main()
