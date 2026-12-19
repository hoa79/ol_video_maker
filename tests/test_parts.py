"""Delar av loppet (#83): hopslagning, rendering av flera delar till en video."""
import os
import tempfile
import unittest

from ol_video_maker import parts_video
from ol_video_maker.core import Job, probe, build_plan, MediaInfo
from test_render import HAVE_FFMPEG, make_clip, streams


class NormalizeTest(unittest.TestCase):
    def test_sorterar_slar_ihop_och_klipper(self):
        got = parts_video.normalize([(50, 70), (10, 20), (18, 30), (-5, 1), (95, 200)], 100)
        self.assertEqual(got, [(10, 30), (50, 70), (95, 100)])  # (0,1) är för kort
    def test_korta_delar_tas_bort(self):
        self.assertEqual(parts_video.normalize([(10, 11)], 100), [])

    def test_total(self):
        self.assertEqual(parts_video.total([(0, 10), (20, 25)]), 15)


class PlanTest(unittest.TestCase):
    def test_start_time_ersatter_inledningen(self):
        hc = MediaInfo("a.mp4", 600.0, 1920, 1080, True, "30")
        ll = MediaInfo("b.mp4", 300.0, 1280, 720, False, "30")
        job = Job(["a.mp4"], "b.mp4", "o.mp4", headcam_sync=100, livelox_sync=10, lead_in=0,
                  start_time=250, end_time=300)
        plan = build_plan(job, [hc], ll, "libx264")
        self.assertAlmostEqual(plan.duration, 50.0)
        self.assertIn("250.000", plan.cmd)          # -ss 250 i headcam-filen
        self.assertIn("160.000", plan.cmd)          # Livelox: 10 + (250-100)


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg saknas")
class RenderTest(unittest.TestCase):
    def test_tva_delar_blir_en_fil(self):
        with tempfile.TemporaryDirectory() as d:
            hc, ll, out = (os.path.join(d, n) for n in ("hc.mp4", "ll.mp4", "ut.mp4"))
            make_clip(hc, 12, "640x360")
            make_clip(ll, 12, "320x240", audio=False)
            job = Job([hc], ll, out, headcam_sync=2, livelox_sync=1, lead_in=0)
            parts_video.render_parts(job, [(1.0, 4.0), (7.0, 10.0)])
            dur = float(streams(out)["format"]["duration"])
            self.assertAlmostEqual(dur, 6.0, delta=0.6)
            self.assertAlmostEqual(probe(out).duration, dur, delta=0.1)


if __name__ == "__main__":
    unittest.main()
