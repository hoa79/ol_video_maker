"""Kort video för mobilen (stående 9:16): förval, bitar och själva videon."""
import os
import shutil
import subprocess
import tempfile
import unittest

from ol_video_maker.core import VideoMakerError
from ol_video_maker.short_video import (BOTTOM_Y, MAP_VEIL, VEIL_DARK, veil_strength, MAP_MARGIN, MAP_MAX_H, MAP_MAX_W, MAP_TOP, MAX_SECONDS,
                                        W, Clip, ShortJob, add_clip, label, map_size,
                                        render_short, short_path, suggest, total)
from ol_video_maker.splits import Runner, Splits

from test_render import HAVE_FFMPEG, make_clip, pixel, streams


def runner(name, splits):
    return Runner(name=name, club="", place=1, time=splits[-1], status="ok", splits=splits,
                  split_places=[None] * len(splits))


class Suggest(unittest.TestCase):
    def test_without_splits_spreads_clips(self):
        clips = suggest(hc_sync=20, end=1800, duration=1900)
        self.assertEqual(clips[0].name, "Start")
        self.assertEqual(clips[-1].name, "Målgång")
        self.assertEqual(len(clips), 7)
        self.assertLessEqual(total(clips), MAX_SECONDS)
        self.assertAlmostEqual(clips[0].start, 19.0)
        self.assertAlmostEqual(clips[-1].start + clips[-1].length, 1800)
        starts = [c.start for c in clips]
        self.assertEqual(starts, sorted(starts))

    def test_with_splits_takes_interesting_controls(self):
        # Fyra kontroller + mål. Du tappar mest på sträcka 3 och är snabbast på sträcka 1.
        sp = Splits(controls=["31", "32", "33", "34", "Mål"], lengths=[1] * 5, runners=[
            runner("Du", [100, 300, 700, 900, 1000]),
            runner("Bäst", [110, 290, 450, 640, 700]),
        ])
        clips = suggest(hc_sync=10, end=1010, duration=2000, splits=sp, me=0, n_middle=2)
        names = [c.name for c in clips]
        self.assertEqual(names, ["Start", "Kontroll 1", "Kontroll 3", "Målgång"])
        k3 = clips[2]
        # Kontrollbiten slutar strax efter stämplingen (10 + 700 s i headcam).
        self.assertAlmostEqual(k3.start, 10 + 700 - 6)

    def test_controls_follow_race_time(self):
        """#33: med målgång i filmen och sluttid räknas kontrollerna om som splits.race_time."""
        sp = Splits(controls=["31", "32", "33", "34", "Mål"], lengths=[1] * 5, runners=[
            runner("Du", [100, 300, 700, 900, 1000]),
            runner("Bäst", [110, 290, 450, 640, 700]),
        ])
        # Filmen: start 10 s, mål 1210 s (1200 s film för 1000 s lopptid).
        clips = suggest(hc_sync=10, end=1210, duration=2000, splits=sp, me=0, n_middle=2,
                        race_end=1210, finish=1000)
        k3 = [c for c in clips if c.name == "Kontroll 3"][0]
        self.assertAlmostEqual(k3.start, 10 + 700 * 1.2 - 6)
        # Skylten visar lopptiden (som placeringen), inte filmens tid.
        mid = 10 + 700 * 1.2 - 2
        self.assertEqual(label(Clip(mid - 4, 8, "Kontroll 3"), 10, race_end=1210, finish=1000),
                         "Kontroll 3 · 11:38")

    def test_short_race(self):
        clips = suggest(hc_sync=2, end=8, duration=8)
        self.assertEqual([c.name for c in clips], ["Start"])

    def test_add_clip_avoids_overlap_and_limit(self):
        clips = [Clip(10, 8, "Start")]
        self.assertTrue(add_clip(clips, Clip(14, 8), 0, 100))
        self.assertAlmostEqual(clips[1].start, 18)
        self.assertAlmostEqual(clips[1].length, 4)
        clips = [Clip(i * 10, 8) for i in range(7)]  # 56 s: bara 4 s plats kvar
        self.assertTrue(add_clip(clips, Clip(200, 8), 0, 300))
        self.assertAlmostEqual(clips[-1].length, 4)
        self.assertFalse(add_clip(clips, Clip(250, 8), 0, 300))   # nu är minuten full
        self.assertEqual(len(clips), 8)

    def test_label_and_path(self):
        self.assertEqual(label(Clip(100, 8, "Start"), 101), "Start")
        self.assertEqual(label(Clip(1400, 8, "Kontroll 7"), 6), "Kontroll 7 · 23:18")
        self.assertEqual(label(Clip(1400, 8, ""), 6), "23:18")
        self.assertEqual(label(Clip(1400, 8, ""), 6, 3, 7), "Bit 3 av 7 · 23:18")
        self.assertEqual(label(Clip(1400, 8, "Kontroll 7"), 6, 3, 7), "Kontroll 7 · 23:18")
        self.assertTrue(short_path(os.path.join("a", "OL-video.mp4")).endswith("OL-video_kort.mp4"))


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg saknas")
class RenderShort(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.hc1 = os.path.join(self.tmp, "GH010001.MP4")
        self.hc2 = os.path.join(self.tmp, "GH020001.MP4")
        self.ll = os.path.join(self.tmp, "livelox.mp4")
        make_clip(self.hc1, 6, "640x360", "color=c=red")
        make_clip(self.hc2, 6, "640x360", "color=c=blue")
        make_clip(self.ll, 20, "400x400", "color=c=green", audio=False)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_vertical_video_over_chapter_border(self):
        out = os.path.join(self.tmp, "kort.mp4")
        job = ShortJob(headcam_files=[self.hc1, self.hc2], livelox_file=self.ll, output_file=out,
                       clips=[Clip(0.5, 2, "Start"), Clip(5, 2, "Kontroll 1"), Clip(9, 2, "Målgång")],
                       headcam_sync=1, livelox_sync=0)
        render_short(job)
        info = streams(out)
        v = [s for s in info["streams"] if s["codec_type"] == "video"][0]
        a = [s for s in info["streams"] if s["codec_type"] == "audio"][0]
        self.assertEqual((v["width"], v["height"]), (1080, 1920))
        self.assertEqual(v["codec_name"], "h264")
        self.assertEqual(a["codec_name"], "aac")
        self.assertAlmostEqual(float(info["format"]["duration"]), 6.0, delta=0.4)
        # Headcam fyller hela bilden (röd i första biten), även under och till vänster om kartan.
        for x, y in ((100, 1000), (540, 1400), (100, 100)):
            r, g, b = pixel(out, 1.0, x, y)
            self.assertGreater(r, 180, (x, y)); self.assertLess(g, 80, (x, y))
        # Kartan (grön, inget vitt) ligger uppe till höger, ovanpå filmen.
        mw, mh = map_size(400, 400)
        cx, cy = W - MAP_MARGIN - mw // 2, MAP_TOP + mh // 2
        r, g, b = pixel(out, 1.0, cx, cy)
        self.assertGreater(g, 90); self.assertLess(r, 90)
        # Andra kapitlet (blå) syns i sista biten.
        r, g, b = pixel(out, 5.0, 100, 1000)
        self.assertGreater(b, 180); self.assertLess(r, 60)

    def test_map_size(self):
        self.assertEqual(map_size(700, 874), (MAP_MAX_W, MAP_MAX_H))
        self.assertEqual(map_size(1400, 1748), (MAP_MAX_W, MAP_MAX_H))
        w, h = map_size(1920, 1080)                   # liggande inspelning: full bredd
        self.assertEqual(w, MAP_MAX_W); self.assertLess(h, MAP_MAX_H)
        w, h = map_size(320, 1080)                    # smal och hög: full höjd
        self.assertLessEqual(h, MAP_MAX_H); self.assertLess(w, MAP_MAX_W)
        self.assertEqual((w % 2, h % 2), (0, 0))

    def test_white_in_map_is_transparent(self):
        """#56: det vita i kartan tas bort, så filmen syns igenom (med en svag vit slöja).
        Kartans linjer (här en svart ruta mitt i) ligger kvar ovanpå filmen."""
        white = os.path.join(self.tmp, "vit.mp4")
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                        "color=c=white:size=400x500:rate=30:duration=10,"
                        "drawbox=x=150:y=200:w=100:h=100:color=black:t=fill",
                        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", white],
                       check=True)
        out = os.path.join(self.tmp, "kort_vit.mp4")
        job = ShortJob(headcam_files=[self.hc1], livelox_file=white, output_file=out,
                       clips=[Clip(0.5, 2, "Start")], headcam_sync=1, livelox_sync=0)
        render_short(job)
        mw, mh = map_size(400, 500)
        x0 = W - MAP_MARGIN - mw
        r, g, b = pixel(out, 1.0, x0 + mw // 2, MAP_TOP + mh // 8)     # vitt: röd film + slöja
        self.assertGreater(r, 200); self.assertGreater(g, 50); self.assertLess(g, 210)  # filmen anas (slöja 60 %)
        # Svarta rutan syns, men hela kartan är lite genomskinlig (MAP_OPACITY): filmen anas.
        r, g, b = pixel(out, 1.0, x0 + mw // 2, MAP_TOP + mh // 2)
        self.assertLess(r, 130); self.assertGreater(r, 40); self.assertLess(g, 80)

    def test_white_in_map_stays_light_in_dark_film(self):
        """#70: vid natt-OL (svart film) får kartans genomskinliga vita inte bli svart: slöjan
        blir starkare när filmen är mörk, så det vita förblir ljust."""
        night = os.path.join(self.tmp, "GH010002.MP4")
        make_clip(night, 6, "640x360", "color=c=black")
        white = os.path.join(self.tmp, "vit.mp4")
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                        "color=c=white:size=400x500:rate=30:duration=10",
                        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", white],
                       check=True)
        out = os.path.join(self.tmp, "kort_natt.mp4")
        job = ShortJob(headcam_files=[night], livelox_file=white, output_file=out,
                       clips=[Clip(0.5, 2, "Start")], headcam_sync=1, livelox_sync=0)
        render_short(job)
        mw, mh = map_size(400, 500)
        r, g, b = pixel(out, 1.0, W - MAP_MARGIN - mw // 2, MAP_TOP + mh // 2)
        self.assertGreater(min(r, g, b), 180)

    def test_veil_strength(self):
        """Ljus film: den vanliga svaga slöjan. Mörk film: stark slöja. Okänd: den vanliga."""
        self.assertAlmostEqual(veil_strength(200), MAP_VEIL)
        self.assertAlmostEqual(veil_strength(10), VEIL_DARK)
        self.assertAlmostEqual(veil_strength(None), MAP_VEIL)
        self.assertTrue(MAP_VEIL < veil_strength(65) < VEIL_DARK)

    def test_clock_on_top_of_film(self):
        """#57: det som är valt under videon (här klockan) ligger nertill ovanpå filmen, med
        genomskinlig bakgrund: filmen (röd) syns runt siffrorna, och siffrorna är vita."""
        from ol_video_maker.clock_video import ClockTrack
        from ol_video_maker.short_video import BAND_OUT_H, BAND_Y
        out = os.path.join(self.tmp, "kort_klocka.mp4")
        job = ShortJob(headcam_files=[self.hc1], livelox_file=self.ll, output_file=out,
                       clips=[Clip(0.5, 3, "Start")], headcam_sync=1, livelox_sync=0,
                       clock=ClockTrack(race_start=1.0, finish=None))
        render_short(job)
        r, g, b = pixel(out, 2.0, W - 40, BAND_Y + 20)      # tomt i fältet: filmen syns
        self.assertGreater(r, 120); self.assertLess(g, 60)
        # Hela fältet läses en gång: finns det vita siffror?
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", "2.0", "-i", out, "-frames:v", "1",
                              "-vf", f"format=rgb24,crop={W}:{BAND_OUT_H}:0:{BAND_Y}",
                              "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                             capture_output=True, check=True).stdout
        whites = sum(1 for i in range(0, len(raw) - 2, 3)
                     if raw[i] > 200 and raw[i + 1] > 200 and raw[i + 2] > 200)
        self.assertGreater(whites, 500)

    def test_two_things_stacked(self):
        """#67: klocka och placering staplas nertill, den första närmast förloppet."""
        from ol_video_maker.clock_video import ClockTrack
        from ol_video_maker.placing_video import PlacingTrack
        from ol_video_maker.short_video import STACK_OUT_H, band_rows, band_ys
        from ol_video_maker.splits import Splits
        self.assertEqual(band_ys(2), [BOTTOM_Y - STACK_OUT_H, BOTTOM_Y - 2 * STACK_OUT_H])
        self.assertEqual(band_rows(1)[1], 270)
        sp = Splits(controls=["31", "Mål"], lengths=[1, 1], runners=[runner("A", [10, 20])])
        out = os.path.join(self.tmp, "kort_tva.mp4")
        job = ShortJob(headcam_files=[self.hc1], livelox_file=self.ll, output_file=out,
                       clips=[Clip(0.5, 3, "Start")], headcam_sync=1, livelox_sync=0,
                       clock=ClockTrack(race_start=1.0, finish=None),
                       placing=PlacingTrack(sp, [], 0, True, race_start=0.0),
                       order=["clock", "placing"])
        render_short(job)

        def whites(y, h):
            raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", "2.0", "-i", out, "-frames:v",
                                  "1", "-vf", f"format=rgb24,crop={W}:{h}:0:{y}",
                                  "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                                 capture_output=True, check=True).stdout
            return sum(1 for i in range(0, len(raw) - 2, 3)
                       if raw[i] > 200 and raw[i + 1] > 200 and raw[i + 2] > 200)
        y0, y1 = band_ys(2)
        self.assertGreater(whites(y0, STACK_OUT_H), 300)   # klockans siffror
        self.assertGreater(whites(y1, STACK_OUT_H), 50)    # placeringen ovanför

    def test_too_long(self):
        job = ShortJob(headcam_files=[self.hc1], livelox_file=self.ll,
                       output_file=os.path.join(self.tmp, "x.mp4"), clips=[Clip(0, 61)])
        with self.assertRaises(VideoMakerError):
            render_short(job)


if __name__ == "__main__":
    unittest.main()


class LumaOnce(unittest.TestCase):
    """Ljusheten mäts en gång per bit, inte vid varje kodarförsök (#64)."""

    def test_measured_once_per_clip(self):
        from unittest import mock
        from ol_video_maker import short_video as sv
        calls = []
        real = sv.film_luma

        def counting(pieces, flip=False, samples=3):
            calls.append(len(pieces))
            return real(pieces, flip, samples)
        with tempfile.TemporaryDirectory() as tmp:
            hc = os.path.join(tmp, "hc.mp4")
            ll = os.path.join(tmp, "ll.mp4")
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                            "testsrc2=s=640x360:r=30:d=4", "-pix_fmt", "yuv420p", hc], check=True)
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                            "testsrc2=s=320x480:r=30:d=4", "-pix_fmt", "yuv420p", ll], check=True)
            job = sv.ShortJob([hc], ll, os.path.join(tmp, "ut.mp4"), headcam_sync=0,
                              livelox_sync=0, clips=[sv.Clip(0.0, 1.0), sv.Clip(2.0, 3.0)])
            # Första försöket (grafikkortet) går fel, andra (processorn) lyckas.
            with mock.patch.object(sv, "film_luma", counting), \
                    mock.patch.object(sv, "choose_hwaccel", return_value="olvm_finns_inte"):
                sv.render_short(job)
        self.assertEqual(len(calls), 2)
