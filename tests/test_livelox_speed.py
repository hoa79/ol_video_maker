"""Livelox inspelat i högre fart (t.ex. 4x) saktas ner till verklig tid."""
import os
import shutil
import subprocess
import tempfile
import unittest

from ol_video_maker.core import (Job, guess_livelox_speed, livelox_seek, livelox_slowdown,
                                 render)

from test_render import make_clip, pixel

HAVE_FFMPEG = shutil.which("ffmpeg") is not None


class Mapping(unittest.TestCase):
    def test_seek_1x_unchanged(self):
        # 1x: samma som förut (headcam-tid - headcam-start + Livelox-start)
        self.assertEqual(livelox_seek(100.0, 30.0, 10.0, 1.0, 1000.0), (80.0, 0.0))

    def test_seek_4x(self):
        # 60 s efter starten i headcam = 15 s efter starten i en 4x-inspelning
        self.assertEqual(livelox_seek(90.0, 30.0, 10.0, 4.0, 1000.0), (25.0, 0.0))

    def test_seek_before_recording(self):
        # Starten är 2 s in i inspelningen och videon börjar 20 s före starten. I 4x räcker
        # de 2 s till 8 s i verklig tid; de första 12 s blir svarta.
        self.assertEqual(livelox_seek(10.0, 30.0, 2.0, 4.0, 1000.0), (0.0, 12.0))

    def test_seek_after_end(self):
        self.assertEqual(livelox_seek(500.0, 0.0, 0.0, 4.0, 100.0), (99.0, 0.0))

    def test_slowdown_filter(self):
        self.assertEqual(livelox_slowdown(1.0, "30"), "")
        self.assertEqual(livelox_slowdown(4.0, "30000/1001"),
                         "setpts=(PTS-STARTPTS)*4,framerate=fps=30000/1001,")
        # Kamerans 60 bilder per sekund: toningen görs i högst 30 (#64, mycket snabbare).
        self.assertEqual(livelox_slowdown(4.0, "60000/1001"),
                         "setpts=(PTS-STARTPTS)*4,framerate=fps=30,")

    def test_guess_whole_lengths(self):
        # Headcam-filmen har bara loppet
        for speed in (1, 2, 4, 8, 16):
            self.assertEqual(guess_livelox_speed(60 * 60, 60 * 60 / speed), speed)
        # Headcam-filmen har extra tid före starten och efter målgången (kodgranskningen)
        self.assertEqual(guess_livelox_speed(60 * 60, 10 * 60), 4)   # 40 min lopp + 20, 4x
        self.assertEqual(guess_livelox_speed(45 * 60, 7.5 * 60), 4)  # 30 min lopp + 15, 4x
        self.assertEqual(guess_livelox_speed(60 * 60, 40 * 60), 1)   # 40 min lopp + 20, 1x
        self.assertEqual(guess_livelox_speed(70 * 60, 15 * 60), 4)   # 60 min lopp + 10, 4x
        self.assertEqual(guess_livelox_speed(50 * 60, 5 * 60), 8)    # 40 min lopp + 10, 8x
        self.assertIsNone(guess_livelox_speed(0, 10))

    def test_guess_from_race(self):
        # Med start och målgång markerade jämförs bara loppet, även med mycket extra tid.
        self.assertEqual(guess_livelox_speed(90 * 60, 10 * 60, 40 * 60, 10 * 60), 4)
        self.assertEqual(guess_livelox_speed(90 * 60, 5 * 60, 40 * 60, 5 * 60), 8)
        self.assertEqual(guess_livelox_speed(90 * 60, 41 * 60, 40 * 60, 40.5 * 60), 1)


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg saknas")
class SlowRender(unittest.TestCase):
    def test_4x_map_in_real_time(self):
        d = tempfile.mkdtemp()
        try:
            hc = os.path.join(d, "GS010001.MP4")
            make_clip(hc, 24, "640x360")
            # Livelox i 4x: 3 s röd, 3 s grön = 12 s röd och 12 s grön i verklig tid.
            ll = os.path.join(d, "livelox.mp4")
            subprocess.run(["ffmpeg", "-v", "error", "-y",
                            "-f", "lavfi", "-i", "color=c=red:s=320x540:r=30:d=3",
                            "-f", "lavfi", "-i", "color=c=green:s=320x540:r=30:d=3",
                            "-filter_complex", "[0:v][1:v]concat=n=2:v=1[v]", "-map", "[v]",
                            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", ll],
                           check=True)
            out = os.path.join(d, "ut.mp4")
            # Starten 4 s in i headcam och 1 s in i inspelningen: videon börjar 4 s före
            # starten, då är kartan 0 s in (4 s verklig tid = 1 s i 4x).
            render(Job(headcam_files=[hc], livelox_file=ll, output_file=out, lead_in=4,
                       headcam_sync=4, livelox_sync=1, livelox_speed=4, credit_text=None,
                       encoder="libx264"))
            x, y = 1920 - 320, 540
            r, g, _ = pixel(out, 9.0, x, y)     # 9 s i videon = 2,25 s i inspelningen
            self.assertGreater(r, 150)
            self.assertLess(g, 100)
            r, g, _ = pixel(out, 18.0, x, y)    # 18 s i videon = 4,5 s i inspelningen
            self.assertLess(r, 100)
            self.assertGreater(g, 80)
        finally:
            shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
