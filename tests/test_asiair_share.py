import os
import tempfile
import unittest

from arm.asiair_share import LocalFolder, ShareReader, light_folders, newest_thumb
from arm.monitor import RigMonitor, RigSettings

NAME = "Light_{t}_120.0s_Bin1_2600MC_gain100_20261112-2010{n:02d}_-10.0C_00{n:02d}"


class ShareTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        t0 = 1_800_000_000
        for i, (base, target) in enumerate([("Autorun/Light", "M 31"), ("Autorun/Light", "NGC 7000"),
                                            ("Plan/Light", "M 31")]):
            d = os.path.join(self.root, *base.split("/"), target)
            os.makedirs(d, exist_ok=True)
            for n in range(3):
                for ext, body in ((".fit", b"FITS"), ("_thn.jpg", b"\xff\xd8" + target.encode())):
                    p = os.path.join(d, NAME.format(t=target, n=n) + ext)
                    with open(p, "wb") as f:
                        f.write(body)
                    os.utime(p, (t0 + i * 100 + n, t0 + i * 100 + n))
        os.makedirs(os.path.join(self.root, "Autorun", "Flat"))
        os.makedirs(os.path.join(self.root, "Preview"))
        self.folder = LocalFolder(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_light_folders(self):
        self.assertEqual(sorted(light_folders(self.folder)), ["Autorun/Light", "Plan/Light"])

    def test_newest(self):
        lights = light_folders(self.folder)
        path, t = newest_thumb(self.folder, lights)
        self.assertTrue(path.startswith("Plan/Light/M 31/") and path.endswith("0002_thn.jpg"), path)
        # the current target's folder wins in each Light folder; the newest of those overall
        path, _ = newest_thumb(self.folder, ["Autorun/Light"], "ngc 7000")
        self.assertIn("/NGC 7000/", path)
        self.assertIsNone(newest_thumb(self.folder, []))

    def test_reader_sends_each_new_thumb_once(self):
        m = RigMonitor(RigSettings(id="air", host="h", share="EMMC Images"), 1000.0)
        got = []
        r = ShareReader(m, None, lambda rid, data, at: got.append((rid, data, at)), open_folder=lambda: self.folder)
        r.poll(1000.0)
        r.poll(1010.0)
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0][:2], ("air", b"\xff\xd8M 31"))

    def test_setting(self):
        with self.assertRaises(ValueError):
            RigSettings(id="n", host="pc", dialect="phd2", share="EMMC")
        self.assertEqual(RigSettings(id="a", host="h", share="EMMC").share_poll_s, 60.0)
