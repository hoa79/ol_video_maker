"""Tester för YouTube-kapitlen (chapters.py). Inga riktiga sträcktider: tiderna är påhittade."""
import unittest

from ol_video_maker import chapters as C


class TitleTest(unittest.TestCase):
    def test_titles(self):
        self.assertEqual(C.chapter_title(["Start"]), "Start")
        self.assertEqual(C.chapter_title(["3"]), "Kontroll 3")
        self.assertEqual(C.chapter_title(["3", "4"]), "Kontroll 3 och 4")
        self.assertEqual(C.chapter_title(["3", "4", "5"]), "Kontroll 3–5")
        self.assertEqual(C.chapter_title(["12", "Mål"]), "Kontroll 12 och mål")
        self.assertEqual(C.chapter_title(["Mål"]), "Mål")
        self.assertEqual(C.chapter_title(["Start", "1"]), "Start och kontroll 1")

    def test_stamp(self):
        self.assertEqual(C.stamp(0), "0:00")
        self.assertEqual(C.stamp(754), "12:34")
        self.assertEqual(C.stamp(3754), "1:02:34")
        self.assertEqual(C.stamp(65, long=True), "0:01:05")


class MakeTest(unittest.TestCase):
    # Påhittat lopp: kontroller efter 2, 5 och 9 min, mål efter 10 min.
    PUNCH = [120, 300, 540, 600]

    def make(self, punches=None, **kw):
        args = dict(race_start=100.0, race_end=None, finish=None, video_start=95.0,
                    video_length=600 + 5 + 5)
        args.update(kw)
        return C.make(punches or self.PUNCH, **args)

    def test_one_per_control_5_s_before(self):
        ch = self.make()
        self.assertEqual([(c.start, c.title) for c in ch],
                         [(0, "Start"), (120, "Kontroll 1"), (300, "Kontroll 2"),
                          (540, "Kontroll 3"), (600, "Mål")])

    def test_stretched_like_race_time(self):
        # Filmen mellan start och målgång är 660 s men sluttiden 600 s: tiderna sträcks.
        ch = self.make(race_end=760.0, finish=600, video_length=670)
        self.assertEqual([c.start for c in ch], [0, 132, 330, 594, 660])

    def test_rules(self):
        ch = self.make()
        self.assertEqual(ch[0].start, 0)
        ends = [c.start for c in ch[1:]] + [610]
        self.assertTrue(all(e - c.start >= 10 for c, e in zip(ch, ends)))

    def test_close_controls_merged(self):
        ch = self.make([120, 126, 300, 600])
        self.assertEqual([c.title for c in ch], ["Start", "Kontroll 1 och 2", "Kontroll 3", "Mål"])

    def test_short_last_merged(self):
        ch = self.make(video_length=607)   # bara 2 s efter målgången
        self.assertEqual(ch[-1].title, "Kontroll 3 och mål")

    def test_missing_control_skipped(self):
        ch = self.make([120, None, 540, 600])
        self.assertEqual([c.title for c in ch], ["Start", "Kontroll 1", "Kontroll 3", "Mål"])

    def test_too_few(self):
        self.assertEqual(self.make([600]), [])   # bara start och mål: för få
        self.assertEqual(C.make([5, 10], 0.0, None, None, 0.0, 20.0), [])

    def test_text(self):
        t = C.text(self.make(), "Karta och sträcktider: Livelox")
        self.assertTrue(t.startswith("0:00 Start\n2:00 Kontroll 1\n"))
        self.assertTrue(t.endswith("\n\nKarta och sträcktider: Livelox\n"))
        self.assertEqual(C.text([]), "")


if __name__ == "__main__":
    unittest.main()
