"""Tester för fönstrets lokala webbserver (webapp.py): skydd, läge, bilder och markeringar."""
import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

from ol_video_maker import villkor
from ol_video_maker.webapp import Dialogs, Server, State

from test_render import HAVE_FFMPEG, make_clip


class WebAppTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.old_data_dir = os.environ.get("OLVM_DATA_DIR")
        os.environ["OLVM_DATA_DIR"] = tempfile.mkdtemp()  # aldrig användarens riktiga mapp
        cls.state = State(Dialogs())
        cls.server = Server(cls.state)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"
        if cls.accept_first:
            cls.post(cls, "accept_terms", {"version": villkor.VERSION})

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        if cls.old_data_dir is None:
            os.environ.pop("OLVM_DATA_DIR", None)
        else:
            os.environ["OLVM_DATA_DIR"] = cls.old_data_dir

    accept_first = True

    def get(self, path, token=True):
        sep = "&" if "?" in path else "?"
        url = self.base + path + (f"{sep}k={self.server.token}" if token else "")
        with urllib.request.urlopen(url, timeout=30) as r:
            return r.status, r.headers.get("Content-Type"), r.read()

    def post(self, name, body, token=True):
        req = urllib.request.Request(self.base + "/api/" + name, data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"}, method="POST")
        if token:
            req.add_header("X-OLVM-Token", self.server.token)
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read())

    def test_needs_token(self):
        for path in ("/", "/api/state", "/frame?src=hc&t=0"):
            with self.assertRaises(urllib.error.HTTPError) as cm:
                self.get(path, token=False)
            self.assertEqual(cm.exception.code, 403)
        with self.assertRaises(urllib.error.HTTPError):
            self.post("mark", {"what": "hc", "t": 1}, token=False)

    def test_wrong_host_refused(self):
        req = urllib.request.Request(f"{self.base}/api/state?k={self.server.token}",
                                     headers={"Host": "evil.example:80"})
        with self.assertRaises(urllib.error.HTTPError) as cm:
            urllib.request.urlopen(req, timeout=10)
        self.assertEqual(cm.exception.code, 403)

    def test_page_and_static(self):
        status, ctype, body = self.get("/")
        self.assertEqual(status, 200)
        self.assertIn(b"OL Video Maker", body)
        for name in ("app.css", "app.js"):
            status, _, _ = self.get("/static/" + name, token=False)
            self.assertEqual(status, 200)
        with self.assertRaises(urllib.error.HTTPError):
            self.get("/static/../webapp.py", token=False)

    def test_state(self):
        _, ctype, body = self.get("/api/state")
        self.assertIn("application/json", ctype)
        s = json.loads(body)
        self.assertIn("hc", s)
        self.assertIn("liveloxWidth", s)

    def test_bye(self):
        req = urllib.request.Request(f"{self.base}/api/bye?k={self.server.token}", data=b"",
                                     method="POST")
        with urllib.request.urlopen(req, timeout=10) as r:
            self.assertEqual(r.status, 204)
        self.assertTrue(self.server.closed)
        self.get("/api/state")  # sidan hörs av igen (t.ex. omladdad)
        self.assertFalse(self.server.closed)

    @unittest.skipUnless(HAVE_FFMPEG, "ffmpeg saknas")
    def test_load_mark_and_frame(self):
        folder = tempfile.mkdtemp()
        hc, ll = os.path.join(folder, "hc.mp4"), os.path.join(folder, "ll.mp4")
        make_clip(hc, 4, "320x180")
        make_clip(ll, 4, "320x180")
        self.post("load", {"which": "headcam", "files": [hc]})
        self.post("load", {"which": "livelox", "files": [ll]})
        for _ in range(100):
            s = json.loads(self.get("/api/state")[2])
            if s["hc"] and s["ll"]:
                break
            threading.Event().wait(0.1)
        self.assertAlmostEqual(s["hc"]["duration"], 4, delta=0.2)
        status, ctype, data = self.get("/frame?src=hc&t=1.5&w=320&h=180")
        self.assertEqual(ctype, "image/jpeg")
        self.assertTrue(data.startswith(b"\xff\xd8"))
        self.assertEqual(s["hc"]["clips"], [0.0])
        # Uppspelning (#82): bilder i dubbel fart och ljudet som WAV, bara för headcam.
        status, ctype, data = self.get("/play?src=hc&t=1&s=1&w=160&h=90&r=2")
        self.assertTrue(ctype.startswith("multipart/x-mixed-replace"))
        self.assertGreaterEqual(data.count(b"\xff\xd8"), 5)
        status, ctype, data = self.get("/audio?src=hc&t=1&s=1")
        self.assertEqual(ctype, "audio/wav")
        self.assertTrue(data.startswith(b"RIFF") and b"WAVE" in data[:16])
        self.assertGreater(len(data), 30000)  # 1 s mono 22050 Hz 16 bitar = 44 kB
        for bad in ("/audio?src=ll&t=1&s=1", "/play?src=hc&t=x", "/audio?src=hc&t=nan"):
            with self.assertRaises(urllib.error.HTTPError) as cm:
                self.get(bad)
            self.assertEqual(cm.exception.code, 404)
        s = self.post("mark", {"what": "hc", "t": 2.0})["state"]
        self.assertEqual(s["hcSync"], 2.0)
        # Slutet får inte ligga före starten.
        r = self.post("mark", {"what": "end", "t": 1.0})
        self.assertIn("error", r)
        self.assertIsNone(r["state"]["endTime"])
        s = self.post("set_width", {"width": 707})["state"]
        self.assertEqual(s["liveloxWidth"], 700)
        # Flera saker (#67): kryssrutor i ordning. Den första ligger under filmen, nästa i ett hörn.
        self.post("set_under", {"what": "pulse", "on": True})
        s = self.post("set_under", {"what": "clock", "on": True})["state"]
        self.assertEqual(s["vis"], ["pulse", "clock"])
        self.assertNotIn("pulse", s["boxes"])
        self.assertEqual((s["boxes"]["clock"]["x"], s["boxes"]["clock"]["y"]), (24, 15))
        # Nertill: klockan läggs under filmen och blir först, pulsen flyttas upp i hörnet.
        s = self.post("set_box", {"kind": "clock", "box": None})["state"]
        self.assertEqual(s["vis"], ["clock", "pulse"])
        self.assertNotIn("clock", s["boxes"])
        self.assertIn("pulse", s["boxes"])
        s = self.post("set_under", {"what": "clock", "on": False})["state"]
        self.assertEqual(s["vis"], ["pulse"])
        # Utan "on" väljs bara den saken (som före #67).
        self.assertEqual(self.post("set_under", {"what": "pulse"})["state"]["vis"], ["pulse"])
        # Flyttbart fält (#29): rutan sparas per sak och hålls inom bilden; null = under filmen.
        s = self.post("set_box", {"kind": "pulse", "box": {"x": 1800, "y": 20, "w": 600, "h": 150}})["state"]
        self.assertEqual(s["boxes"]["pulse"], {"x": 1320, "y": 20, "w": 600, "h": 150})
        self.assertEqual(s["boxLimits"]["bandH"], 180)
        s = self.post("set_box", {"kind": "pulse", "box": None})["state"]
        self.assertNotIn("pulse", s["boxes"])
        self.assertIn("error", self.post("set_box", {"kind": "../x", "box": None}))
        self.assertIn("error", self.post("set_box", {"kind": "clock", "box": {"x": "a"}}))
        s = self.post("set_box", {"kind": "pulse", "box": {"x": 10, "y": 20, "w": 600, "h": 150}})["state"]
        s = self.post("reset_boxes", {})["state"]
        self.assertNotIn("pulse", s["boxes"])
        self.assertEqual(self.post("set_under", {"what": "none"})["state"]["vis"], [])

    @unittest.skipUnless(HAVE_FFMPEG, "ffmpeg saknas")
    def test_short_video_clips(self):
        folder = tempfile.mkdtemp()
        hc, ll = os.path.join(folder, "hc2.mp4"), os.path.join(folder, "ll2.mp4")
        make_clip(hc, 40, "320x180")
        make_clip(ll, 40, "320x180", audio=False)
        self.post("load", {"which": "headcam", "files": [hc]})
        self.post("load", {"which": "livelox", "files": [ll]})
        for _ in range(100):
            s = json.loads(self.get("/api/state")[2])
            if s["hc"] and s["ll"] and s["hc"]["duration"] > 30:
                break
            threading.Event().wait(0.1)
        self.post("mark", {"what": "hc", "t": 2.0})
        self.post("mark", {"what": "ll", "t": 1.0})
        sh = self.post("short_show", {})["state"]["short"]
        names = [c["name"] for c in sh["clips"]]
        self.assertEqual(names[0], "Start")
        self.assertEqual(names[-1], "Målgång")
        self.assertTrue(sh["output"].endswith("OL-video_kort.mp4"))
        self.assertTrue(sh["suggested"])
        n = len(sh["clips"])
        sh = self.post("short_remove", {"i": 1})["state"]["short"]
        self.assertEqual(len(sh["clips"]), n - 1)
        self.assertFalse(sh["suggested"])
        # Samma ställe en gång till: biten finns redan.
        r = self.post("short_add", {"t": 4.0})
        self.assertIn("error", r)
        # Ny start: förvalet görs om när steget visas igen.
        self.post("mark", {"what": "hc", "t": 3.0})
        sh = self.post("short_show", {})["state"]["short"]
        self.assertAlmostEqual(sh["clips"][0]["start"], 2.0)
        self.assertTrue(sh["suggested"])

    def test_reels_choice_and_own_path(self):
        """Reels är det tredje valet i steg 5 och har ett eget filnamn, som går att ändra."""
        st = self.post("set_quality", {"q": 3})["state"]
        self.assertEqual(st["quality"], 3)
        self.assertEqual(self.post("set_quality", {"q": 7})["state"]["quality"], 1)
        self.post("set_output", {"path": os.path.join("mapp", "OL-video.mp4")})
        st = self.post("set_output", {"path": os.path.join("mapp", "mobil.mp4"), "short": True})["state"]
        self.assertEqual(st["output"], os.path.join("mapp", "OL-video.mp4"))
        self.assertEqual(st["short"]["output"], os.path.join("mapp", "mobil.mp4"))
        # Tom ruta: tillbaka till filen bredvid videon.
        st = self.post("set_output", {"path": "", "short": True})["state"]
        self.assertEqual(st["short"]["output"], os.path.join("mapp", "OL-video_kort.mp4"))
        self.post("set_quality", {"q": 1})

    def test_terrain_from_fit(self):
        from ol_video_maker.fitfile import write_fit
        folder = tempfile.mkdtemp()
        fit = os.path.join(folder, "lopp.fit")
        t0 = 1795888000
        write_fit(fit, [(t0 + s, 150) for s in range(120)],
                  [(30 + s * 0.2, 2.0 + (s % 60) / 30) for s in range(120)])
        self.post("set_under", {"what": "terrain"})
        self.post("load_fit", {"file": fit})
        for _ in range(100):
            s = json.loads(self.get("/api/state")[2])
            if s["hr"]:
                break
            threading.Event().wait(0.1)
        self.assertEqual(s["under"], "terrain")   # valet står kvar när filen har höjd och fart
        ter = s["hr"]["terrain"]
        self.assertEqual(ter["altMin"], 30)
        self.assertAlmostEqual(ter["altMax"], 54, delta=1.5)   # utjämnad
        self.assertEqual(len(ter["profile"]), 120)
        self.assertTrue(ter["profile"][0][1].startswith("#"))
        data = json.loads(self.get("/api/terrain")[2])
        self.assertEqual(len(data["alt"]), len(data["speed"]))
        self.assertFalse(s["terrainOn"])          # inte synkat än
        # Synken följer valet: farten vid höjd och fart, pulsen vid puls.
        sync = json.loads(self.get("/api/sync")[2])
        self.assertEqual(sync["kind"], "speed")
        self.assertLessEqual(sync["slow"], sync["fast"])
        self.post("set_under", {"what": "pulse"})
        sync = json.loads(self.get("/api/sync")[2])
        self.assertEqual(sync["kind"], "pulse")
        self.assertEqual(sync["values"][0], 150)
        self.post("remove_fit", {})
        self.post("set_under", {"what": "none"})

    def test_terrain_when_fit_has_no_pulse(self):
        from ol_video_maker.fitfile import write_fit
        folder = tempfile.mkdtemp()
        fit = os.path.join(folder, "gps.fit")
        t0 = 1795888000
        write_fit(fit, [(t0 + s, 0) for s in range(120)],
                  [(30 + s * 0.2, 2.0 + (s % 60) / 30) for s in range(120)])
        self.post("set_under", {"what": "pulse"})
        self.post("load_fit", {"file": fit})
        for _ in range(100):
            s = json.loads(self.get("/api/state")[2])
            if s["hr"]:
                break
            threading.Event().wait(0.1)
        self.assertFalse(s["hr"]["hasPulse"])
        self.assertIsNone(s["hr"]["min"])
        self.assertEqual(s["under"], "terrain")   # filen saknar puls: höjd och fart väljs
        self.assertEqual(json.loads(self.get("/api/sync")[2])["kind"], "speed")
        self.post("set_under", {"what": "pulse"})
        self.post("mark", {"what": "fit", "t": t0 + 10})
        s = json.loads(self.get("/api/state")[2])
        self.assertFalse(s["pulse"])              # ingen puls att visa
        self.assertEqual(json.loads(self.get("/api/sync")[2]), {})
        self.post("remove_fit", {})
        self.post("set_under", {"what": "none"})


class VillkorTest(WebAppTest):
    """Första start: villkoren måste godkännas innan något annat går att göra."""
    accept_first = False

    def post_status(self, name, body):
        try:
            return 200, self.post(name, body)
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_terms_flow(self):
        s = json.loads(self.get("/api/state")[2])
        self.assertFalse(s["termsAccepted"])
        self.assertEqual(s["terms"]["version"], villkor.VERSION)
        self.assertTrue(s["terms"]["points"])
        # Inget annat går att göra innan godkännandet.
        code, r = self.post_status("set_width", {"width": 700})
        self.assertEqual(code, 403)
        self.assertIn("error", r)
        # Fel version (gammal sida) godkänner inte.
        code, r = self.post_status("accept_terms", {"version": villkor.VERSION - 1})
        self.assertIn("error", r)
        self.assertFalse(r["state"]["termsAccepted"])
        r = self.post("accept_terms", {"version": villkor.VERSION})
        self.assertTrue(r["state"]["termsAccepted"])
        self.assertIsNone(r["state"]["terms"])
        self.assertTrue(villkor.is_accepted())
        self.assertNotIn("error", self.post("set_width", {"width": 700}))
        # Nästa start minns godkännandet ...
        self.assertTrue(State(Dialogs()).terms_accepted)
        # ... men en ny version av texten måste godkännas igen.
        old = villkor.VERSION
        try:
            villkor.VERSION = old + 1
            self.assertFalse(State(Dialogs()).terms_accepted)
        finally:
            villkor.VERSION = old

    def test_decline_saves_nothing(self):
        folder = tempfile.mkdtemp()
        old = os.environ["OLVM_DATA_DIR"]
        os.environ["OLVM_DATA_DIR"] = folder
        try:
            state = State(Dialogs())
            state.decline_terms({})
            self.assertTrue(state.quit_requested)
            self.assertFalse(state.terms_accepted)
            self.assertEqual(os.listdir(folder), [])
        finally:
            os.environ["OLVM_DATA_DIR"] = old

    def test_broken_file_means_not_accepted(self):
        path = os.path.join(villkor.data_dir(), villkor.FILE_NAME)
        os.makedirs(villkor.data_dir(), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write("[trasig")
        self.assertFalse(villkor.is_accepted())

    def test_villkor_md_up_to_date(self):
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "docs", "VILLKOR.md")
        with open(path, encoding="utf-8") as f:
            self.assertEqual(f.read(), villkor.as_markdown(),
                             "Kör: python -m ol_video_maker.villkor > docs/VILLKOR.md")

    # Testerna i WebAppTest kräver godkännande; de körs redan där.
    test_load_mark_and_frame = None
    test_short_video_clips = None
    test_reels_choice_and_own_path = None


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg saknas")
class LiveloxSpeedTest(unittest.TestCase):
    """Hastigheten i Livelox: gissningen, eget val och finjusteringen i steg 4."""

    def test_guess_and_choice(self):
        st = State(Dialogs())
        # Headcam 24 s med 8 s extra; Livelox i 4x: 4 s (1 s före starten + 3 s lopp).
        folder = tempfile.mkdtemp()
        hc, ll = os.path.join(folder, "hc.mp4"), os.path.join(folder, "ll.mp4")
        make_clip(hc, 24, "320x180", audio=False)
        make_clip(ll, 4, "320x180", audio=False)
        st.load({"which": "headcam", "files": [hc]})
        st.load({"which": "livelox", "files": [ll]})
        for _ in range(100):
            s = st.snapshot()
            if s["hc"] and s["ll"]:
                break
            threading.Event().wait(0.1)
        self.assertFalse(s["llSpeedBasis"]["race"])
        self.assertEqual(s["llSpeedGuess"], 4)     # 24 / 4 / 1,3
        # Start och målgång: loppet är 12 s i headcam och 3 s i Livelox = 4x
        st.mark({"what": "hc", "t": 4.0})
        st.mark({"what": "ll", "t": 1.0})
        st.mark({"what": "end", "t": 16.0})
        s = st.snapshot()
        self.assertTrue(s["llSpeedBasis"]["race"])
        self.assertEqual((s["llSpeedGuess"], s["llSpeed"], s["llSpeedChosen"]), (4, 4, False))
        st.set_ll_speed({"speed": 8})
        s = st.snapshot()
        self.assertEqual((s["llSpeed"], s["llSpeedChosen"]), (8, True))
        with self.assertRaises(ValueError):
            st.set_ll_speed({"speed": 3})
        self.assertEqual(st.make_job("x.mp4").livelox_speed, 8)
        # Knapparna i steg 4 flyttar i verklig tid: 1 s i headcam = 1/8 s i inspelningen
        st.nudge({"dt": 1.0})
        self.assertAlmostEqual(st.snapshot()["llSync"], 1.125)
        # Ny inspelning: gissa igen
        st.load({"which": "livelox", "files": [ll]})
        for _ in range(100):
            if not st.loading["livelox"]:
                break
            threading.Event().wait(0.1)
        self.assertFalse(st.snapshot()["llSpeedChosen"])


class WindowSizeTest(unittest.TestCase):
    """Fönstret vid start ska få plats på skärmen (#74). Mått i skalade punkter."""

    def test_unknown_screen(self):
        from ol_video_maker.webapp import window_args
        self.assertEqual(window_args(None), ["--window-size=1280,860"])

    def test_big_screen_100(self):
        from ol_video_maker.webapp import window_args
        # 1920 × 1080 vid 100 %, aktivitetsfältet 40 punkter nertill
        self.assertEqual(window_args((0, 0, 1920, 1040)),
                         ["--window-size=1360,1040", "--window-position=280,0"])

    def test_laptop_125(self):
        from ol_video_maker.webapp import window_args
        # 1920 × 1080 vid 125 % = 1536 × 824 utan aktivitetsfältet
        self.assertEqual(window_args((0, 0, 1536, 824)),
                         ["--window-size=1360,824", "--window-position=88,0"])

    def test_laptop_150_maximized(self):
        from ol_video_maker.webapp import window_args
        # 1920 × 1080 vid 150 % = 1280 × 680: för lågt, starta maximerat
        args = window_args((0, 0, 1280, 680))
        self.assertIn("--start-maximized", args)
        self.assertIn("--window-size=1280,680", args)

    def test_small_1366(self):
        from ol_video_maker.webapp import window_args
        args = window_args((0, 0, 1366, 728))
        self.assertNotIn("--start-maximized", args)
        self.assertIn("--window-size=1360,728", args)

    def test_second_screen_offset(self):
        from ol_video_maker.webapp import window_args
        # Huvudskärmen kan ha aktivitetsfältet överst eller till vänster
        self.assertIn("--window-position=148,40", window_args((60, 40, 1536, 800)))
