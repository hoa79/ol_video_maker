"""Fönstret i OL Video Maker, byggt med HTML (samma utseende som UX-skisserna).

Programmet startar en liten webbserver som bara den egna datorn når (127.0.0.1) och
öppnar sidan i ett eget appfönster i Microsoft Edge (finns i Windows 10 och 11). Edge
ritar text och bilder skarpt i alla skalningar (125 %, 150 % …). Inga nya program eller
bibliotek behövs: servern är Pythons egen http.server, och filväljarna är Windows egna
(i Windows via Windows egna rutor, annars via tkinter).

Guiden har fem steg:
1. Välj filmer (och frivilligt vad som visas i videon: puls, höjd och fart, placering
   och/eller klocka, #67)
   1b. Placering (bara om man valt placering): klistra in sträcktider från Livelox
2. Synka starten (bläddra fram samma ögonblick i båda filmerna)
   2b. Synka klockan (bara om man valt puls eller höjd och fart): med puls synkas klockan
       mot pulskurvan, med höjd och fart mot fartkurvan
3. Välj slutet
4. Titta på en provbit
5. Skapa videon: Full HD, 4K eller Reels för mobilen (en stående video på ca 1 minut,
   bitarna väljs i en ruta)

Sidan (web/index.html, app.css, app.js) frågar servern efter läget med /api/state och
skickar knapptryck till /api/<åtgärd>. Bilder ur filmerna hämtas med /frame och /play.
"""

from __future__ import annotations

import json
import mimetypes
import os
import queue
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, urlparse

from . import __version__, speedcache, vila, villkor
from .core import (DEFAULT_CREDIT, DEFAULT_LIVELOX_WIDTH, LIVELOX_SPEEDS, OUT_W, PLACING_CREDIT,
                   Job, guess_livelox_speed, MediaInfo, VideoMakerError, check_tools,
                   ensure_mp4, find_tool, format_time, half_fps, is_packaged, probe, render,
                   sort_headcam_files)
from .filedialogs import ask_open, ask_save
from .fitfile import HeartRate, Terrain, load_fit, pace_text
from .frames import PLAY_MAX_SECONDS, Timeline, clamp_rate, grab_frame, mjpeg_command, wav_command
from .clock_video import ClockTrack
from . import layers
from .placing_video import PlacingTrack, svg_at
from .pulse_video import PulseTrack
from .terrain_video import TerrainTrack
from . import short_video
from . import parts_video
from . import chapters as chaptermod
from .chapters import chapters_path
from . import splits as splitmod
from .short_video import Clip, ShortJob, render_short

WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
GUIDE_URL = "https://github.com/hoa79/ol_video_maker/blob/main/docs/GUIDE.md"
FIT_TYPES = [("Fil från klockan", "*.fit *.FIT *.zip *.ZIP"), ("Alla filer", "*.*")]
VIDEO_TYPES = [("Videofiler", "*.mp4 *.MP4 *.mov *.MOV *.mkv *.webm *.avi"), ("Alla filer", "*.*")]
LEAD_IN = 5.0          # sekunder före starten som tas med i videon
AFTER_FINISH = 5.0     # sekunder efter målgången (klockan syns stanna, grön)
PREVIEW_SECONDS = 20   # längd på provvideor
PREVIEW_PREFIX = "OL_Video_provvideo_"
BENCH_SECONDS = 6.0    # så lång provbit som skapas för att mäta datorns hastighet
MODES = ("1", "2", "2f")  # Full HD, 4K, 4K med halva bildfrekvensen
FAST_FACTOR = 1.6        # så mycket fortare halva bildfrekvensen gick (4K, riktig GoPro-film: 1,45-1,73)
MIN_LEARN_SECONDS = 20.0  # kortare videor än så används inte för att lära sig hastigheten
LW_MIN, LW_MAX = 320, 960
MAX_FRAME = (1920, 1080)
HEARTBEAT_TIMEOUT = 8.0   # sekunder utan kontakt från sidan innan programmet avslutas
# Medan en video skapas: ett minimerat fönster frågar sällan (webbläsaren sparar ström), så
# programmet väntar mycket längre innan det tror att fönstret är stängt. Stängs fönstret på
# riktigt säger sidan till (/api/bye) och då avslutas programmet direkt.
HEARTBEAT_TIMEOUT_RUNNING = 600.0
FIRST_CONTACT_TIMEOUT = 90.0
CREATE_NO_WINDOW = 0x08000000


def fmt(seconds: Optional[float]) -> str:
    """02:15,4 (svenskt decimaltecken)."""
    if seconds is None:
        return "–"
    return format_time(seconds).replace(".", ",")


def fmt_long(seconds: float) -> str:
    """Längd i ord, t.ex. "45 min 30 s"."""
    s = int(round(seconds))
    h, m, s = s // 3600, (s % 3600) // 60, s % 60
    if h:
        return f"{h} tim {m} min"
    if m:
        return f"{m} min {s} s"
    return f"{s} s"


def _open_file(path: str) -> None:
    try:
        if os.name == "nt":
            os.startfile(path)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
    except Exception:
        pass


def _open_folder(path: str) -> None:
    if os.name == "nt" and os.path.isfile(path):
        try:
            subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
            return
        except OSError:
            pass
    _open_file(os.path.dirname(os.path.abspath(path)))


# Hjälpsidorna: (fil i Windows-paketet, fil i repot). open_help öppnar en av dem.
HELP_PAGES = {"guide": ("Guide.html", "GUIDE.md"),
              "villkor": ("Villkor.html", "VILLKOR.md"),
              "installera": ("Installationsguide.html", "INSTALLERA.md")}


def _guide_path(page: str = "guide") -> Optional[str]:
    """Guiden (eller villkoren) som följer med programmet, om den finns."""
    html, md = HELP_PAGES.get(page, HELP_PAGES["guide"])
    roots = []
    if is_packaged():
        roots.append(os.path.dirname(os.path.abspath(sys.executable)))
    roots.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    for root in roots:
        for name in (html, os.path.join("docs", md)):
            p = os.path.join(root, name)
            if os.path.isfile(p):
                return p
    return None


def _remove_old_previews() -> None:
    """Städa bort provvideor från tidigare körningar (låsta filer hoppas över)."""
    folder = tempfile.gettempdir()
    try:
        names = os.listdir(folder)
    except OSError:
        return
    for name in names:
        if name.startswith(PREVIEW_PREFIX) and name.endswith(".mp4"):
            try:
                os.remove(os.path.join(folder, name))
            except OSError:
                pass


def clip_names(tl: Optional[Timeline]) -> str:
    if not tl:
        return ""
    return " + ".join(os.path.basename(c.path) for c in tl.clips)


# ---------------------------------------------------------------------------
# Filväljare (Windows egna rutor, se filedialogs.py; alltid i huvudtråden)
# ---------------------------------------------------------------------------


class Dialogs:
    """Kör filväljarna i huvudtråden. Webbserverns trådar lämnar in en beställning och väntar."""

    def __init__(self) -> None:
        self.jobs: "queue.Queue[tuple]" = queue.Queue()
        self._root = None

    def call(self, fn: Callable[[Any], Any]) -> Any:
        done = threading.Event()
        box: Dict[str, Any] = {}
        self.jobs.put((fn, done, box))
        done.wait()
        if "error" in box:
            raise box["error"]
        return box.get("result")

    def run_pending(self, timeout: float) -> None:
        try:
            fn, done, box = self.jobs.get(timeout=timeout)
        except queue.Empty:
            return
        try:
            box["result"] = fn(self.tk)
        except Exception as e:  # visas för användaren som ett fel
            box["error"] = e
        finally:
            done.set()

    def tk(self):
        import tkinter as tk
        if self._root is None:
            if os.name == "nt":
                _dpi_aware()
            self._root = tk.Tk()
            self._root.withdraw()
        root = self._root
        # Rutan ska hamna framför appfönstret.
        root.attributes("-topmost", True)
        root.lift()
        root.update()
        return root

    def close(self) -> None:
        if self._root is not None:
            try:
                self._root.destroy()
            except Exception:
                pass
            self._root = None


def _dpi_aware() -> None:
    """Skarpa filväljare i Windows med skalning (125 %, 150 % …)."""
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)  # type: ignore[attr-defined]
    except Exception:
        try:
            import ctypes
            ctypes.windll.user32.SetProcessDPIAware()  # type: ignore[attr-defined]
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Programmets läge
# ---------------------------------------------------------------------------


class State:
    """Allt användaren har valt. Sidan läser det med /api/state."""

    def __init__(self, dialogs: Dialogs) -> None:
        self.dialogs = dialogs
        self.lock = threading.RLock()
        self.hc_tl: Optional[Timeline] = None
        self.ll_tl: Optional[Timeline] = None
        self.hc_infos: List[MediaInfo] = []
        self.ll_info: Optional[MediaInfo] = None
        self.loading: Dict[str, bool] = {"headcam": False, "livelox": False, "fit": False}
        self.errors: Dict[str, Optional[str]] = {"headcam": None, "livelox": None, "fit": None}
        self.hc_sync: Optional[float] = None
        self.ll_sync: Optional[float] = None
        self.end_time: Optional[float] = None
        # Farten i Livelox vid inspelningen. Tills användaren väljer själv gissar programmet
        # ur filmernas längd (en inspelning i 4x är ungefär en fjärdedel så lång).
        self.ll_speed_chosen: Optional[int] = None
        self.hr: Optional[HeartRate] = None
        self.hr_id = 0
        self.fit_start: Optional[float] = None
        self._tinfo: Optional[tuple] = None   # (hr_id, fakta om höjd och fart)
        # Det som visas i videon (#67): "pulse", "terrain", "placing" och/eller "clock" (klocka
        # med tid sedan start), i den ordning de valdes. Den första ligger i fältet under filmen
        # (om den inte är flyttad), resten uppe i hörnen (layers.placements). Inget är förvalt.
        self.vis: List[str] = []
        # Placeringen: inklistrade sträcktider (bara i minnet), vem du är och vilka som syns.
        self.splits_text = ""
        self.splits: Optional[splitmod.Splits] = None
        self.splits_id = 0
        # Den senast skapade videon (Full HD/4K): var den börjar och slutar i headcam-filmen,
        # så att kapitlen räknas för just den videon även om sträcktiderna klistras in efteråt.
        self.made: Optional[Dict[str, Any]] = None
        self.me: Optional[str] = None       # ditt namn, "" = Ingen (visa bara linjen)
        self.shown: List[str] = []          # namnen på dem som syns (utom du)
        self.consent = False                # får inte vara förifylld (juristen)
        self.hc_flip = False
        self.livelox_width = DEFAULT_LIVELOX_WIDTH
        # Var puls, placering, höjd och fart eller klocka ligger i videon (#29), per sak.
        # Saknas saken här ligger fältet under filmen som förut.
        self.boxes: Dict[str, layers.Box] = {}
        self.output = ""
        self.quality = 1  # 1 = Full HD, 2 = 4K, 3 = kort video för mobilen (Reels)
        self.short_output: Optional[str] = None  # None = bredvid videon, som OL-video_kort.mp4
        # 4K görs med kamerans bildfrekvens. "Snabbare" under 4K-kortet ger halva
        # (t.ex. 30 i stället för 60 bilder/s), som går mycket snabbare att skapa.
        self.fast4k = False
        # Hur snabbt datorn skapar video (sekunder video per sekund) i Full HD (1) och 4K (2),
        # för den sorts filmer som är valda. Tiden räknas fram ur längden, så att ändrad start
        # eller målgång inte kräver någon ny provvideo. Se speedcache.py.
        # Nycklar: "1" Full HD, "2" 4K och "2f" 4K med halva bildfrekvensen (snabbare).
        self.speeds: Dict[str, Optional[float]] = {m: None for m in MODES}
        self.bench_key = None
        self.bench_running = False
        self.bench_cancel = False
        self.tools_error: Optional[str] = None
        # Pågående video (provvideo eller den riktiga)
        self.running = False
        self.cancel = False
        self.proc: Optional[subprocess.Popen] = None
        self.render: Dict[str, Any] = {"kind": None, "text": "", "progress": 0.0, "ok": None,
                                       "path": None, "error": None, "slept": 0, "awake": False, "seq": 0}
        self.current_output = ""
        # Villkoren (ansvarsfriskrivningen) måste godkännas innan programmet används.
        self.terms_accepted = villkor.is_accepted()
        self.quit_requested = False
        # Kort video (Reels i steg 5): bitarna. None = inget förval gjort än för de här filmerna.
        self.clips: Optional[List[Clip]] = None
        self.clips_key: Optional[tuple] = None  # start, slut och sträcktider när förvalet gjordes
        self.clips_suggested = False  # bitarna är förvalet (inget tillagt eller borttaget)
        # Delar av loppet i Full HD och 4K (#83, Avancerade val i steg 5). None = hela loppet.
        self.parts: Optional[List[Tuple[float, float]]] = None

    # --- läget som JSON ---
    def snapshot(self) -> Dict[str, Any]:
        with self.lock:
            def tl_info(tl: Optional[Timeline]):
                if tl is None:
                    return None
                return {"names": clip_names(tl), "duration": tl.duration, "fps": tl.fps,
                        "files": [os.path.basename(c.path) for c in tl.clips],
                        # Var varje fil börjar: uppspelningen går en fil i taget.
                        "clips": [c.start for c in tl.clips],
                        "length": fmt_long(tl.duration)}
            hr = self.hr
            hr_info = None
            if hr is not None:
                hr_info = {"id": self.hr_id, "name": hr.name, "start": hr.start, "end": hr.end,
                           "duration": hr.duration, "hasPulse": hr.has_pulse,
                           "min": min(hr.bpm) if hr.bpm else None,
                           "max": max(hr.bpm) if hr.bpm else None,
                           "minutes": max(1, round(hr.duration / 60)),
                           "zones": hr.zones, "zoneSource": hr.zone_source,
                           "terrain": self._terrain_info()}
            return {
                "version": __version__,
                "toolsError": self.tools_error,
                "hc": tl_info(self.hc_tl), "ll": tl_info(self.ll_tl),
                "loading": dict(self.loading), "errors": dict(self.errors),
                "hcSync": self.hc_sync, "llSync": self.ll_sync, "endTime": self.end_time,
                "llSpeed": self.ll_speed(), "llSpeedGuess": self.ll_speed_guess(),
                "llSpeedBasis": self.ll_speed_basis(),
                "llSpeedChosen": self.ll_speed_chosen is not None, "llSpeeds": list(LIVELOX_SPEEDS),
                "flip": self.hc_flip, "liveloxWidth": self.livelox_width,
                "lwMin": LW_MIN, "lwMax": LW_MAX, "outW": OUT_W,
                # Var varje vald sak ligger; saknas den här ligger den i fältet under filmen.
                "boxes": {kd: b.to_dict() for kd, b in self.placements().items() if b},
                "boxLimits": {"minH": layers.MIN_H, "maxH": layers.MAX_H, "bandH": layers.BAND_H,
                              "minSrcW": layers.MIN_SRC_W, "maxSrcW": layers.MAX_SRC_W},
                "hr": hr_info, "fitStart": self.fit_start,
                "pulse": self.pulse_track() is not None,
                "under": self.vis[0] if self.vis else "none", "vis": list(self.vis),
                "placingOn": self.placing_track() is not None,
                "terrainOn": self.terrain_track() is not None,
                "clockOn": "clock" in self.vis,
                "placing": self.placing_info(),
                "chapters": self.chapters_info(),
                "videoLength": self.video_length(), "leadIn": LEAD_IN, "afterFinish": AFTER_FINISH,
                "previewSeconds": PREVIEW_SECONDS,
                "output": self.output, "quality": self.quality,
                "fast4k": self.fast4k, "canFast": self._can_fast(),
                "fpsFast": self._fps_label(self._mode_fps("2f")),
                "fpsCam": self._fps_label(self.hc_infos[0].fps if self.hc_infos else None),
                "estimates": {m: self.estimate(m) for m in MODES},
                "benchRunning": self.bench_running,
                "running": self.running, "render": dict(self.render),
                "termsAccepted": self.terms_accepted,
                "terms": None if self.terms_accepted else villkor.as_dict(),
                "short": self.short_info(),
                "parts": self.parts_info(),
            }

    def video_length(self) -> float:
        if not self.hc_tl or self.hc_sync is None:
            return 0.0
        if self.parts:
            return parts_video.total(self.parts)
        return max(0.0, self.video_end() - max(0.0, self.hc_sync - LEAD_IN))

    def video_end(self) -> float:
        """Där videon slutar i headcam-filmen: 5 s efter målgången, eller filmens slut.
        Banden och klockan använder själva målgången (end_time)."""
        if self.end_time is None:
            return self.hc_tl.duration
        return min(self.hc_tl.duration, self.end_time + AFTER_FINISH)

    def pulse_track(self) -> Optional[PulseTrack]:
        if "pulse" not in self.vis or self.hr is None or not self.hr.has_pulse or self.fit_start is None or self.hc_sync is None or not self.hc_tl:
            return None
        end = self.end_time if self.end_time is not None else self.hc_tl.duration
        return PulseTrack(self.hr, offset=self.fit_start - self.hc_sync,
                          graph_start=max(0.0, self.hc_sync - LEAD_IN), graph_end=end)

    def _terrain_info(self) -> Optional[Dict[str, Any]]:
        """Räknas en gång per fil (läget hämtas många gånger i sekunden)."""
        if self._tinfo is None or self._tinfo[0] != self.hr_id:
            self._tinfo = (self.hr_id, _terrain_info(self.hr.terrain if self.hr else None))
        return self._tinfo[1]

    def terrain_track(self) -> Optional[TerrainTrack]:
        if "terrain" not in self.vis or self.hr is None or self.hr.terrain is None \
                or self.fit_start is None or self.hc_sync is None or not self.hc_tl:
            return None
        end = self.end_time if self.end_time is not None else self.hc_tl.duration
        return TerrainTrack(self.hr, offset=self.fit_start - self.hc_sync,
                            graph_start=max(0.0, self.hc_sync - LEAD_IN), graph_end=end)

    # --- placeringen ---
    def _index(self, name: Optional[str]) -> Optional[int]:
        if not name or self.splits is None:
            return None
        for i, r in enumerate(self.splits.runners):
            if r.name == name:
                return i
        return None

    def _shown_idx(self) -> List[int]:
        out = [i for i in (self._index(n) for n in self.shown) if i is not None
               and self.splits.runners[i].selectable]
        me = self._index(self.me)
        return [i for i in out if i != me]

    def placing_track(self) -> Optional[PlacingTrack]:
        if "placing" not in self.vis or self.splits is None or self.hc_sync is None:
            return None
        me = self._index(self.me)
        shown = self._shown_idx()
        if me is None and not shown:
            return None
        if me is not None and not self.splits.runners[me].selectable:
            me = None
        return PlacingTrack(self.splits, shown, me, self.consent, race_start=self.hc_sync,
                            race_end=self.end_time)

    def placing_info(self) -> Optional[Dict[str, Any]]:
        sp = self.splits
        if sp is None:
            return {"id": self.splits_id, "text": self.splits_text, "runners": [], "me": self.me,
                    "shown": [], "consent": self.consent, "summary": None,
                    "saved": splitmod.load_me() is not None, "max": splitmod.MAX_SHOWN}
        names = splitmod.short_names([r.name for r in sp.runners])
        runners = [{"name": r.name, "club": r.club, "place": r.place, "time": r.time,
                    "status": r.status, "selectable": r.selectable, "short": names[i]}
                   for i, r in enumerate(sp.runners)]
        return {"id": self.splits_id, "text": self.splits_text, "runners": runners,
                "me": self.me, "meIndex": self._index(self.me), "shown": self._shown_idx(),
                "consent": self.consent, "summary": splitmod.summary(sp),
                "saved": splitmod.load_me() is not None, "max": splitmod.MAX_SHOWN}

    def official_time(self) -> Optional[float]:
        """Din sluttid från de inklistrade sträcktiderna (om du har valt dig själv)."""
        me = self._index(self.me)
        if me is None:
            return None
        r = self.splits.runners[me]
        # Som placeringslinjen: bara en godkänd löpare (inte mp, dns …) har en officiell tid.
        if not r.selectable or r.status != "ok":
            return None
        t = r.splits[-1] if r.splits and r.splits[-1] is not None else r.time
        return float(t) if t else None

    def clock_track(self) -> Optional[ClockTrack]:
        if "clock" not in self.vis or self.hc_sync is None:
            return None
        return ClockTrack(race_start=self.hc_sync, finish=self.end_time,
                          official=self.official_time())

    # --- YouTube-kapitel (ett per kontroll, issue #55) ---
    def _made_now(self, output: str) -> Dict[str, Any]:
        return {"output": output, "race_start": self.hc_sync, "race_end": self.end_time,
                "video_start": max(0.0, (self.hc_sync or 0.0) - LEAD_IN),
                "video_length": self.video_length(), "parts": bool(self.parts)}

    def chapters_info(self) -> Optional[Dict[str, Any]]:
        """Kapitlen för den senast skapade videon. missing säger vad som saknas:
        "splits" (inga sträcktider), "me" (vem är du?), "few" (för få/korta kapitel)."""
        m = self.made
        if m is None:
            return None
        me = self._index(self.me)
        if m.get("parts"):
            # Tiderna i kapitlen räknas från början av hela loppet; med delar stämmer de inte.
            return {"missing": "parts", "text": "", "count": 0}
        if self.splits is None:
            return {"missing": "splits", "text": "", "count": 0}
        if me is None or not self.splits.runners[me].selectable:
            return {"missing": "me", "text": "", "count": 0}
        ch = chaptermod.make(self.splits.runners[me].splits, m["race_start"], m["race_end"],
                             self.official_time(), m["video_start"], m["video_length"])
        if not ch:
            return {"missing": "few", "text": "", "count": 0}
        return {"missing": None, "text": chaptermod.text(ch, PLACING_CREDIT), "count": len(ch),
                "file": os.path.basename(chapters_path(m["output"]))}

    def save_chapters(self, _body=None) -> Dict[str, Any]:
        """Spara kapitlen som en textfil bredvid videon (görs när videon är klar och när man
        trycker på Kopiera kapitlen)."""
        with self.lock:
            info = self.chapters_info()
            out = self.made["output"] if self.made else None
        if not info or info["missing"] or not out:
            return {}
        try:
            with open(chapters_path(out), "w", encoding="utf-8") as f:
                f.write(info["text"])
        except OSError:
            pass   # texten går ändå att kopiera
        return {}

    def _race_lengths(self) -> Tuple[Optional[float], Optional[float]]:
        """Loppets längd i headcam-filmen och i Livelox-inspelningen, när start och målgång
        är markerade (annars None)."""
        if (self.ll_tl is None or None in (self.hc_sync, self.ll_sync, self.end_time)
                or self.end_time <= self.hc_sync or self.ll_tl.duration <= self.ll_sync):
            return None, None
        return self.end_time - self.hc_sync, self.ll_tl.duration - self.ll_sync

    def ll_speed_guess(self) -> Optional[int]:
        if self.hc_tl is None or self.ll_tl is None:
            return None
        return guess_livelox_speed(self.hc_tl.duration, self.ll_tl.duration, *self._race_lengths())

    def ll_speed_basis(self) -> Optional[Dict[str, Any]]:
        """Vad gissningen bygger på, för förklaringen i steg 1."""
        if self.hc_tl is None or self.ll_tl is None:
            return None
        hc_race, ll_race = self._race_lengths()
        if hc_race:
            return {"race": True, "hc": hc_race, "ll": ll_race}
        return {"race": False, "hc": self.hc_tl.duration, "ll": self.ll_tl.duration}

    def ll_speed(self) -> int:
        """Farten som används: den valda, annars gissningen, annars 1x."""
        if self.ll_speed_chosen is not None:
            return self.ll_speed_chosen
        return self.ll_speed_guess() or 1

    def make_job(self, output: str) -> Job:
        return Job(headcam_files=[c.path for c in self.hc_tl.clips],
                   livelox_file=self.ll_tl.clips[0].path, output_file=output,
                   headcam_sync=self.hc_sync or 0.0, livelox_sync=self.ll_sync or 0.0,
                   livelox_speed=self.ll_speed(), lead_in=LEAD_IN,
                   end_time=None if self.end_time is None else self.video_end(),
                   livelox_width=self.livelox_width,
                   headcam_flip=self.hc_flip, pulse=self.pulse_track(),
                   placing=self.placing_track(), terrain=self.terrain_track(),
                   clock=self.clock_track(), boxes=dict(self.boxes), order=list(self.vis))

    # --- åtgärder från sidan ---
    def check_tools(self) -> None:
        try:
            check_tools()
            self.tools_error = None
        except VideoMakerError as e:
            self.tools_error = str(e)

    def accept_terms(self, body) -> Dict[str, Any]:
        if (body or {}).get("version") != villkor.VERSION:
            return {"error": {"title": "Villkoren har ändrats",
                              "text": "Läs den nya texten och godkänn den igen."}}
        villkor.accept()
        with self.lock:
            self.terms_accepted = True
        return {}

    def decline_terms(self, _body) -> Dict[str, Any]:
        """Avsluta utan att godkänna: inget sparas och programmet stängs."""
        self.quit_requested = True
        return {}

    def pick_headcam(self, _body) -> Dict[str, Any]:
        files = self.dialogs.call(lambda tk: ask_open(
            tk, "Välj headcam-film (flera filer: Shift eller Ctrl)", VIDEO_TYPES, multiple=True))
        if not files:
            return {}
        ordered, mixed = sort_headcam_files(list(files))
        if mixed:
            return {"confirm": {
                "title": "Olika inspelningar?",
                "text": "Filerna verkar komma från olika inspelningar (de sista fyra siffrorna i "
                        "filnamnen skiljer sig). Välj bara filerna från ett lopp.",
                "list": [os.path.basename(f) for f in ordered],
                "question": "Vill du ändå använda alla filerna, i den här ordningen?",
                "yes": "Använd filerna", "action": "load",
                "body": {"which": "headcam", "files": ordered}}}
        self.load({"which": "headcam", "files": ordered})
        return {}

    def pick_livelox(self, _body) -> Dict[str, Any]:
        files = self.dialogs.call(lambda tk: ask_open(tk, "Välj Livelox-inspelning", VIDEO_TYPES))
        if files:
            self.load({"which": "livelox", "files": files[:1]})
        return {}

    def load(self, body) -> Dict[str, Any]:
        which = body["which"]
        paths = [str(p) for p in body["files"]]
        if which not in ("headcam", "livelox") or not paths:
            return {}
        with self.lock:
            self.loading[which] = True
            self.errors[which] = None

        def work():
            infos, tl, error = None, None, None
            try:
                infos = [probe(p) for p in paths]
                tl = Timeline.from_infos(infos)
            except VideoMakerError as e:
                error = str(e)
            except Exception as e:  # oväntat fel
                error = f"Oväntat fel: {e}"
            with self.lock:
                self.loading[which] = False
                self.errors[which] = error
                if error is None:
                    if which == "headcam":
                        self.hc_infos, self.hc_tl = infos, tl
                        self.hc_sync = None
                        self.end_time = None
                        self.clips = None
                        self.parts = None
                        folder = os.path.dirname(tl.clips[0].path)
                        self.output = os.path.join(folder, "OL-video.mp4")
                        self.short_output = None
                    else:
                        self.ll_info, self.ll_tl = infos[0], tl
                        self.ll_sync = None
                        self.ll_speed_chosen = None  # ny inspelning: gissa farten igen
        threading.Thread(target=work, daemon=True).start()
        return {}

    def pick_fit(self, _body) -> Dict[str, Any]:
        files = self.dialogs.call(lambda tk: ask_open(tk, "Välj fil från klockan", FIT_TYPES))
        if files:
            self.load_fit({"file": files[0]})
        return {}

    def load_fit(self, body) -> Dict[str, Any]:
        path = str(body["file"])
        with self.lock:
            self.loading["fit"] = True
            self.errors["fit"] = None

        def work():
            hr, error = None, None
            try:
                hr = load_fit(path)
            except VideoMakerError as e:
                error = str(e)
            except Exception as e:
                error = f"Oväntat fel: {e}"
            with self.lock:
                self.loading["fit"] = False
                self.errors["fit"] = error
                if error is None:
                    self.hr = hr
                    self.hr_id += 1
                    self.fit_start = None
                    # En ny fil från klockan: visa pulsen i videon, eller höjd och fart om
                    # det var valt och filen har dem (eller om filen saknar puls).
                    if not hr.has_pulse and hr.terrain is not None and "pulse" in self.vis:
                        self._set_vis("pulse", False)
                        self._set_vis("terrain", True)
                    elif "pulse" not in self.vis and "terrain" not in self.vis:
                        self._set_vis("pulse" if hr.has_pulse or hr.terrain is None
                                      else "terrain", True)
        threading.Thread(target=work, daemon=True).start()
        return {}

    def remove_fit(self, _body) -> Dict[str, Any]:
        with self.lock:
            self.hr = None
            self.fit_start = None
            self.errors["fit"] = None
        return {}

    def _set_vis(self, what: str, on: bool) -> None:
        if on and what not in self.vis:
            self.vis.append(what)
        elif not on and what in self.vis:
            self.vis.remove(what)

    def placements(self) -> Dict[str, Optional[layers.Box]]:
        return layers.placements(self.vis, self.boxes, self.livelox_width)

    def set_under(self, body) -> Dict[str, Any]:
        """Kryssa i eller ur en sak (on = true/false, #67). Utan on väljs bara den saken
        (som före #67); "none" tar bort allt."""
        body = body or {}
        what = body.get("what")
        on = body.get("on")
        with self.lock:
            if what == "none":
                self.vis = []
            elif what in layers.KINDS:
                if on is None:
                    self.vis = [what]
                else:
                    self._set_vis(what, bool(on))
        return {}

    def set_splits(self, body) -> Dict[str, Any]:
        text = str((body or {}).get("text") or "")
        sp = splitmod.parse(text) if text.strip() else None
        with self.lock:
            self.splits_text = text
            self.splits_id += 1
            if sp is None or not sp.runners:
                self.splits = None
                return {}
            self.splits = sp
            names = {r.name for r in sp.runners}
            if self.me and self.me not in names:
                self.me = None
            if self.me is None:
                saved = splitmod.load_me()
                if saved in names:
                    self.me = saved
            self.shown = [n for n in self.shown if n in names]
            if not self.shown and self.me is not None:
                self._preset("top")
        return {}

    def _preset(self, kind: str) -> None:
        me = self._index(self.me)
        idx = splitmod.preset(self.splits, kind, me)
        self.shown = [self.splits.runners[i].name for i in idx if i != me]

    def set_me(self, body) -> Dict[str, Any]:
        name = (body or {}).get("name")
        with self.lock:
            if self.splits is None:
                return {}
            if name == "":
                self.me = ""
            elif self._index(name) is not None:
                self.me = name
                splitmod.save_me(name)   # bara namnet, på den här datorn
                self.shown = [n for n in self.shown if n != name]
                if len(self.shown) > splitmod.MAX_SHOWN - 1:
                    self.shown = self.shown[:splitmod.MAX_SHOWN - 1]
            else:
                return {}
            if not self.shown:
                self._preset("top")
        return {}

    def forget_me(self, _body) -> Dict[str, Any]:
        splitmod.save_me(None)
        return {}

    def set_shown(self, body) -> Dict[str, Any]:
        with self.lock:
            if self.splits is None:
                return {}
            me = self._index(self.me)
            limit = splitmod.MAX_SHOWN - (1 if me is not None else 0)
            out: List[str] = []
            for i in (body or {}).get("shown") or []:
                i = int(i)
                if 0 <= i < len(self.splits.runners) and i != me \
                        and self.splits.runners[i].selectable:
                    name = self.splits.runners[i].name
                    if name not in out:
                        out.append(name)
            if len(out) > limit:
                return {"error": {"title": f"Högst {splitmod.MAX_SHOWN} löpare",
                                  "text": f"Det får plats högst {splitmod.MAX_SHOWN} löpare på "
                                          "linjen (du räknas med). Ta bort någon först."}}
            self.shown = out
        return {}

    def preset_shown(self, body) -> Dict[str, Any]:
        kind = (body or {}).get("kind")
        with self.lock:
            if self.splits is not None and kind in ("top", "near", "club", "clear"):
                self._preset(kind)
        return {}

    def set_consent(self, body) -> Dict[str, Any]:
        self.consent = bool((body or {}).get("on"))
        return {}

    def placing_svg(self, t: float, lw: int, bw: int = 0) -> Dict[str, Any]:
        """bw: dukens bredd när fältet är flyttat (#29, se layers.Box.src_w), annars 0."""
        with self.lock:
            tr = self.placing_track()
        if tr is None:
            return {"svg": ""}
        lw = max(LW_MIN, min(LW_MAX, lw))
        if bw:
            box_w = max(layers.MIN_SRC_W, min(layers.MAX_SRC_W, bw))
        else:
            box_w = OUT_W - lw
        return {"svg": svg_at(tr, box_w, tr.race_time(t))}

    def mark(self, body) -> Dict[str, Any]:
        what, t = body["what"], body.get("t")
        t = None if t is None else float(t)
        with self.lock:
            if what == "hc":
                self.hc_sync = t
                if t is not None and self.end_time is not None and self.end_time <= t:
                    self.end_time = None
            elif what == "ll":
                self.ll_sync = t
            elif what == "end":
                if t is not None and self.hc_sync is not None and t <= self.hc_sync:
                    return {"error": {"title": "För tidigt",
                                      "text": f"Slutet måste ligga efter starten ({fmt(self.hc_sync)})."
                                              " Dra reglaget längre fram."}}
                self.end_time = t
            elif what == "fit":
                self.fit_start = t
        return {}

    def set_flip(self, body) -> Dict[str, Any]:
        self.hc_flip = bool(body["on"])
        return {}

    def set_ll_speed(self, body) -> Dict[str, Any]:
        speed = int(body["speed"])
        if speed not in LIVELOX_SPEEDS:
            raise ValueError("okänd hastighet")
        with self.lock:
            self.ll_speed_chosen = speed
        return {}

    def set_width(self, body) -> Dict[str, Any]:
        lw = int(round(float(body["width"]) / 20.0) * 20)
        self.livelox_width = max(LW_MIN, min(LW_MAX, lw))
        return {}

    def set_box(self, body) -> Dict[str, Any]:
        """Flytta eller ändra storlek på puls, placering, höjd och fart eller klocka (#29).
        box = null lägger tillbaka fältet under filmen."""
        kind = (body or {}).get("kind")
        if kind not in layers.KINDS:
            raise ValueError("okänd sak")
        raw = body.get("box")
        with self.lock:
            if raw is None:
                # Nertill: saken läggs i fältet under filmen, så den blir först i ordningen.
                # Den som låg där förut flyttas upp i ett hörn (layers.placements).
                self.boxes.pop(kind, None)
                if kind in self.vis:
                    self.vis.remove(kind)
                    self.vis.insert(0, kind)
            else:
                box = layers.Box.from_dict(raw)
                if box is None:
                    raise ValueError("ogiltig ruta")
                self.boxes[kind] = box
        return {}

    def reset_boxes(self, _body) -> Dict[str, Any]:
        """Återställ alla: den första under filmen, resten i hörnen igen."""
        with self.lock:
            self.boxes = {}
        return {}

    def nudge(self, body) -> Dict[str, Any]:
        with self.lock:
            if self.ll_tl is not None and self.ll_sync is not None:
                # dt är verklig tid; i en inspelning i 4x är 1 s verklig tid 0,25 s.
                dt = float(body["dt"]) / self.ll_speed()
                self.ll_sync = max(0.0, min(self.ll_tl.duration, self.ll_sync + dt))
        return {}

    def set_quality(self, body) -> Dict[str, Any]:
        if not self.running:
            q = int(body["q"])
            self.quality = q if q in (1, 2, 3) else 1
        return {}

    def set_fast(self, body) -> Dict[str, Any]:
        if not self.running:
            self.fast4k = bool(body.get("on"))
        return {}

    def set_output(self, body) -> Dict[str, Any]:
        path = str(body["path"])
        if body.get("short"):
            self.short_output = path or None
        else:
            self.output = path
        return {}

    def pick_output(self, body) -> Dict[str, Any]:
        short = bool((body or {}).get("short"))
        cur = self.short_info()["output"] if short else self.output
        f = self.dialogs.call(lambda tk: ask_save(tk, "Spara videon som", [("MP4-video", "*.mp4")],
                                                  cur))
        if f:
            if short:
                self.short_output = ensure_mp4(f)
            else:
                self.output = ensure_mp4(f)
        return {}

    def open_help(self, body) -> Dict[str, Any]:
        page = (body or {}).get("page") or "guide"
        path = _guide_path(page)
        if path:
            _open_file(path)
        else:
            md = HELP_PAGES.get(page, HELP_PAGES["guide"])[1]
            webbrowser.open(GUIDE_URL.replace("GUIDE.md", md))
        return {}

    def open_output(self, body) -> Dict[str, Any]:
        path = self.render.get("path")
        if path:
            (_open_folder if body.get("folder") else _open_file)(path)
        return {}

    # --- provvideo och video ---
    def preview(self, body) -> Dict[str, Any]:
        kind = body.get("kind", "start")
        with self.lock:
            if self.running or not self._ready_for_video():
                return {}
            name = {"start": "starten", "end": "slutet", "here": "vald_bit"}.get(kind, "starten")
            stamp = time.strftime("%H%M%S")
            out = os.path.join(tempfile.gettempdir(), f"{PREVIEW_PREFIX}{name}_{stamp}.mp4")
            job = self.make_job(out)
            if kind == "end":
                job.tail_seconds = PREVIEW_SECONDS
            elif kind == "here":
                t = float(body.get("t", self.hc_sync))
                job.end_time = min(self.video_end(), t + PREVIEW_SECONDS / 2)
                job.tail_seconds = PREVIEW_SECONDS
            else:
                job.end_time = min(job.end_time or self.hc_tl.duration,
                                   self.hc_sync + PREVIEW_SECONDS - LEAD_IN)
        self._start_render("preview", job, "Gör provvideo…", open_when_done=True)
        return {}

    def make(self, body) -> Dict[str, Any]:
        if self.quality == 3:
            return self.make_short(body)
        out = ensure_mp4(str(body.get("path") or self.output))
        if not out:
            return {"error": {"title": "Var ska videon sparas?",
                              "text": "Välj var videon ska sparas."}}
        self.output = out
        if os.path.exists(out) and not body.get("overwrite"):
            return {"confirm": {"title": "Filen finns redan",
                                "text": f"{os.path.basename(out)} finns redan.",
                                "question": "Vill du ersätta den?", "yes": "Ersätt",
                                "action": "make", "body": {"path": out, "overwrite": True}}}
        with self.lock:
            if self.running or not self._ready_for_video():
                return {}
            self.bench_cancel = True
            job = self.make_job(out)
            mode = self._mode()
            job.scale = self.quality
            job.fps = self._mode_fps(mode)
            est = self.estimate(mode)
            speed_key = self._speed_key(mode)
            length = self.video_length()
            made = self._made_now(out)
            parts = list(self.parts) if self.parts else None
        q = "4K" if job.scale == 2 else "Full HD"
        extra = f" Beräknad tid: {fmt_estimate(est)}." if est else ""
        kw = {}
        if parts:
            kw["runner"] = lambda j, **k: parts_video.render_parts(j, parts, **k)
        self._start_render("make", job, f"Skapar videon i {q}…{extra}", open_when_done=False,
                           speed_key=speed_key, length=length, mode=mode, estimate=est,
                           made=made, **kw)
        return {}

    # --- delar av loppet (Full HD och 4K, #83) ---
    def parts_info(self) -> Dict[str, Any]:
        items = self.parts or []
        whole = 0.0
        if self.hc_tl and self.hc_sync is not None:
            whole = max(0.0, self.video_end() - max(0.0, self.hc_sync - LEAD_IN))
        return {"on": bool(items), "items": [{"start": a, "end": b, "length": b - a} for a, b in items],
                "total": parts_video.total(items), "whole": whole, "max": parts_video.MAX_PARTS,
                "min": parts_video.MIN_PART}

    def parts_add(self, body) -> Dict[str, Any]:
        with self.lock:
            if self.running or not self._ready_for_video():
                return {}
            a, b = float(body["start"]), float(body["end"])
            if abs(b - a) < parts_video.MIN_PART:
                return {"error": {"title": "Delen är för kort",
                                  "text": f"En del måste vara minst {int(parts_video.MIN_PART)} sekunder. "
                                          "Flytta till ett annat ställe och försök igen."}}
            items = parts_video.normalize((self.parts or []) + [(a, b)], self.hc_tl.duration)
            if len(items) > parts_video.MAX_PARTS:
                return {"error": {"title": "För många delar",
                                  "text": f"Du kan ha högst {parts_video.MAX_PARTS} delar. Ta bort en först."}}
            self.parts = items
        return {}

    def parts_remove(self, body) -> Dict[str, Any]:
        with self.lock:
            i = int(body["i"])
            if not self.running and self.parts and 0 <= i < len(self.parts):
                del self.parts[i]
                if not self.parts:
                    self.parts = None
        return {}

    def parts_reset(self, _body) -> Dict[str, Any]:
        with self.lock:
            if not self.running:
                self.parts = None
        return {}

    # --- kort video för mobilen (Reels, ett av valen i steg 5) ---
    def _short_end(self) -> float:
        return self.end_time if self.end_time is not None else self.hc_tl.duration

    def short_info(self) -> Dict[str, Any]:
        clips = self.clips or []
        sync = self.hc_sync or 0.0
        finish = self.official_time() if self.splits is not None else None
        est = None
        speed = self.speeds.get("1")
        if speed and clips:
            # Ungefär som Full HD, plus en liten startkostnad per bit.
            est = short_video.total(clips) / max(speed, 1e-3) + 2 * len(clips) + 3
        return {"clips": [{"start": c.start, "length": c.length, "name": c.name,
                           # Lopptiden mitt i biten, som skylten (splits.race_time, #33).
                           "raceMid": splitmod.race_time(c.start + c.length / 2, sync,
                                                         self.end_time, finish),
                           "label": short_video.label(c, sync, i + 1, len(clips),
                                                      self.end_time, finish)}
                          for i, c in enumerate(clips)],
                "total": short_video.total(clips), "max": short_video.MAX_SECONDS,
                "clipSeconds": short_video.CLIP_SECONDS, "maxClips": short_video.MAX_CLIPS,
                "output": self.short_output or (short_video.short_path(self.output)
                                                if self.output else ""),
                "estimate": est, "suggested": self.clips_suggested}

    def short_show(self, _body) -> Dict[str, Any]:
        """Reels väljs i steg 5: gör ett förval om det inte finns något, eller om starten, målgången
        eller sträcktiderna har ändrats sedan förra förvalet (då stämmer bitarna inte längre)."""
        with self.lock:
            if self._ready_for_video() and (self.clips is None or self.clips_key != self._short_key()):
                self._short_suggest()
        return {}

    def _short_key(self) -> tuple:
        return (self.hc_sync, self.end_time, self.splits_id, self.me)

    def _short_suggest(self) -> None:
        self.clips_key = self._short_key()
        me = self._index(self.me)
        if me is not None and not self.splits.runners[me].selectable:
            me = None
        finish = self.official_time() if self.splits is not None else None
        self.clips = short_video.suggest(self.hc_sync, self._short_end(), self.hc_tl.duration,
                                         self.splits, me, race_end=self.end_time, finish=finish)
        self.clips_suggested = True

    def short_reset(self, _body) -> Dict[str, Any]:
        with self.lock:
            if not self.running and self._ready_for_video():
                self._short_suggest()
        return {}

    def short_add(self, body) -> Dict[str, Any]:
        with self.lock:
            if self.running or not self._ready_for_video():
                return {}
            if self.clips is None:
                self.clips = []
            t = float(body["t"])
            # Biten börjar lite före det man pekat på, så att man hinner se vad som händer.
            clip = Clip(t - 3.0, short_video.CLIP_SECONDS, "")
            added = short_video.add_clip(self.clips, clip, 0.0, self.hc_tl.duration)
            if added:
                self.clips_suggested = False
            else:
                left = short_video.MAX_SECONDS - short_video.total(self.clips)
                if left < 2 or len(self.clips) >= short_video.MAX_CLIPS:
                    return {"error": {"title": "Den korta videon är full",
                                      "text": "Den får vara högst 1 minut. Ta bort en bit "
                                              "först, och lägg sedan till den nya."}}
                return {"error": {"title": "Biten finns redan",
                                  "text": "Du har redan en bit här. Välj ett annat ställe."}}
        return {}

    def short_remove(self, body) -> Dict[str, Any]:
        with self.lock:
            i = int(body["i"])
            if not self.running and self.clips and 0 <= i < len(self.clips):
                del self.clips[i]
                self.clips_suggested = False
        return {}

    def make_short(self, body) -> Dict[str, Any]:
        with self.lock:
            if self.running or not self._ready_for_video() or not self.clips:
                return {}
            path = ensure_mp4(str(body.get("path") or ""))
            if path and path != self.short_info()["output"]:
                self.short_output = path
            if not self.output:
                folder = os.path.dirname(self.hc_tl.clips[0].path)
                self.output = os.path.join(folder, "OL-video.mp4")
            out = self.short_info()["output"]
        if os.path.exists(out) and not body.get("overwrite"):
            return {"confirm": {"title": "Filen finns redan",
                                "text": f"{os.path.basename(out)} finns redan.",
                                "question": "Vill du ersätta den?", "yes": "Ersätt",
                                "action": "make_short", "body": {"path": out, "overwrite": True}}}
        with self.lock:
            # Kontrollernas namn kommer från sträcktiderna, då anges även de som källa.
            placing = self.placing_track()
            from_splits = placing is not None or any(c.name.startswith("Kontroll") for c in self.clips)
            credit = PLACING_CREDIT if from_splits else DEFAULT_CREDIT
            job = ShortJob(headcam_files=[c.path for c in self.hc_tl.clips],
                           livelox_file=self.ll_tl.clips[0].path, output_file=out,
                           clips=[Clip(c.start, c.length, c.name) for c in self.clips],
                           headcam_sync=self.hc_sync or 0.0, livelox_sync=self.ll_sync or 0.0,
                           livelox_speed=self.ll_speed(),
                           headcam_flip=self.hc_flip, credit_text=credit,
                           race_end=self.end_time,
                           finish=self.official_time() if self.splits is not None else None,
                           # Det som är valt under videon läggs ovanpå filmen nertill (#57).
                           pulse=self.pulse_track(), placing=placing,
                           terrain=self.terrain_track(), clock=self.clock_track(),
                           order=list(self.vis))
            est = self.short_info()["estimate"]
        self._start_render("short", job, "Skapar den korta videon…", open_when_done=False,
                           estimate=est, runner=render_short)
        return {}

    def _ready_for_video(self) -> bool:
        return bool(self.hc_tl and self.ll_tl and self.hc_sync is not None
                    and self.ll_sync is not None)

    def _start_render(self, kind: str, job: Job, text: str, open_when_done: bool,
                      speed_key: Optional[str] = None, length: float = 0.0,
                      mode: Optional[str] = None, estimate: Optional[float] = None,
                      runner: Callable[..., str] = render,
                      made: Optional[Dict[str, Any]] = None) -> None:
        with self.lock:
            if self.running:
                return
            self.running = True
            self.cancel = False
            self.current_output = job.output_file
            self.render = {"kind": kind, "text": text, "progress": 0.0, "ok": None, "path": None,
                           "error": None, "slept": 0, "awake": False, "seq": self.render["seq"] + 1,
                           "left": estimate,
                           # Vilken sorts video (#31): bockar och "Titta på videon" i steg 5
                           # gäller bara när samma sort är vald.
                           "quality": None if kind == "preview" else self.quality}

        meter = vila.SleepMeter()
        eta = RemainingTime(estimate)

        def progress(p: float) -> None:
            self.render["progress"] = p
            self.render["slept"] = round(meter.slept())
            self.render["left"] = eta.update(meter.awake(), p)

        def work():
            path, error = None, None
            try:
                # Datorn får inte somna medan videon skapas (skärmen får släckas). Måste
                # börja och sluta i samma tråd som gör jobbet.
                with vila.keep_awake() as awake:
                    self.render["awake"] = awake  # visas som en rad i steg 5
                    path = runner(job, progress=progress, cancel_flag=lambda: self.cancel,
                                  on_process=lambda p: setattr(self, "proc", p))
            except VideoMakerError as e:
                error = str(e)
            except Exception as e:
                error = f"Oväntat fel: {e}"
            with self.lock:
                self.running = False
                self.proc = None
                r = dict(self.render)
                r["slept"] = round(meter.slept())
                if error:
                    r.update(ok=False, error=None if error == "Avbrutet." else error,
                             text="Avbrutet." if error == "Avbrutet."
                             else "Det gick inte att skapa videon.")
                else:
                    r.update(ok=True, path=path, progress=1.0,
                             text=f"✓ Klart! Sparad som {os.path.basename(path)}")
                    if made is not None:
                        self.made = dict(made, output=path)
                self.render = r
            if path and made is not None:
                self.save_chapters()
            elapsed = meter.awake()  # tid i viloläge ska inte göra datorn "långsammare"
            if path and speed_key and length >= MIN_LEARN_SECONDS and elapsed > 1:
                # En riktig video är den bästa mätningen: spara den till nästa gång.
                speedcache.put(speed_key, length / elapsed, source="video")
                with self.lock:
                    if mode and self._speed_key(mode) == speed_key:
                        self.speeds[mode] = speedcache.get(speed_key)
            if path and open_when_done:
                _open_file(path)
        threading.Thread(target=work, daemon=True).start()

    def cancel_render(self, _body) -> Dict[str, Any]:
        self.cancel = True
        self.render["text"] = "Avbryter…"
        return {}

    def shutdown(self) -> None:
        """Fönstret är stängt: avbryt en pågående video och ta bort den halvfärdiga filen."""
        self.bench_cancel = True
        if not self.running:
            return
        self.cancel = True
        proc = self.proc
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
        if self.current_output:
            try:
                os.remove(self.current_output)
            except OSError:
                pass

    # --- tidsuppskattning i steg 5 ---
    def _mode(self) -> str:
        return "1" if self.quality in (1, 3) else ("2f" if self.fast4k and self._can_fast() else "2")

    def _mode_fps(self, mode: str) -> Optional[str]:
        """Bildfrekvensen för ett läge (None = kamerans)."""
        if mode != "2f" or not self.hc_infos:
            return None
        return half_fps(self.hc_infos[0].fps)

    def _can_fast(self) -> bool:
        return self._mode_fps("2f") is not None

    @staticmethod
    def _fps_label(fps: Optional[str]) -> Optional[int]:
        if not fps:
            return None
        num, _, den = str(fps).partition("/")
        try:
            return round(int(num) / int(den or 1))
        except (ValueError, ZeroDivisionError):
            return None

    def _speed_key(self, mode: str) -> Optional[str]:
        """Vilken sorts film det är, för minnet av datorns hastighet. Start, målgång,
        vändning och kartans bredd påverkar knappt hastigheten och ingår inte. Bandet under
        videon (puls, höjd och fart eller placeringslinje) och bildfrekvensen ingår, men inga
        namn eller sträcktider."""
        if not self.hc_infos or self.ll_info is None:
            return None
        if mode == "2f" and not self._can_fast():
            mode = "2"
        band = ("placering" if self.placing_track() is not None
                else "hojd" if self.terrain_track() is not None
                else "klocka" if self.clock_track() is not None else "")
        fps = self._mode_fps(mode)
        # Flyttat fält (#29) och flera saker samtidigt (#67) tar längre tid.
        n = len(self.vis)
        moved = "lager" if any(self.placements().values()) else ""
        many = f"{n} saker" if n > 1 else ""
        extra = "|".join(x for x in (band, moved, many, f"bps {fps}" if fps else "") if x)
        return speedcache.profile(self.hc_infos[0], self.ll_info,
                                  self.pulse_track() is not None, 1 if mode == "1" else 2,
                                  extra=extra)

    def estimate(self, mode: str) -> Optional[float]:
        speed = self.speeds.get(mode)
        if not speed and mode == "2f":
            if not self._can_fast():
                speed = self.speeds.get("2")
            elif self.speeds.get("2"):
                # Inte uppmätt än: halva bildfrekvensen gick 45-73 % fortare på en riktig dator (#64).
                speed = self.speeds["2"] * FAST_FACTOR
        if not speed:
            return None
        return self.video_length() / max(speed, 1e-3) + 5

    def bench(self, _body) -> Dict[str, Any]:
        """Ta fram datorns hastighet för de valda filmerna. Finns den sparad sedan tidigare
        (samma sorts filmer) används den direkt. Annars görs en kort provbit, bara för den
        upplösning som saknas, och resultatet sparas till nästa gång. Den snabbare 4K-varianten
        (halva bildfrekvensen) mäts inte, den uppskattas från vanlig 4K tills en riktig video
        har gjorts."""
        with self.lock:
            if not self._ready_for_video() or self.running:
                return {}
            keys = {m: self._speed_key(m) for m in MODES}
            if self.bench_key == keys and (self.bench_running or
                                           None not in (self.speeds["1"], self.speeds["2"])):
                return {}
            self.bench_key = keys
            self.speeds = {m: speedcache.get(k) if k else None for m, k in keys.items()}
            missing = [m for m in ("1", "2") if self.speeds[m] is None]
            if not missing:
                return {}
            self.bench_running = True
            self.bench_cancel = False

        def measure(mode):
            scale = 1 if mode == "1" else 2
            out = os.path.join(tempfile.gettempdir(),
                               f"{PREVIEW_PREFIX}tidtest_{scale}_{time.strftime('%H%M%S')}.mp4")
            with self.lock:
                job = self.make_job(out)
                start = self.hc_sync or 0.0
                job.end_time = min(self.hc_tl.duration, start + BENCH_SECONDS)
            job.scale = scale
            job.fps = self._mode_fps(mode)
            job.lead_in = 0.0
            marks = []
            try:
                render(job, progress=lambda p: marks.append((time.monotonic(), p)),
                       cancel_flag=lambda: self.bench_cancel or self.running)
            finally:
                try:
                    os.remove(out)
                except OSError:
                    pass
            moving = [m for m in marks if 0 < m[1] < 1]
            seg = job.end_time - start
            if len(moving) >= 2 and moving[-1][1] > moving[0][1]:
                return (moving[-1][1] - moving[0][1]) * seg / (moving[-1][0] - moving[0][0])
            return seg / max(0.5, marks[-1][0] - marks[0][0]) if len(marks) >= 2 else 1.0

        def work():
            try:
                for mode in missing:
                    with self.lock:
                        if self.bench_key != keys:
                            return  # filmerna har bytts, en ny mätning har tagit över
                    try:
                        speed = measure(mode)
                    except Exception:
                        with self.lock:
                            if self.bench_key == keys:
                                self.bench_key = None  # mät igen nästa gång steget visas
                        return
                    speedcache.put(keys[mode], speed, source="prov")
                    with self.lock:
                        if self.bench_key == keys:
                            self.speeds[mode] = speed
            finally:
                with self.lock:
                    if self.bench_key == keys or self.bench_key is None:
                        self.bench_running = False
        threading.Thread(target=work, daemon=True).start()
        return {}

    # --- pulskurvan ---
    def pulse_series(self) -> Dict[str, Any]:
        with self.lock:
            hr = self.hr
            if hr is None:
                return {}
            step = max(1.0, hr.duration / 1500)
            vals = hr.resample(hr.start, hr.end, step)
            return {"id": self.hr_id, "start": hr.start, "step": step,
                    "values": [None if v is None else round(v, 1) for v in vals],
                    "suggestion": hr.suggest_start()}

    def sync_series(self) -> Dict[str, Any]:
        """Kurvan som klockan synkas mot: farten när höjd och fart är valt, annars pulsen."""
        with self.lock:
            hr = self.hr
            if hr is None:
                return {}
            ter = hr.terrain
            if "terrain" in self.vis and "pulse" not in self.vis and ter is not None:
                kind = "speed"
            elif ("pulse" in self.vis or "terrain" in self.vis) and hr.has_pulse:
                kind = "pulse"
            else:
                return {}
        if kind == "pulse":
            return dict(self.pulse_series(), kind="pulse")
        step = max(1.0, hr.duration / 1500)
        n = int(hr.duration / step) + 1
        vals = [ter.speed_at(hr.start + i * step) for i in range(n)]
        window = ter.window(hr.start, hr.end)
        return {"id": self.hr_id, "kind": "speed", "start": hr.start, "step": step,
                "values": [None if v is None else round(v, 3) for v in vals],
                "slow": window[2] if window else 0.0, "fast": window[3] if window else 1.0,
                "suggestion": ter.suggest_start()}

    def terrain_series(self) -> Dict[str, Any]:
        """Höjd och fart för förhandsbilden i steg 4 (högst ca 1500 punkter)."""
        with self.lock:
            hr = self.hr
            if hr is None or hr.terrain is None:
                return {}
            ter = hr.terrain
            step = max(1.0, (ter.times[-1] - ter.times[0]) / 1500)
            n = int((ter.times[-1] - ter.times[0]) / step) + 1
            vals = [ter.at(ter.times[0] + i * step) for i in range(n)]
            return {"id": self.hr_id, "start": ter.times[0], "step": step,
                    "alt": [None if v is None else round(v[0], 1) for v in vals],
                    "speed": [None if v is None else round(v[1], 3) for v in vals]}


def _terrain_info(ter: Optional[Terrain]) -> Optional[Dict[str, Any]]:
    """Fakta om höjd och fart till steg 1, med en liten profil (färg efter fart)."""
    if ter is None:
        return None
    from .terrain_video import speed_color
    win = ter.window(ter.times[0], ter.times[-1])
    if win is None:
        return None
    a_lo, a_hi, s_lo, s_hi = win
    n = 120
    prof = []
    for i in range(n):
        v = ter.at(ter.times[0] + (ter.times[-1] - ter.times[0]) * i / (n - 1))
        prof.append(None if v is None else
                    [round(v[0], 1), "#%02x%02x%02x" % speed_color(v[1], s_lo, s_hi)])
    return {"altMin": round(a_lo), "altMax": round(a_hi), "slow": pace_text(s_lo),
            "fast": pace_text(s_hi), "profile": prof}


class RemainingTime:
    """Tid kvar medan videon skapas, räknad på hur fort det faktiskt går just nu.

    Uppskattningen från steg 5 gäller tills det har gått en stund. Sedan räknas tiden kvar
    fram ur farten de senaste minuterna (inte hela körningen), så att den följer med om datorn
    blir långsammare eller snabbare, till exempel om ett annat program använder grafikkortet.
    Tiden mäts bara medan datorn är vaken (se vila.SleepMeter).
    """
    WINDOW = 180.0     # sekunder bakåt som farten räknas på
    WARMUP = 20.0      # så länge används uppskattningen från steg 5 (starten är ojämn)

    def __init__(self, estimate: Optional[float]) -> None:
        self.estimate = estimate
        self.marks: List[Tuple[float, float]] = []

    def update(self, awake: float, p: float) -> Optional[float]:
        if self.marks and p < self.marks[-1][1]:
            self.marks = []   # börjar om (t.ex. en ny körning med bara processorn)
        self.marks.append((awake, p))
        while len(self.marks) > 2 and awake - self.marks[1][0] > self.WINDOW:
            self.marks.pop(0)
        t0, p0 = self.marks[0]
        if awake < self.WARMUP or p - p0 <= 0.002 or awake - t0 < 5:
            if self.estimate is None:
                return None
            return max(0.0, self.estimate - awake)
        rate = (p - p0) / (awake - t0)
        return max(0.0, (1.0 - p) / rate)


def fmt_estimate(seconds: Optional[float]) -> str:
    if seconds is None:
        return "beräknar tid…"
    if seconds < 60:
        return "under 1 minut"
    m = int(round(seconds / 60))
    if m < 60:
        return f"ca {m} min"
    return f"ca {m // 60} tim {m % 60} min"


# ---------------------------------------------------------------------------
# Webbservern
# ---------------------------------------------------------------------------


ACTIONS = ("pick_headcam", "pick_livelox", "load", "pick_fit", "load_fit", "remove_fit", "mark",
           "set_flip", "set_ll_speed", "set_width", "set_box", "reset_boxes", "nudge", "set_quality", "set_fast", "set_output", "pick_output",
           "open_help", "open_output", "preview", "make", "cancel_render", "bench",
           "accept_terms", "decline_terms", "set_under", "set_splits", "set_me", "forget_me",
           "set_shown", "preset_shown", "set_consent", "short_show", "short_reset", "short_add",
           "short_remove", "make_short", "save_chapters", "parts_add", "parts_remove", "parts_reset")
# Det enda som går att göra innan villkoren är godkända (Avsluta sköts av /api/bye).
BEFORE_TERMS = ("accept_terms", "decline_terms", "open_help")


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, state: State) -> None:
        super().__init__(("127.0.0.1", 0), Handler)
        self.state = state
        self.token = secrets.token_urlsafe(24)
        self.last_contact = 0.0
        self.closed = False  # sidan har sagt att fönstret stängs
        self.play_lock = threading.Lock()
        self.players: Dict[str, subprocess.Popen] = {}

    def stop_players(self) -> None:
        """Stoppa uppspelningar som fortfarande går (programmet avslutas)."""
        with self.play_lock:
            procs = list(self.players.values())
            self.players.clear()
        for p in procs:
            if p.poll() is None:
                p.kill()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server_address[1]}/?k={self.token}"


class Handler(BaseHTTPRequestHandler):
    server: Server
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # inga loggar i (det osynliga) konsolfönstret
        pass

    # --- skydd: bara sidan som programmet själv öppnat får prata med servern ---
    def _host_ok(self) -> bool:
        return self.headers.get("Host", "") == f"127.0.0.1:{self.server.server_address[1]}"

    def _token_ok(self, query: Dict[str, List[str]]) -> bool:
        tok = self.headers.get("X-OLVM-Token") or (query.get("k") or [""])[0]
        return secrets.compare_digest(tok, self.server.token)

    def _send(self, code: int, body: bytes, ctype: str, extra: Optional[Dict[str, str]] = None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj: Any, code: int = 200) -> None:
        self._send(code, json.dumps(obj).encode("utf-8"), "application/json; charset=utf-8")

    def do_GET(self) -> None:
        if not self._host_ok():
            return self._send(403, b"", "text/plain")
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if u.path == "/":
            if not self._token_ok(q):
                return self._send(403, "Öppna programmet med OL Video Maker.exe".encode("utf-8"),
                                  "text/plain; charset=utf-8")
            return self._static("index.html")
        if u.path.startswith("/static/"):
            return self._static(u.path[len("/static/"):])
        if not self._token_ok(q):
            return self._send(403, b"", "text/plain")
        self.server.last_contact = vila.awake_time()
        if u.path == "/api/state":
            self.server.closed = False  # sidan lever (t.ex. laddades om)
            return self._json(self.server.state.snapshot())
        if u.path == "/api/pulse":
            return self._json(self.server.state.pulse_series())
        if u.path == "/api/sync":
            return self._json(self.server.state.sync_series())
        if u.path == "/api/terrain":
            return self._json(self.server.state.terrain_series())
        if u.path == "/api/placing_svg":
            try:
                t = float(q.get("t", ["0"])[0])
                lw = int(float(q.get("lw", [str(DEFAULT_LIVELOX_WIDTH)])[0]))
                bw = int(float(q.get("bw", ["0"])[0]))
            except ValueError:
                return self._send(400, b"", "text/plain")
            return self._json(self.server.state.placing_svg(t, lw, bw))
        if u.path == "/frame":
            return self._frame(q)
        if u.path == "/play":
            return self._play(q)
        if u.path == "/audio":
            return self._audio(q)
        return self._send(404, b"", "text/plain")

    def do_POST(self) -> None:
        if not self._host_ok():
            return self._send(403, b"", "text/plain")
        u = urlparse(self.path)
        if not self._token_ok(parse_qs(u.query)) or not u.path.startswith("/api/"):
            return self._send(403, b"", "text/plain")
        self.server.last_contact = vila.awake_time()
        name = u.path[len("/api/"):]
        if name == "bye":
            self.server.closed = True
            return self._send(204, b"", "text/plain")
        if name not in ACTIONS:
            return self._send(404, b"", "text/plain")
        if not self.server.state.terms_accepted and name not in BEFORE_TERMS:
            return self._json({"error": {"title": "Godkänn villkoren först",
                                         "text": "Läs villkoren och godkänn dem för att "
                                                 "använda programmet."},
                               "state": self.server.state.snapshot()}, 403)
        length = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(length) or b"{}") if length else {}
            result = getattr(self.server.state, name)(body) or {}
        except VideoMakerError as e:
            result = {"error": {"title": "Något gick fel", "text": str(e)}}
        except Exception as e:
            result = {"error": {"title": "Något gick fel", "text": f"Oväntat fel: {e}"}}
        result["state"] = self.server.state.snapshot()
        self._json(result)

    def _static(self, rel: str) -> None:
        path = os.path.normpath(os.path.join(WEB_DIR, rel))
        if not path.startswith(WEB_DIR + os.sep) or not os.path.isfile(path):
            return self._send(404, b"", "text/plain")
        ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype.endswith("javascript"):
            ctype += "; charset=utf-8"
        with open(path, "rb") as f:
            self._send(200, f.read(), ctype)

    def _source(self, q):
        st = self.server.state
        src = (q.get("src") or ["hc"])[0]
        tl = st.hc_tl if src == "hc" else st.ll_tl
        if tl is None:
            return None
        try:
            t = float((q.get("t") or ["0"])[0])
            w = int(float((q.get("w") or ["640"])[0]))
            h = int(float((q.get("h") or ["360"])[0]))
        except ValueError:
            return None
        if t != t:  # NaN
            return None
        w = max(32, min(MAX_FRAME[0], w))
        h = max(18, min(MAX_FRAME[1], h))
        clip, off = tl.locate(t)
        return src, clip, off, w, h, src == "hc" and st.hc_flip

    @staticmethod
    def _seconds(q, clip, off) -> float:
        """Hur många sekunder av filmen som ska spelas: högst till slutet av filen."""
        try:
            seconds = float((q.get("s") or ["3"])[0])
        except ValueError:
            seconds = 3.0
        if seconds != seconds:
            seconds = 3.0
        seconds = min(PLAY_MAX_SECONDS, max(0.1, seconds))
        return min(seconds, max(0.1, clip.duration - off))

    def _frame(self, q) -> None:
        s = self._source(q)
        if s is None:
            return self._send(404, b"", "text/plain")
        src, clip, off, w, h, flip = s
        try:
            data = grab_frame(clip.path, off, w, h, flip=flip, jpeg=True)
        except VideoMakerError as e:
            return self._send(500, str(e).encode("utf-8"), "text/plain; charset=utf-8")
        if not data:
            return self._send(404, b"", "text/plain")
        self._send(200, data, "image/jpeg")

    def _play(self, q) -> None:
        """Spela upp en bit som MJPEG-ström (visas direkt i en <img>), i vald fart."""
        s = self._source(q)
        if s is None:
            return self._send(404, b"", "text/plain")
        src, clip, off, w, h, flip = s
        try:
            rate = clamp_rate(float((q.get("r") or ["1"])[0]))
        except ValueError:
            rate = 1.0
        cmd = mjpeg_command(clip.path, off, self._seconds(q, clip, off), 15, w, h, flip=flip, rate=rate)
        self._stream(src, cmd, "multipart/x-mixed-replace;boundary=ffmpeg")

    def _audio(self, q) -> None:
        """Ljudet från headcam-filmen (WAV) för samma bit som /play."""
        s = self._source(q)
        if s is None or s[0] != "hc":
            return self._send(404, b"", "text/plain")
        _src, clip, off = s[:3]
        self._stream("hc-ljud", wav_command(clip.path, off, self._seconds(q, clip, off)), "audio/wav")

    def _stream(self, key: str, cmd: List[str], ctype: str) -> None:
        """Skicka det ffmpeg skriver till sidan. En ny ström av samma sort stoppar den gamla."""
        kw = {"creationflags": CREATE_NO_WINDOW} if os.name == "nt" else {}
        try:
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                    stdin=subprocess.DEVNULL, **kw)
        except OSError:
            return self._send(500, b"", "text/plain")
        with self.server.play_lock:
            old = self.server.players.get(key)
            self.server.players[key] = proc
        if old is not None and old.poll() is None:
            old.kill()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        try:
            while True:
                chunk = proc.stdout.read1(65536)  # type: ignore[union-attr]
                if not chunk:
                    break
                self.wfile.write(chunk)
                self.wfile.flush()
        except OSError:
            pass  # sidan slutade lyssna
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.wait()


# ---------------------------------------------------------------------------
# Appfönstret
# ---------------------------------------------------------------------------


def find_browser() -> Optional[str]:
    """Microsoft Edge (finns i Windows 10/11), annars Chrome eller Chromium."""
    if os.name == "nt":
        roots = [os.environ.get(v) for v in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]
        rels = [os.path.join("Microsoft", "Edge", "Application", "msedge.exe"),
                os.path.join("Google", "Chrome", "Application", "chrome.exe")]
        for rel in rels:
            for root in roots:
                if root and os.path.isfile(os.path.join(root, rel)):
                    return os.path.join(root, rel)
        return None
    for name in ("microsoft-edge", "google-chrome", "chromium", "chromium-browser"):
        p = shutil.which(name)
        if p:
            return p
    return None


def _profile_dir() -> str:
    base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), ".cache")
    return os.path.join(base, "OL Video Maker", "fonster")


# Fönstrets storlek vid start (i Windows "skalade" punkter, samma mått som --window-size).
WIN_W, WIN_H = 1280, 860        # om skärmens storlek inte går att läsa
WIN_MAX_W, WIN_MAX_H = 1360, 1040
WIN_MIN_W, WIN_MIN_H = 1150, 720  # mindre skärm än så: starta maximerat


def work_area() -> Optional[Tuple[int, int, int, int]]:
    """Skärmytan utan aktivitetsfältet (vänster, överst, bredd, höjd) i skalade punkter.

    Bara Windows; annars None. Processen är DPI-medveten (_dpi_aware), så Windows svarar
    i riktiga pixlar och vi delar med skalningen (125 % = 1,25)."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes
        rect = wintypes.RECT()
        if not ctypes.windll.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(rect), 0):  # type: ignore[attr-defined]
            return None
        try:
            dpi = int(ctypes.windll.user32.GetDpiForSystem())  # type: ignore[attr-defined]
        except Exception:
            # Äldre Windows 10 utan GetDpiForSystem. HDC är en pekare: ange typerna så att
            # den inte kortas till 32 bitar i 64-bitars Python.
            user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32  # type: ignore[attr-defined]
            user32.GetDC.restype = ctypes.c_void_p
            user32.GetDC.argtypes = [ctypes.c_void_p]
            gdi32.GetDeviceCaps.argtypes = [ctypes.c_void_p, ctypes.c_int]
            user32.ReleaseDC.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
            hdc = user32.GetDC(None)
            dpi = int(gdi32.GetDeviceCaps(hdc, 88)) if hdc else 96  # LOGPIXELSX
            if hdc:
                user32.ReleaseDC(None, hdc)
        scale = (dpi or 96) / 96.0
        return (int(rect.left / scale), int(rect.top / scale),
                int((rect.right - rect.left) / scale), int((rect.bottom - rect.top) / scale))
    except Exception:
        return None


def window_args(area: Optional[Tuple[int, int, int, int]]) -> List[str]:
    """Storlek och plats för appfönstret så att det får plats på skärmen (#74).

    Fönstret blir så högt som skärmen tillåter (stegen behöver höjden), högst
    WIN_MAX_W × WIN_MAX_H, och hamnar mitt på skärmen. På en liten skärm (t.ex. bärbar
    dator med 150 % skalning) startar fönstret maximerat."""
    if not area:
        return [f"--window-size={WIN_W},{WIN_H}"]
    left, top, aw, ah = area
    w, h = min(WIN_MAX_W, aw), min(WIN_MAX_H, ah)
    args = [f"--window-size={w},{h}",
            f"--window-position={left + (aw - w) // 2},{top + (ah - h) // 2}"]
    if aw < WIN_MIN_W or ah < WIN_MIN_H:
        args.append("--start-maximized")
    return args


def open_window(url: str) -> Optional[subprocess.Popen]:
    """Öppna sidan i ett eget appfönster (utan adressfält och flikar)."""
    browser = find_browser()
    if browser:
        args = [browser, f"--app={url}", f"--user-data-dir={_profile_dir()}",
                "--no-first-run", "--no-default-browser-check", "--disable-sync",
                "--disable-extensions", "--disable-features=Translate,msEdgeSidebarV2",
                *window_args(work_area()), "--lang=sv",
                # Fortsätt visa förloppet även när fönstret är minimerat eller dolt.
                "--disable-background-timer-throttling", "--disable-renderer-backgrounding",
                "--disable-backgrounding-occluded-windows"]
        try:
            return subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL)
        except OSError:
            pass
    webbrowser.open(url)
    return None


def main() -> None:
    if os.name == "nt":
        _dpi_aware()  # skarpa filväljare
    _remove_old_previews()
    dialogs = Dialogs()
    state = State(dialogs)
    state.check_tools()
    server = Server(state)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    if os.environ.get("OLVM_NO_WINDOW"):  # för test: skriv adressen och vänta
        print(server.url, flush=True)
        proc = None
    else:
        proc = open_window(server.url)
    # Klockan står still medan datorn sover, så en lång vila räknas inte som att fönstret
    # har varit tyst (då avbröts videon förut när datorn vaknade).
    started = vila.awake_time()
    try:
        while True:
            dialogs.run_pending(0.3)
            now = vila.awake_time()
            alive = proc is not None and proc.poll() is None
            if state.quit_requested:
                time.sleep(0.5)  # låt sidan få svaret och försöka stänga fönstret själv
                break  # "Avsluta" i villkoren
            if server.closed and not alive and now - server.last_contact > 2.0:
                break  # fönstret stängdes (en pågående video avbryts i shutdown)
            if server.last_contact:
                limit = HEARTBEAT_TIMEOUT_RUNNING if state.running else HEARTBEAT_TIMEOUT
                if not alive and now - server.last_contact > limit:
                    break  # fönstret är stängt
            elif not alive and now - started > FIRST_CONTACT_TIMEOUT:
                break  # sidan öppnades aldrig
    finally:
        state.shutdown()
        dialogs.close()
        server.shutdown()
        server.stop_players()
        if state.quit_requested and proc is not None and proc.poll() is None:
            proc.terminate()  # fönstret gick inte att stänga från sidan


def selftest() -> str:
    """Kontroll av det paketerade programmet (används i bygget): filväljare, ffmpeg, sidan."""
    import zlib
    lines = []
    if os.name == "nt":
        # Windows-paketet har inget Tcl/Tk: filrutor och felrutan använder Windows egna.
        import ctypes
        ctypes.windll.user32.MessageBoxW  # type: ignore[attr-defined]  # finns funktionen?
        from .filedialogs import check
        lines.append(check())
    else:
        import tkinter as tk
        root = tk.Tk()
        root.withdraw()
        lines.append(f"Tk {root.tk.call('info', 'patchlevel')}")
        root.destroy()
    zlib.decompress(zlib.compress(b"olvm"))  # behövs för zip-filer från Garmin
    lines.append("zlib fungerar")
    for name in ("index.html", "app.css", "app.js"):
        if not os.path.isfile(os.path.join(WEB_DIR, name)):
            raise VideoMakerError(f"Sidan saknas: {name}")
    lines.append(f"Sidan: {WEB_DIR}")
    lines.append(f"Webbläsare: {find_browser()}")
    for tool in ("ffmpeg", "ffprobe"):
        lines.append(f"{tool}: {find_tool(tool)}")
    check_tools()
    lines.append("ffmpeg och ffprobe startar")
    lines.append(_pulse_selftest())
    lines.append(_terrain_selftest())
    lines.append(_placing_selftest())
    lines.append(f"Guide: {_guide_path()}")
    return "\n".join(lines)


def _pulse_selftest() -> str:
    """Gör en kort video med pulsband med den medföljande ffmpeg (sendcmd, drawtext m.m.)."""
    folder = tempfile.mkdtemp(prefix="olvm_selftest_")
    try:
        ffmpeg = find_tool("ffmpeg")
        clips = []
        for name, color in (("hc.mp4", "red"), ("ll.mp4", "blue")):
            path = os.path.join(folder, name)
            subprocess.run([ffmpeg, "-v", "error", "-y", "-f", "lavfi", "-i",
                            f"color=c={color}:s=640x360:d=3", "-pix_fmt", "yuv420p", path],
                           check=True, capture_output=True,
                           creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0)
            clips.append(path)
        # JPEG-bilder till fönstret
        if not grab_frame(clips[0], 1.0, 320, 180, jpeg=True):
            raise VideoMakerError("Kunde inte hämta en bild ur filmen")
        t0 = 1795888000.0
        hr = HeartRate([t0 + s for s in range(10)], [90, 120, 150, 160, 165, 170, 168, 166, 160, 150])
        out = os.path.join(folder, "puls.mp4")
        render(Job([clips[0]], clips[1], out, lead_in=0, pulse=PulseTrack(hr, offset=t0)))
        return f"Pulsvideo: {os.path.getsize(out)} byte"
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def _terrain_selftest() -> str:
    """Gör en kort video med höjd och fart (löparens bildsekvens, färgskalan, sendcmd)."""
    folder = tempfile.mkdtemp(prefix="olvm_selftest_")
    try:
        ffmpeg = find_tool("ffmpeg")
        clips = []
        for name, color in (("hc.mp4", "red"), ("ll.mp4", "blue")):
            path = os.path.join(folder, name)
            subprocess.run([ffmpeg, "-v", "error", "-y", "-f", "lavfi", "-i",
                            f"color=c={color}:s=640x360:d=3", "-pix_fmt", "yuv420p", path],
                           check=True, capture_output=True,
                           creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0)
            clips.append(path)
        t0 = 1795888000.0
        times = [t0 + s for s in range(20)]
        ter = Terrain(times, [30 + 2 * s for s in range(20)], [2.0 + 0.15 * s for s in range(20)])
        hr = HeartRate(times, [150] * 20, "test.fit", ter)
        out = os.path.join(folder, "hojd.mp4")
        render(Job([clips[0]], clips[1], out, lead_in=0, terrain=TerrainTrack(hr, offset=t0)))
        return f"Höjd- och fartvideo: {os.path.getsize(out)} byte"
    finally:
        shutil.rmtree(folder, ignore_errors=True)


# Påhittade löpare och tider för självtestet.
SELFTEST_SPLITS = (
    "Pl\tName\tTime\tTime behind\t1\t\t2\t\n"
    "\tClub\t\t\t300 m\t\t200 m\t\t100 m\t\n"
    "1\tAnna Exempel\t0:06\t\t0:02\t(1)\t0:02\t(2)\t0:02\t(1)\n"
    "\tTestklubben\t\t\t0:02\t(1)\t0:04\t(1)\t0:06\t(1)\n"
    "2\tBo Prov\t0:08\t+0:02\t0:03\t(2)\t0:01\t(1)\t0:04\t(2)\n"
    "\tTestklubben\t\t\t0:03\t(2)\t0:04\t(1)\t0:08\t(2)\n")


def _placing_selftest() -> str:
    """Gör en kort video med placeringslinjen (ass-filtret, figurerna och sendcmd)."""
    folder = tempfile.mkdtemp(prefix="olvm_selftest_")
    try:
        ffmpeg = find_tool("ffmpeg")
        clips = []
        for name, color in (("hc.mp4", "red"), ("ll.mp4", "blue")):
            path = os.path.join(folder, name)
            subprocess.run([ffmpeg, "-v", "error", "-y", "-f", "lavfi", "-i",
                            f"color=c={color}:s=640x360:d=3", "-pix_fmt", "yuv420p", path],
                           check=True, capture_output=True,
                           creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0)
            clips.append(path)
        sp = splitmod.parse(SELFTEST_SPLITS)
        track = PlacingTrack(sp, [1], 0, True, race_start=0.0)
        out = os.path.join(folder, "placering.mp4")
        render(Job([clips[0]], clips[1], out, lead_in=0, placing=track))
        # Klockan (drawtext med uppräknande tid och stoppurets bild) i en egen kort video.
        out2 = os.path.join(folder, "klocka.mp4")
        clock = ClockTrack(race_start=0.5, finish=2.5, official=6.0)
        render(Job([clips[0]], clips[1], out2, lead_in=0, clock=clock))
        return (f"Placeringsvideo: {os.path.getsize(out)} byte, "
                f"klockvideo: {os.path.getsize(out2)} byte")
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def _error_log_path() -> str:
    if is_packaged():
        return os.path.join(tempfile.gettempdir(), "ol_video_maker_fel.txt")
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "fel.txt")


def show_startup_error(exc: BaseException) -> None:
    """Visa fel vid start. Utan konsolfönster syns annars ingenting alls."""
    import traceback
    details = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    log_path = _error_log_path()
    try:
        with open(log_path, "w", encoding="utf-8") as f:
            f.write(details)
    except OSError:
        log_path = ""
    msg = "OL Video Maker kunde inte starta.\n\n" + str(exc)
    if log_path:
        msg += f"\n\nDetaljer finns i filen:\n{log_path}"
    try:
        if os.name == "nt":
            import ctypes
            MB_ICONERROR, MB_SETFOREGROUND = 0x10, 0x10000
            ctypes.windll.user32.MessageBoxW(  # type: ignore[attr-defined]
                None, msg, "OL Video Maker", MB_ICONERROR | MB_SETFOREGROUND)
        else:
            import tkinter as tk
            from tkinter import messagebox
            root = tk.Tk()
            root.withdraw()
            messagebox.showerror("OL Video Maker", msg)
            root.destroy()
    except Exception:
        pass


if __name__ == "__main__":
    main()
