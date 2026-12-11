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
                          (540, "Kontroll 3"), (599, "Mål")])

    def test_stretched_like_race_time(self):
        # Filmen mellan start och målgång är 660 s men sluttiden 600 s: tiderna sträcks.
        ch = self.make(race_end=760.0, finish=600, video_length=670)
        self.assertEqual([c.start for c in ch], [0, 132, 330, 594, 659])

    def test_rules(self):
        ch = self.make()
        self.assertEqual(ch[0].start, 0)
        ends = [c.start for c in ch[1:]] + [610]
        self.assertTrue(all(e - c.start >= 10 for c, e in zip(ch, ends)))
        self.assertGreaterEqual(610 - ch[-1].start, 11)   # sista kapitlet har marginal

    def test_video_ends_5_s_after_finish(self):
        # Som i programmet: videon börjar 5 s före start och slutar 5 s efter målgången.
        for finish in (600, 1796, 3725):
            ch = self.make([120, finish - 30, finish], video_length=finish + 10)
            self.assertEqual(ch[-1].title, "Mål")
            self.assertGreaterEqual(finish + 10 - ch[-1].start, C.MIN_LENGTH + 1)

    def test_close_controls_merged(self):
        ch = self.make([120, 126, 300, 600])
        self.assertEqual([c.title for c in ch], ["Start", "Kontroll 1 och 2", "Kontroll 3", "Mål"])

    def test_short_last_merged(self):
        # Mål-kapitlet flyttas tidigare så att det räcker 11 s ...
        ch = self.make(video_length=607)   # bara 2 s efter målgången
        self.assertEqual((ch[-1].start, ch[-1].title), (596, "Mål"))
        # ... men ligger sista kontrollen för nära slås de ihop.
        ch = self.make([120, 300, 590, 600], video_length=607)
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


class StateTest(unittest.TestCase):
    """Fönstrets läge: kapitlen för den skapade videon och textfilen bredvid den."""

    def setUp(self):
        import os
        import tempfile
        from types import SimpleNamespace
        from ol_video_maker.webapp import Dialogs, State
        self.dir = tempfile.mkdtemp()
        self.old = os.environ.get("OLVM_DATA_DIR")
        os.environ["OLVM_DATA_DIR"] = self.dir
        st = State(Dialogs())
        st.hc_tl = SimpleNamespace(clips=[SimpleNamespace(path="hc.mp4")], duration=3000.0)
        st.ll_tl = SimpleNamespace(clips=[SimpleNamespace(path="ll.mp4")], duration=3000.0)
        st.hc_sync, st.ll_sync = 100.0, 10.0
        self.st = st

    def tearDown(self):
        import os
        if self.old is None:
            os.environ.pop("OLVM_DATA_DIR", None)
        else:
            os.environ["OLVM_DATA_DIR"] = self.old

    def test_flow(self):
        import os
        from test_placing import EXEMPEL
        st = self.st
        self.assertIsNone(st.chapters_info())             # ingen video skapad än
        out = os.path.join(self.dir, "OL-video.mp4")
        # Jonte Kvist (påhittad): 9:00, 19:00, 26:00, mål 30:20. Målgången i filmen vid 30:20.
        st.end_time = 100.0 + 1820
        st.made = st._made_now(out)
        self.assertEqual(st.chapters_info()["missing"], "splits")
        st.set_splits({"text": EXEMPEL})
        st.set_me({"name": ""})
        self.assertEqual(st.chapters_info()["missing"], "me")
        st.set_me({"name": "Jonte Kvist"})
        info = st.chapters_info()
        self.assertIsNone(info["missing"])
        self.assertEqual(info["count"], 5)
        self.assertTrue(info["text"].startswith(
            "0:00 Start\n9:00 Kontroll 1\n19:00 Kontroll 2\n26:00 Kontroll 3\n30:19 Mål\n"))
        self.assertIn("Karta och sträcktider: Livelox", info["text"])
        self.assertEqual(info["file"], "OL-video_kapitel.txt")
        st.save_chapters()
        with open(os.path.join(self.dir, "OL-video_kapitel.txt"), encoding="utf-8") as f:
            self.assertEqual(f.read(), info["text"])


if __name__ == "__main__":
    unittest.main()
