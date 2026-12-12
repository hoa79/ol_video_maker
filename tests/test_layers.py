"""Flyttbart fält (#29): puls, placering, höjd och fart eller klocka som lager ovanpå videon."""
import os
import shutil
import tempfile
import unittest

from ol_video_maker.clock_video import ClockTrack
from ol_video_maker.core import Job, MediaInfo, build_plan, render
from ol_video_maker.fitfile import HeartRate, Terrain
from ol_video_maker.layers import (BAND_H, MAX_H, MIN_H, MIN_SRC_W, Box, active_kind,
                                   active_kinds, corner_box, default_box, placements)
from ol_video_maker.pulse_video import PulseTrack

from test_render import HAVE_FFMPEG, make_clip, pixel


class BoxTest(unittest.TestCase):
    def test_default_is_under_the_film(self):
        self.assertEqual(default_box(640), Box(0, 900, 1280, 180))
        self.assertEqual(default_box(640).src_w, 1280)

    def test_clamped_inside_picture(self):
        b = Box(1800, 1050, 600, 150).clamped()
        self.assertEqual((b.x + b.w, b.y + b.h), (1920, 1080))
        b = Box(-50, -20, 600, 150).clamped()
        self.assertEqual((b.x, b.y), (0, 0))

    def test_height_limits(self):
        self.assertEqual(Box(0, 0, 1900, 10).clamped().h, MIN_H)
        self.assertEqual(Box(0, 0, 1920, 2000).clamped().h, MAX_H)

    def test_narrow_box_still_drawable(self):
        # En för smal ruta görs bredare (eller lägre), så att siffran och kurvan får plats.
        b = Box(0, 0, 100, 180).clamped()
        self.assertGreaterEqual(b.src_w, MIN_SRC_W)
        self.assertGreaterEqual(b.w * BAND_H / b.h, MIN_SRC_W - 1)

    def test_src_w_keeps_shape(self):
        # Dubbelt så hög ruta = allt dubbelt så stort, så duken blir hälften så bred.
        self.assertEqual(Box(0, 0, 1280, 360).src_w, 640)
        self.assertEqual(Box(0, 0, 1280, 180).src_w, 1280)

    def test_from_dict(self):
        self.assertEqual(Box.from_dict({"x": 10.4, "y": "20", "w": 900, "h": 150}),
                         Box(10, 20, 900, 150))
        self.assertIsNone(Box.from_dict({"x": 1}))
        self.assertIsNone(Box.from_dict({"x": "a", "y": 0, "w": 1, "h": 1}))
        self.assertIsNone(Box.from_dict(None))


class PlanTest(unittest.TestCase):
    def _job(self, **kw):
        hr = HeartRate([float(s) for s in range(20)], [150] * 20)
        return Job(["hc.mp4"], "ll.mp4", "ut.mp4", lead_in=0, end_time=5.0,
                   pulse=PulseTrack(hr, offset=0), **kw)

    def _plan(self, job):
        return build_plan(job, [MediaInfo("hc.mp4", 10.0, 1280, 720, True)],
                          MediaInfo("ll.mp4", 10.0, 640, 360, False), "libx264")

    def test_no_box_is_like_before(self):
        plan = self._plan(self._job())
        graph = plan.cmd[plan.cmd.index("-filter_complex") + 1]
        self.assertNotIn("colorkey", graph)
        self.assertTrue(plan.pulse_drawn)

    def test_box_makes_transparent_layer(self):
        plan = self._plan(self._job(boxes={"pulse": Box(40, 200, 900, 150)}))
        graph = plan.cmd[plan.cmd.index("-filter_complex") + 1]
        self.assertIn("colorkey=color=0x000000", graph)
        self.assertIn("[vis0]overlay=x=40:y=200", graph)
        self.assertIn("scale=900:150", graph)
        self.assertTrue(plan.pulse_drawn)
        # Headcam-filmen får hela höjden (inget fält reserverat under den).
        self.assertIn("scale=1280:1080", graph)

    def test_box_for_other_kind_is_ignored(self):
        plan = self._plan(self._job(boxes={"clock": Box(40, 200, 900, 150)}))
        graph = plan.cmd[plan.cmd.index("-filter_complex") + 1]
        self.assertNotIn("colorkey", graph)

    def test_4k_scales_box(self):
        plan = self._plan(self._job(scale=2, boxes={"pulse": Box(40, 200, 900, 150)}))
        graph = plan.cmd[plan.cmd.index("-filter_complex") + 1]
        self.assertIn("[vis0]overlay=x=80:y=400", graph)
        self.assertIn("scale=1800:300", graph)

    def test_active_kind(self):
        self.assertEqual(active_kind(self._job()), "pulse")
        self.assertIsNone(active_kind(Job(["a"], "b", "c")))


class SeveralTest(unittest.TestCase):
    """Flera saker samtidigt (#67, skiss B)."""
    def _job(self, **kw):
        return PlanTest._job(self, clock=ClockTrack(race_start=0.0), **kw)

    def _plan(self, job):
        return PlanTest._plan(self, job)

    def _graph(self, plan):
        return plan.cmd[plan.cmd.index("-filter_complex") + 1]

    def test_order(self):
        self.assertEqual(active_kinds(self._job()), ["pulse", "clock"])
        self.assertEqual(active_kinds(self._job(order=["clock", "pulse"])), ["clock", "pulse"])
        self.assertEqual(active_kinds(self._job(order=["clock", "bogus"])), ["clock", "pulse"])

    def test_first_under_film_rest_in_corner(self):
        plan = self._plan(self._job())
        graph = self._graph(plan)
        self.assertTrue(plan.pulse_drawn and plan.clock_drawn)
        # Pulsen i fältet under filmen (filmen 900 hög), klockan uppe till höger.
        self.assertIn("scale=1280:900", graph)
        c = corner_box("clock", 1, 640)
        self.assertEqual((c.x, c.y), (24, 15))
        self.assertIn(f"[vis1]overlay=x={c.x}:y={c.y}", graph)
        self.assertNotIn("[vis0]", graph)

    def test_order_decides_what_is_under_film(self):
        graph = self._graph(self._plan(self._job(order=["clock", "pulse"])))
        p = corner_box("pulse", 1, 640)
        self.assertIn(f"[vis1]overlay=x={p.x}:y={p.y}", graph)

    def test_all_moved_gives_film_full_height(self):
        boxes = {"pulse": Box(40, 600, 900, 150), "clock": Box(1000, 40, 400, 150)}
        plan = self._plan(self._job(boxes=boxes))
        graph = self._graph(plan)
        self.assertIn("scale=1280:1080", graph)
        self.assertIn("[vis0]overlay=x=40:y=600", graph)
        self.assertIn("[vis1]overlay=x=1000:y=40", graph)

    def test_placements(self):
        self.assertEqual(placements([], {}, 640), {})
        pl = placements(["placing", "pulse", "clock", "terrain"], {}, 640)
        self.assertIsNone(pl["placing"])
        self.assertEqual((pl["pulse"].x, pl["pulse"].y), (24, 15))
        self.assertEqual(pl["clock"].x + pl["clock"].w, 1280 - 24)
        self.assertEqual(pl["terrain"].y, 15 + 150 + 15)
        moved = Box(10, 10, 600, 150)
        self.assertEqual(placements(["pulse"], {"pulse": moved}, 640), {"pulse": moved})


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg saknas")
class RenderTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.hc = os.path.join(self.tmp, "hc.mp4")
        self.ll = os.path.join(self.tmp, "ll.mp4")
        make_clip(self.hc, 3, "1280x720", color_src="color=c=0x3c8c3c")
        make_clip(self.ll, 3, "640x360", color_src="color=c=white", audio=False)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_clock_layer_over_film_is_transparent(self):
        out = os.path.join(self.tmp, "ut.mp4")
        # Klockan överst i filmen: filmen (grön) syns runt siffrorna, ingen svart ruta.
        render(Job([self.hc], self.ll, out, lead_in=0, end_time=2.0,
                   clock=ClockTrack(race_start=0.0), boxes={"clock": Box(0, 300, 900, 180)}))
        r, g, b = pixel(out, 1.0, 860, 310)     # inne i rutan, där inget ritas
        self.assertTrue(g > 100 and r < 100, (r, g, b))
        # Stoppurets grå ring syns i rutan.
        r, g, b = pixel(out, 1.0, 52, 300 + 100)
        self.assertGreater(r, 80)
        # Fältet under filmen är tomt (svart): klockan ligger inte där längre.
        self.assertLess(sum(pixel(out, 1.0, 52, 900 + 100)), 120)


if __name__ == "__main__":
    unittest.main()


class LabelTest(unittest.TestCase):
    """Varje etikett i filtergrafen skapas och används precis en gång, oavsett vilken sak som
    ligger under filmen (två saker fick samma etikett [pband] och blandades ihop)."""
    def test_every_order_of_all_four(self):
        import itertools
        import re
        from ol_video_maker import splits as S
        from ol_video_maker.placing_video import PlacingTrack
        from ol_video_maker.terrain_video import TerrainTrack
        from test_terrain import T0, hilly
        hr0, ter = hilly(1800)
        times = [float(t) for t, _ in hr0]
        hr = HeartRate(times, [v for _, v in hr0], "lopp.fit",
                       Terrain(times, [a for a, _ in ter], [s for _, s in ter]))
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(here, "tools", "readme_bilder", "strecktider_paahittade.tsv"),
                  encoding="utf-8") as f:
            sp = S.parse(f.read())
        hc = MediaInfo("GH010001.MP4", 600.0, 1920, 1080, True)
        ll = MediaInfo("livelox.mp4", 600.0, 1280, 720, False)
        kinds = ["placing", "pulse", "terrain", "clock"]
        for order in itertools.permutations(kinds):
            job = Job([hc.path], ll.path, "ut.mp4", headcam_sync=60, end_time=500,
                      tail_seconds=20, order=list(order),
                      pulse=PulseTrack(hr, offset=T0 - 60),
                      placing=PlacingTrack(sp, [0, 1, 2, 4], me=3, consent=True, race_start=60),
                      terrain=TerrainTrack(hr, offset=T0 - 60),
                      clock=ClockTrack(race_start=60.0))
            with tempfile.TemporaryDirectory() as tmp:
                plan = build_plan(job, [hc], ll, "libx264", font="/f.ttf", tmpdir=tmp)
            graph = plan.cmd[plan.cmd.index("-filter_complex") + 1]
            made, used = {}, {}
            for chain in graph.split(";"):
                head = re.match(r"^((?:\[[^\]]+\])*)", chain).group(1)
                for lab in re.findall(r"\[([^\]:]+)\]", head):
                    used[lab] = used.get(lab, 0) + 1
                tail = re.search(r"((?:\[[^\]]+\])*)$", chain).group(1)
                for lab in re.findall(r"\[([^\]:]+)\]", tail):
                    made[lab] = made.get(lab, 0) + 1
            twice = {k: v for k, v in made.items() if v > 1}
            self.assertEqual(twice, {}, order)
            self.assertEqual((set(made) ^ set(used)) - {"v"}, set(), order)
            self.assertEqual({k for k, v in used.items() if v > 1}, set(), order)
