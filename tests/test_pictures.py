"""ALERT "No new pictures": guiding goes on, but the main camera saves nothing."""

import json
import unittest

from arm.monitor import RigMonitor, RigSettings
from arm.sim import Sim

T0 = 1_800_000_000.0
NOTHING_YET = {"plan": None, "filter": None, "exposure_s": None, "last_frame": None, "last_af": None}


class Rig:
    """A pretend rig on a simulated clock, ticked every second like the real thing."""

    def __init__(self, nina=False, **kw):
        kw.update(dict(dialect="phd2", nina_url="http://pc:1888") if nina else dict(app_port=4700))
        self.t, self.nina, self.done, self.alert_at = T0, nina, 0, None
        self.m = RigMonitor(RigSettings(id="r", units="arcsec", planned_stop_grace_s=600, **kw), T0)
        self.sim = Sim(t0=T0, dialect="phd2" if nina else "asiair")
        self.m.set_link(True, T0)
        self.m.set_app_link(True, T0)
        self.sim.start()

    def guide(self, seconds):
        self.sim.t, end = self.t, self.t + seconds
        self.sim.guide(seconds, 0.5)
        lines, self.sim.lines = self.sim.lines, []
        while self.t < end:
            while lines and lines[0][0] <= self.t:
                self.m.feed_line(lines[0][1], self.t)
                lines.pop(0)
            self.t += 1
            self.m.tick(self.t)
            if self.m.reason == "no_picture" and self.alert_at is None:
                self.alert_at = self.t
        return self

    def app(self, event, **p):
        self.m.feed_app_line(json.dumps({"Event": event, **p}), self.t)
        return self

    def seq(self, state, **p):
        return self.app("Sequence", state=state, progress={
            "cur_plan": {"total": 40, "lapse": self.done}, "cur_target": {"target_name": "M 31"}}, **p)

    def sub(self, exp=300, gap=20):
        """One ASIAIR sub, saved, then a short dither gap."""
        self.seq("frame_start").app("Exposure", state="start", page="plan", exp_us=exp * 1e6).guide(exp)
        self.done += 1
        return self.seq("frame_complete").guide(gap)

    def nina_sub(self, exp):
        self.guide(exp)
        self.m.set_nina({"plan": None, "filter": "L", "exposure_s": exp, "last_af": None,
                         "last_frame": {"ts": round(self.t), "hfr": 2.0, "stars": 100}}, "2.2", self.t)
        return self


class NoPictures(unittest.TestCase):
    def test_normal_plan_stays_quiet(self):
        r = Rig().seq("start")
        for _ in range(12):
            r.sub()
        self.assertIsNone(r.alert_at)

    def test_hung_camera_alerts_after_two_subs_and_five_minutes(self):
        r = Rig().seq("start").sub().sub()
        r.seq("frame_start").guide(1500)
        self.assertEqual((r.m.level, r.m._reason_text()),
                         ("alert", "No new pictures"))
        waited = r.alert_at - (T0 + 640 - 20)          # since the second sub was saved
        self.assertAlmostEqual(waited, 900, delta=5)

    def test_clears_when_a_picture_arrives(self):
        r = Rig().seq("start").sub().guide(1500)
        self.assertEqual(r.m.reason, "no_picture")
        r.sub()
        self.assertEqual(r.m.level, "ok")

    def test_first_sub_never_arrives(self):
        r = Rig().seq("start").seq("frame_start").app("Exposure", state="start", page="plan", exp_us=120e6).guide(700)
        self.assertEqual(r.m.reason, "no_picture")

    def test_long_autofocus_does_not_count(self):
        r = Rig().seq("start").sub().guide(550)
        r.app("AutoFocus", state="start").guide(500).app("AutoFocus", state="complete").guide(200)
        self.assertIsNone(r.alert_at)

    def test_finished_or_stopped_plan_stops_the_clock(self):
        for end in (dict(state="complete"), dict(state="fail", error="aborted")):
            r = Rig().seq("start").sub()
            r.app("Sequence", **end).guide(3000)
            self.assertIsNone(r.alert_at, end)

    def test_plan_that_fails_by_itself_still_alerts(self):
        r = Rig().seq("start").sub().app("Sequence", state="fail", error="device not connected").guide(1000)
        self.assertEqual(r.m.reason, "no_picture")

    def test_guiding_without_a_plan_stays_quiet(self):
        self.assertIsNone(Rig().guide(4000).alert_at)

    def test_missed_message_is_made_up_by_the_count(self):
        r = Rig().seq("start").sub().guide(600)
        r.done += 2                                     # saved while the app link was reconnecting
        r.seq("frame_start").guide(600)
        self.assertIsNone(r.alert_at)

    def test_lost_app_link_is_not_an_alert(self):
        r = Rig().seq("start").sub()
        r.m.set_app_link(False, r.t)
        self.assertIsNone(r.guide(4000).alert_at)

    def test_disarmed_and_turned_off(self):
        r = Rig().seq("start").sub()
        r.m.command("disarm", r.t)
        self.assertIsNone(r.guide(4000).alert_at)
        self.assertIsNone(Rig(picture_alert=False).seq("start").sub().guide(4000).alert_at)

    def test_nina(self):
        r = Rig(nina=True).guide(600)
        r.nina_sub(60).nina_sub(60).nina_sub(1200)      # a first long sub after short ones
        self.assertIsNone(r.alert_at)
        r.guide(2600)
        self.assertIsNone(r.alert_at)
        r.guide(150)
        self.assertEqual(r.m.reason, "no_picture")      # 2 x 1200 + 300 s

    def nina_link(self, **kw):
        r = Rig(nina=True, **kw)
        r.m.set_nina(dict(NOTHING_YET), "2.2", r.t)
        return r

    def test_nina_first_picture_never_arrives(self):
        r = self.nina_link().guide(2650)
        self.assertIsNone(r.alert_at)
        r.guide(100)
        self.assertEqual(r.m.reason, "no_picture")
        r.nina_sub(60)
        self.assertEqual(r.m.level, "ok")               # a picture at last

    def test_nina_long_first_sub_stays_quiet(self):
        self.assertIsNone(self.nina_link().guide(300).nina_sub(1800).guide(600).alert_at)

    def test_nina_monitor_restarted_after_pictures_stopped(self):
        r = Rig(nina=True)                              # the last picture is an hour old: not a new one
        r.m.set_nina({**NOTHING_YET, "exposure_s": 600, "last_frame": {"ts": round(T0 - 3600), "hfr": 2.0,
                                                                      "stars": 100}}, "2.2", r.t)
        self.assertEqual(r.guide(2750).m.reason, "no_picture")

    def test_nina_never_reached_disarmed_or_turned_off(self):
        r = Rig(nina=True)
        r.m.set_nina(None, None, r.t)
        self.assertIsNone(r.guide(4000).alert_at)       # its pictures can't be seen, so nothing is known
        r = self.nina_link().guide(60)
        r.m.command("disarm", r.t)
        self.assertIsNone(r.guide(4000).alert_at)
        self.assertIsNone(self.nina_link(picture_alert=False).guide(4000).alert_at)


if __name__ == "__main__":
    unittest.main()
