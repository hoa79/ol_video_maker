"""Kärnan i OL Video Maker: bygger och kör ffmpeg-kommandot.

Layout (1920x1080):
    +--------------------------------+----------+
    |                                |          |
    |   Headcam (huvudbild)          | Livelox  |
    |   skalad för att passa         | (höger   |
    |   i vänstra delen              |  kolumn) |
    |                                |  Karta:  |
    |                                |  Livelox |
    +--------------------------------+----------+

Headcam och Livelox placeras i två separata rutor bredvid varandra,
så Livelox kan aldrig täcka headcam-bilden. Källtexten "Karta: Livelox"
ritas längst ner i Livelox-kolumnen.
"""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Callable, Dict, List, Optional, Sequence, Tuple

if TYPE_CHECKING:  # pragma: no cover
    from .layers import Box
    from .placing_video import PlacingTrack
    from .pulse_video import PulseTrack
    from .terrain_video import TerrainTrack
    from .clock_video import ClockTrack

OUT_W = 1920
OUT_H = 1080
DEFAULT_LIVELOX_WIDTH = 640
DEFAULT_CREDIT = "Karta: Livelox"
PLACING_CREDIT = "Karta och sträcktider: Livelox"   # när placeringslinjen visas (juristen)

# Ordning vi provar H.264-kodare i. libx264 ger bäst kvalitet men är GPL;
# libopenh264 (BSD) och h264_mf (Windows inbyggd) är alternativ.
ENCODER_PREFERENCE = ("libx264", "libopenh264", "h264_mf")
# Grafikkortets egna H.264-kodare (NVIDIA, Intel, AMD). De ingår i ffmpeg och använder
# drivrutinen som redan finns i datorn. Varje kodare provas med en kort testkodning innan
# den används; fungerar ingen används processorn (ENCODER_PREFERENCE) som förut.
HW_ENCODERS = ("h264_nvenc", "h264_qsv", "h264_amf")
# Hårdvaruavkodning av headcam-filmen (4K HEVC är det tyngsta steget för processorn).
if os.name == "nt":
    HWACCEL_CANDIDATES: Tuple[str, ...] = ("d3d11va", "dxva2")
elif sys.platform == "darwin":
    HWACCEL_CANDIDATES = ("videotoolbox",)
else:
    HWACCEL_CANDIDATES = ()
# Sätt OLVM_NO_HW=1 för att bara använda processorn (felsökning).

# Typsnitt för källtexten. Windows först, sedan vanliga Linux/macOS-sökvägar.
FONT_CANDIDATES = (
    r"C:\Windows\Fonts\segoeui.ttf",
    r"C:\Windows\Fonts\arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/TTF/DejaVuSans.ttf",
    "/Library/Fonts/Arial.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
)
# Fet stil för pulssiffran.
BOLD_FONT_CANDIDATES = (
    r"C:\Windows\Fonts\segoeuib.ttf",
    r"C:\Windows\Fonts\arialbd.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
    "/Library/Fonts/Arial Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
)

CREATE_NO_WINDOW = 0x08000000


class VideoMakerError(Exception):
    """Fel som ska visas för användaren på begriplig svenska."""


# ---------------------------------------------------------------------------
# Tider
# ---------------------------------------------------------------------------

_TIME_RE = re.compile(r"^\s*(?:(\d+):)?(?:(\d+):)?(\d+(?:[.,]\d+)?)\s*$")


def parse_time(text: str) -> float:
    """Tolka "1:02:03", "12:34", "75" eller "12:34,5" till sekunder."""
    if text is None or str(text).strip() == "":
        raise VideoMakerError("Tiden är tom. Skriv till exempel 02:15.")
    m = _TIME_RE.match(str(text))
    if not m:
        raise VideoMakerError(
            f"Kunde inte förstå tiden \"{text}\". Skriv minuter:sekunder, till exempel 02:15."
        )
    a, b, c = m.groups()
    secs = float(c.replace(",", "."))
    if a is not None and secs >= 60:
        raise VideoMakerError(f"Sekunderna i \"{text}\" måste vara mindre än 60.")
    if a is not None and b is not None:  # h:m:s
        if int(b) >= 60:
            raise VideoMakerError(f"Minuterna i \"{text}\" måste vara mindre än 60.")
        return int(a) * 3600 + int(b) * 60 + secs
    if a is not None:  # m:s
        return int(a) * 60 + secs
    return secs


def format_time(seconds: float) -> str:
    seconds = max(0.0, seconds)
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = seconds % 60
    if h:
        return f"{h}:{m:02d}:{s:04.1f}"
    return f"{m:02d}:{s:04.1f}"


# ---------------------------------------------------------------------------
# Filer
# ---------------------------------------------------------------------------

# GoPro-namn: GH010123.MP4 (kapitel 01, inspelning 0123), GX/GS/GL likadant,
# äldre kameror: GOPR0123.MP4 (första kapitlet) och GP010123.MP4.
_GOPRO_RE = re.compile(r"^G(?:OPR|[A-Z](\d{2}))(\d{4})\.", re.IGNORECASE)


def gopro_key(path: str) -> Optional[Tuple[str, int]]:
    """(inspelningsnummer, kapitel) för ett GoPro-filnamn, annars None."""
    m = _GOPRO_RE.match(os.path.basename(path))
    if not m:
        return None
    chapter = int(m.group(1)) if m.group(1) else 0
    return m.group(2), chapter


def sort_headcam_files(paths: Sequence[str]) -> Tuple[List[str], bool]:
    """Sortera headcam-filer i rätt ordning.

    GoPro-filer sorteras på inspelningsnummer och sedan kapitel. Returnerar
    (sorterad lista, True om filerna verkar komma från flera inspelningar).
    """
    keys = [gopro_key(p) for p in paths]
    if paths and all(k is not None for k in keys):
        pairs = sorted(zip(keys, paths), key=lambda kp: (kp[0][0], kp[0][1]))
        recordings = {k[0] for k in keys}  # type: ignore[index]
        return [p for _, p in pairs], len(recordings) > 1
    return sorted(paths, key=lambda p: os.path.basename(p).upper()), False


def ensure_mp4(path: str) -> str:
    """Lägg till .mp4 om användaren skrivit ett filnamn utan ändelse."""
    path = path.strip()
    if path and os.path.splitext(path)[1].lower() != ".mp4":
        path += ".mp4"
    return path


def same_file(a: str, b: str) -> bool:
    def norm(p: str) -> str:
        return os.path.normcase(os.path.realpath(os.path.abspath(p)))
    return norm(a) == norm(b)


# ---------------------------------------------------------------------------
# ffmpeg / ffprobe
# ---------------------------------------------------------------------------


def is_packaged() -> bool:
    """Sant i Windows-paketet (PyInstaller, eller den portabla versionen med signerad Python)."""
    return bool(getattr(sys, "frozen", False) or getattr(sys, "olvm_portable", False))


def _tool_dirs() -> List[str]:
    """Mappar där vi letar efter ffmpeg utöver PATH (t.ex. en medföljande ffmpeg-mapp)."""
    here = os.path.dirname(os.path.abspath(__file__))
    roots = [os.path.dirname(here)]
    if is_packaged():  # paketerad version: ffmpeg ligger bredvid programfilen
        roots.insert(0, os.path.dirname(os.path.abspath(sys.executable)))
    dirs = []
    for root in roots:
        dirs += [os.path.join(root, "ffmpeg", "bin"), os.path.join(root, "ffmpeg")]
    return dirs


def find_tool(name: str) -> str:
    for d in _tool_dirs():
        for candidate in (os.path.join(d, name + ".exe"), os.path.join(d, name)):
            if os.path.isfile(candidate):
                return candidate
    found = shutil.which(name)
    if not found:
        raise VideoMakerError(
            f"Hittar inte programmet {name}. Installera ffmpeg enligt guiden (Del A) "
            "och starta om datorn."
        )
    return found


BLOCKED_MSG = (
    "Windows spärrade programmet {name} (Smart appkontroll eller ett annat skydd), så "
    "OL Video Maker kan inte läsa eller skapa video. Läs avsnittet \"Om Windows spärrar "
    "ffmpeg\" i guiden (Hjälp och guide)."
)


def tool_start_error(cmd: Sequence[str], err: OSError) -> VideoMakerError:
    """Gör om ett fel när ffmpeg/ffprobe skulle startas till ett begripligt fel på svenska."""
    name = os.path.basename(str(cmd[0])) if cmd else "ffmpeg"
    # 4551: "An Application Control policy has blocked this file" (Smart appkontroll/WDAC),
    # 1260: blockerad av grupprincip, 225: virus/oönskat program.
    if getattr(err, "winerror", None) in (4551, 1260, 225) or isinstance(err, PermissionError):
        return VideoMakerError(BLOCKED_MSG.format(name=name))
    return VideoMakerError(f"Kunde inte starta {name}: {err}")


def _run_hidden(cmd: Sequence[str], **kw) -> subprocess.CompletedProcess:
    if os.name == "nt":  # dölj svarta konsolfönster i Windows
        kw.setdefault("creationflags", CREATE_NO_WINDOW)
    try:
        return subprocess.run(cmd, **kw)
    except OSError as e:
        raise tool_start_error(cmd, e) from e


def check_tools() -> None:
    """Kontrollera att ffmpeg och ffprobe finns och faktiskt går att starta."""
    for tool in ("ffmpeg", "ffprobe"):
        res = _run_hidden([find_tool(tool), "-hide_banner", "-version"], capture_output=True,
                          timeout=30)
        if res.returncode != 0:
            raise VideoMakerError(f"{tool} startade men fungerade inte (felkod {res.returncode}).")


@dataclass
class MediaInfo:
    path: str
    duration: float
    width: int
    height: int
    has_audio: bool
    fps: str = "30"  # bildfrekvens som ffmpeg-bråk, t.ex. "60000/1001"
    codec: str = ""  # t.ex. "hevc" eller "h264"
    rotation: int = 0  # grader enligt filens metadata (0 för nästan alla headcams)


def _to_float(value) -> Optional[float]:
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return f if f > 0 else None


def probe(path: str) -> MediaInfo:
    name = os.path.basename(path)
    if not os.path.isfile(path):
        raise VideoMakerError(f"Filen finns inte: {path}")
    cmd = [
        find_tool("ffprobe"), "-v", "error", "-print_format", "json",
        "-show_format", "-show_streams", path,
    ]
    res = _run_hidden(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if res.returncode != 0:
        raise VideoMakerError(f"Kunde inte läsa filen {name}. Är det en video?")
    try:
        data = json.loads(res.stdout or "{}")
    except ValueError:
        raise VideoMakerError(f"Kunde inte läsa filen {name}. Är det en video?")
    streams = data.get("streams", []) or []
    video = next((s for s in streams if s.get("codec_type") == "video"
                  and not (s.get("disposition") or {}).get("attached_pic")), None)
    if video is None:
        raise VideoMakerError(f"Filen {name} innehåller ingen video.")
    has_audio = any(s.get("codec_type") == "audio" for s in streams)
    dur = _to_float((data.get("format") or {}).get("duration")) or _to_float(video.get("duration"))
    if dur is None:
        raise VideoMakerError(
            f"Kunde inte läsa hur lång filen {name} är. Filen kan vara skadad eller ofullständig."
        )
    try:
        w, h = int(video.get("width", 0)), int(video.get("height", 0))
        # Rotering: byt plats på bredd och höjd om videon är roterad 90°.
        rot = 0
        for sd in video.get("side_data_list", []) or []:
            if "rotation" in sd:
                rot = int(float(sd["rotation"]))
        rot = int(float((video.get("tags") or {}).get("rotate", rot)))
    except (TypeError, ValueError):
        raise VideoMakerError(f"Kunde inte läsa bildstorleken i filen {name}.")
    if abs(rot) % 180 == 90:
        w, h = h, w
    fps = "30"
    for key in ("avg_frame_rate", "r_frame_rate"):
        val = str(video.get(key) or "")
        m = re.match(r"^(\d+)/(\d+)$", val)
        if m and int(m.group(1)) > 0 and int(m.group(2)) > 0 and 1 <= int(m.group(1)) / int(m.group(2)) <= 240:
            fps = val
            break
    return MediaInfo(path=path, duration=dur, width=w, height=h, has_audio=has_audio, fps=fps,
                     codec=str(video.get("codec_name") or ""), rotation=rot % 360)


def available_encoders() -> List[str]:
    res = _run_hidden([find_tool("ffmpeg"), "-hide_banner", "-encoders"],
                      capture_output=True, text=True, encoding="utf-8", errors="replace")
    names = []
    for line in res.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0].startswith("V") and parts[1] != "=":
            names.append(parts[1])
    return names


def hardware_allowed() -> bool:
    return os.environ.get("OLVM_NO_HW", "").strip() not in ("1", "true", "ja")


# Resultat av testkodningar/-avkodningar, så att de bara görs en gång per programstart.
_hw_cache: dict = {}


def _encoder_works(encoder: str) -> bool:
    """Gör en kort testkodning (en sekund svart 4K-bild) med samma inställningar som videon."""
    key = ("enc", find_tool("ffmpeg"), encoder)
    if key not in _hw_cache:
        cmd = [find_tool("ffmpeg"), "-hide_banner", "-v", "error", "-nostdin",
               "-f", "lavfi", "-i", "color=c=black:s=3840x2160:r=30:d=0.3",
               *encoder_args(encoder, 2), "-f", "null", "-"]
        try:
            res = _run_hidden(cmd, capture_output=True, timeout=30)
            _hw_cache[key] = res.returncode == 0
        except (subprocess.TimeoutExpired, VideoMakerError):
            _hw_cache[key] = False
    return _hw_cache[key]


def choose_encoder(preferred: Optional[str] = None, hardware: bool = True) -> str:
    """Välj H.264-kodare: grafikkortets om det fungerar (snabbast), annars processorns."""
    encs = available_encoders()
    if preferred:
        if preferred not in encs:
            raise VideoMakerError(f"Din ffmpeg saknar kodaren {preferred}.")
        return preferred
    if hardware and hardware_allowed():
        for e in HW_ENCODERS:
            if e in encs and _encoder_works(e):
                return e
    for e in ENCODER_PREFERENCE:
        if e in encs:
            return e
    raise VideoMakerError("Din ffmpeg saknar H.264-kodare. Installera ffmpeg enligt guiden.")


def is_hardware_encoder(encoder: str) -> bool:
    return encoder in HW_ENCODERS


def choose_hwaccel(info: "MediaInfo") -> Optional[str]:
    """Hårdvaruavkodning som fungerar för den här filen, eller None (processorn avkodar).

    Provas med en kort avkodning av filens början, så att en drivrutin som inte klarar
    formatet (t.ex. äldre grafik och HEVC) aldrig används i den riktiga körningen.
    """
    if not hardware_allowed():
        return None
    for accel in HWACCEL_CANDIDATES:
        key = ("dec", find_tool("ffmpeg"), accel, info.codec, info.width, info.height)
        if key not in _hw_cache:
            cmd = [find_tool("ffmpeg"), "-hide_banner", "-v", "error", "-nostdin",
                   "-hwaccel", accel, "-t", "0.5", "-i", info.path, "-map", "0:v:0",
                   "-f", "null", "-"]
            try:
                res = _run_hidden(cmd, capture_output=True, text=True, encoding="utf-8",
                                  errors="replace", timeout=30)
                # Om grafikkortet inte klarar filen skriver ffmpeg "Failed setup …" och avkodar
                # med processorn i stället; då vinner vi inget och använder inte hårdvaran.
                err = (res.stderr or "").lower()
                _hw_cache[key] = res.returncode == 0 and "fail" not in err and "hwaccel" not in err
            except (subprocess.TimeoutExpired, VideoMakerError):
                _hw_cache[key] = False
        if _hw_cache[key]:
            return accel
    return None


def gpu_scale_allowed() -> bool:
    return hardware_allowed() and os.environ.get("OLVM_NO_GPU_SCALE", "").strip() not in (
        "1", "true", "ja")


def fit_size(src_w: int, src_h: int, box_w: int, box_h: int) -> Tuple[int, int]:
    """Största jämna storlek med filmens form som får plats i rutan (som scale med
    force_original_aspect_ratio=decrease och force_divisible_by=2)."""
    if src_w <= 0 or src_h <= 0:
        return _even(box_w), _even(box_h)
    f = min(box_w / src_w, box_h / src_h)
    return max(2, _even(round(src_w * f))), max(2, _even(round(src_h * f)))


def gpu_scale_chain(w: int, h: int) -> str:
    """Filter som gör om grafikkortets 4K-bilder till rutans storlek innan de kopieras till
    processorn: kopian blir en fjärdedel så stor och processorn slipper skala 4K-bilder."""
    return f"scale_d3d11=width={w}:height={h}:format=nv12,hwdownload,format=nv12,"


def choose_gpu_scale(info: "MediaInfo", hwaccel: Optional[str]) -> bool:
    """Om headcam-filmen kan skalas på grafikkortet (Windows, d3d11va och ffmpeg 8 eller
    senare). Provas med en kort skalning av filens början, precis som avkodningen."""
    if hwaccel != "d3d11va" or not gpu_scale_allowed() or info.rotation:
        return False
    if not has_filter("scale_d3d11"):
        return False
    key = ("gpuscale", find_tool("ffmpeg"), info.codec, info.width, info.height)
    if key not in _hw_cache:
        w, h = fit_size(info.width, info.height, 1280, 720)
        cmd = [find_tool("ffmpeg"), "-hide_banner", "-v", "error", "-nostdin",
               "-hwaccel", "d3d11va", "-hwaccel_output_format", "d3d11", "-t", "0.5",
               "-i", info.path, "-map", "0:v:0", "-vf", gpu_scale_chain(w, h).rstrip(","),
               "-f", "null", "-"]
        try:
            res = _run_hidden(cmd, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=30)
            _hw_cache[key] = res.returncode == 0 and not (res.stderr or "").strip()
        except (subprocess.TimeoutExpired, VideoMakerError):
            _hw_cache[key] = False
    return _hw_cache[key]


# Bithastighet för kodare utan CRF (grafikkortets kodare m.fl.). YouTube rekommenderar
# 8-12 Mbit/s för 1080p och 35-45 Mbit/s för 4K; vi ligger i överkant.
def _bitrate_args(scale: int) -> List[str]:
    if scale == 1:
        return ["-b:v", "12M", "-maxrate", "20M", "-bufsize", "24M"]
    return ["-b:v", "40M", "-maxrate", "60M", "-bufsize", "80M"]


def encoder_args(encoder: str, scale: int = 1) -> List[str]:
    if encoder == "libx264":
        # "veryfast": klart snabbare än "faster" och skillnaden syns inte efter YouTubes
        # omkodning (CRF 20 håller kvaliteten, filen blir bara lite större).
        return ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-profile:v", "high",
                "-pix_fmt", "yuv420p"]
    if encoder == "h264_nvenc":
        return ["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "21",
                *_bitrate_args(scale), "-profile:v", "high", "-pix_fmt", "yuv420p"]
    if encoder == "h264_qsv":
        return ["-c:v", "h264_qsv", "-preset", "medium", *_bitrate_args(scale),
                "-profile:v", "high", "-pix_fmt", "nv12"]
    if encoder == "h264_amf":
        return ["-c:v", "h264_amf", "-quality", "balanced", "-rc", "vbr_peak",
                *_bitrate_args(scale), "-profile:v", "high", "-pix_fmt", "yuv420p"]
    # Övriga kodare utan CRF: en fast bithastighet som räcker gott för YouTube.
    return ["-c:v", encoder, "-b:v", "12M" if scale == 1 else "40M", "-pix_fmt", "yuv420p"]


def has_filter(name: str) -> bool:
    res = _run_hidden([find_tool("ffmpeg"), "-hide_banner", "-filters"],
                      capture_output=True, text=True, encoding="utf-8", errors="replace")
    return any(len(p) >= 2 and p[1] == name for p in (l.split() for l in res.stdout.splitlines()))


def find_font(bold: bool = False) -> Optional[str]:
    for f in (BOLD_FONT_CANDIDATES if bold else ()) + FONT_CANDIDATES:
        if os.path.isfile(f):
            return f
    return None


def _escape_filter_value(value: str) -> str:
    """Skydda ett värde så att det går att använda inom '...' i en ffmpeg-filtergraf."""
    v = value.replace("\\", "/") if os.name == "nt" else value
    v = v.replace("\\", "\\\\").replace("'", "'\\\\\\''").replace(":", "\\:")
    return v


# ---------------------------------------------------------------------------
# Projektinställningar och kommandobygge
# ---------------------------------------------------------------------------


@dataclass
class Job:
    headcam_files: List[str]          # en eller flera GoPro-filer i ordning
    livelox_file: str
    output_file: str
    headcam_sync: float = 0.0         # tid i headcam när "synkögonblicket" sker (t.ex. starten)
    livelox_sync: float = 0.0         # samma ögonblick i Livelox-inspelningen
    # Hastigheten i Livelox när kartan spelades in (1 = verklig tid, 4 = fyra gånger fortare).
    # Inspelningen saktas ner lika mycket, så att kartan går i takt med headcam-filmen.
    livelox_speed: float = 1.0
    lead_in: float = 5.0              # sekunder att ta med före synkögonblicket
    end_time: Optional[float] = None  # tid i headcam där videon ska sluta (None = till slutet)
    tail_seconds: Optional[float] = None  # bara de sista N sekunderna (provvideo vid slutet)
    livelox_width: int = DEFAULT_LIVELOX_WIDTH
    encoder: Optional[str] = None
    credit_text: Optional[str] = DEFAULT_CREDIT  # None eller "" = ingen text
    headcam_flip: bool = False        # vänd headcam-bilden 180° (kameran satt upp och ner)
    scale: int = 1                    # 1 = Full HD (1920x1080), 2 = 4K (3840x2160)
    pulse: Optional["PulseTrack"] = None  # puls från klockan (frivilligt), se pulse_video.py
    placing: Optional["PlacingTrack"] = None  # placeringslinjen (frivilligt), placing_video.py
    terrain: Optional["TerrainTrack"] = None  # höjd och fart (frivilligt), terrain_video.py
    clock: Optional["ClockTrack"] = None  # klocka (tid sedan start) under videon, clock_video.py
    # Bildfrekvens i videon, t.ex. "30000/1001". None = samma som kameran. Färre bilder per
    # sekund i 4K gör videon klart snabbare att skapa (se half_fps).
    fps: Optional[str] = None
    # Var puls, placering, höjd och fart eller klocka ligger (#29): "pulse" -> Box i Full HD-
    # pixlar (layers.py). Saknas den valda saken här ligger fältet under filmen som förut.
    # En post per sak, så att flera lager samtidigt (#67) kan läggas till senare.
    boxes: Dict[str, "Box"] = field(default_factory=dict)


def _fps_value(fps: str) -> float:
    m = re.match(r"^(\d+)(?:/(\d+))?$", str(fps or ""))
    if not m or int(m.group(1)) <= 0 or (m.group(2) is not None and int(m.group(2)) <= 0):
        return 0.0
    return int(m.group(1)) / int(m.group(2) or 1)


def half_fps(fps: str) -> Optional[str]:
    """Halva bildfrekvensen (60 -> 30, 59,94 -> 29,97, 50 -> 25), eller None om filmen redan
    har högst 31 bilder per sekund (då finns inget att vinna)."""
    if _fps_value(fps) <= 31:
        return None
    num, _, den = str(fps).partition("/")
    den = int(den or 1)
    if int(num) % 2 == 0:
        return f"{int(num) // 2}/{den}"
    return f"{num}/{den * 2}"


@dataclass
class Plan:
    cmd: List[str]
    duration: float
    encoder: str
    hwaccel: Optional[str] = None
    gpu_scale: bool = False
    temp_files: List[str] = field(default_factory=list)
    credit_drawn: bool = False
    pulse_drawn: bool = False
    placing_drawn: bool = False
    terrain_drawn: bool = False
    clock_drawn: bool = False


def _even(x: float) -> int:
    return int(x) // 2 * 2


LIVELOX_SPEED_MIN = 1.0
LIVELOX_SPEED_MAX = 32.0
LIVELOX_SPEEDS = (1, 2, 4, 8, 16)   # knapparna i steg 1
LIVELOX_BLEND_FPS = 30


def livelox_seek(hc_time: float, headcam_sync: float, livelox_sync: float, speed: float,
                 livelox_duration: float) -> Tuple[float, float]:
    """Var i Livelox-inspelningen en viss tid i headcam-filmen finns: (tid i inspelningen,
    svart väntetid i videon innan kartan börjar). Inspelningen är gjord i speed gånger
    verklig fart, så speed sekunder i headcam motsvarar en sekund i inspelningen."""
    ll_t = livelox_sync + (hc_time - headcam_sync) / speed
    delay = 0.0
    if ll_t < 0:
        delay, ll_t = -ll_t * speed, 0.0
    # Börjar videon efter att Livelox-inspelningen tagit slut: visa sista kartbilden.
    return min(ll_t, max(0.0, livelox_duration - 1.0)), delay


def livelox_slowdown(speed: float, fps: str) -> str:
    """Filter som saktar ner en Livelox-inspelning gjord i högre fart till verklig tid.
    Varje kartbild visas då längre; framerate tonar mjukt mellan bilderna i stället för att
    kartan hoppar (billigt: kartan är liten jämfört med headcam-filmen)."""
    if abs(speed - 1.0) < 1e-6:
        return ""
    # Toningen görs med högst LIVELOX_BLEND_FPS bilder per sekund; overlay visar sedan samma
    # kartbild i flera bildrutor. Att tona i 60 bilder per sekund tog lika lång tid som allt
    # annat tillsammans (#64) och syns inte på en karta som rör sig långsamt.
    if _fps_value(fps) > LIVELOX_BLEND_FPS:
        fps = str(LIVELOX_BLEND_FPS)
    return f"setpts=(PTS-STARTPTS)*{speed:g},framerate=fps={fps},"


# Headcam-filmen har nästan alltid tid före starten och efter målgången som Livelox-
# inspelningen saknar. När bara hela längderna är kända delas kvoten med det här talet.
HEADCAM_EXTRA = 1.3


def guess_livelox_speed(headcam_duration: float, livelox_duration: float,
                        race_in_headcam: Optional[float] = None,
                        race_in_livelox: Optional[float] = None) -> Optional[int]:
    """Gissa farten i Livelox: en inspelning i 4x är ungefär en fjärdedel så lång som loppet.

    När starten och målgången är markerade jämförs loppets längd i headcam-filmen
    (målgång - start) med resten av Livelox-inspelningen efter starten (man stoppar
    inspelningen vid målgången). Annars jämförs hela längderna, och då räknas med att
    headcam-filmen är ungefär 1,3 gånger så lång som loppet. Kvoten avrundas till närmaste
    knapp (i logaritmisk skala). None om något saknas."""
    if race_in_headcam and race_in_livelox and race_in_headcam > 0 and race_in_livelox > 0:
        ratio = race_in_headcam / race_in_livelox
    elif headcam_duration > 0 and livelox_duration > 0:
        ratio = headcam_duration / livelox_duration / HEADCAM_EXTRA
    else:
        return None
    return min(LIVELOX_SPEEDS, key=lambda s: abs(math.log(max(ratio, 0.01) / s)))


def pulse_overlays(b, k: int, H: int, font: Optional[str], bold_font: Optional[str]) -> str:
    """Pulsbandets overlay-kedja (hjärtat, kurvan, siffran och zonskylten) för en bild som är
    H pixlar hög; bandet ligger längst ner. Börjar med "[pm];" och fortsätter kedjan.
    Används av den vanliga videon och av Reels (#57)."""
    from .pulse_video import BAND_H
    overlay = (
        f"[pm];[pm]sendcmd=f='{_escape_filter_value(b.cmd_file)}'[pm0];"
        f"[pm0][pband]overlay=x={b.gx}:y={b.gy}[pm1];"
        f"[pm1][phs]overlay@phs=x='{b.x_expr}-{b.heart // 2}':y=-1000[pm2];"
        f"[pm2][phb]overlay@phb=x='{b.x_expr}-{b.heart_big // 2}':y=-1000"
    )
    if b.zones:
        # Zonskylten (rundade hörn, #48). Före första pulsvärdet står den utanför bilden.
        from .pulse_video import CHIP_X, CHIP_Y
        cy = H - BAND_H * k + CHIP_Y * k if b.first_zone is not None else -1000
        overlay += f"[pm3];[pm3][pzc]overlay@pzchip=x={CHIP_X * k}:y={cy}"
    text_font = bold_font or font
    if text_font:
        band_y = H - BAND_H * k
        ff = _escape_filter_value(text_font)
        if b.zones:
            from .pulse_video import (CHIP_H, CHIP_W, CHIP_X, CHIP_Y, ZONE_COLORS,
                                      hex_color, zone_chip_text, zone_name_text)
            shown = b.first_zone is not None
            zc = hex_color(ZONE_COLORS[b.first_zone if shown else 0])
        else:
            zc = "0xff5a6a"
        overlay += (
            f",drawtext@pbpm=fontfile='{ff}':text='{b.first_bpm}':fontsize={66 * k}"
            f":fontcolor={zc}:x={30 * k}:y={band_y + 30 * k}"
        )
        if b.zones:
            # Skylttexten på skylten och zonens namn under den (design A, #30).
            chip_txt = zone_chip_text(b.first_zone) if shown else "\u00a0"
            name_txt = zone_name_text(b.first_zone) if shown else "\u00a0"
            overlay += (
                f",drawtext@pzon=fontfile='{ff}':text='{chip_txt}'"
                f":expansion=none:fontsize={26 * k}:fontcolor=0x141414"
                f":x={CHIP_X * k}+({CHIP_W * k}-text_w)/2"
                f":y={band_y + CHIP_Y * k}+({CHIP_H * k}-text_h)/2"
            )
            if font:
                overlay += (
                    f",drawtext@pzname=fontfile='{_escape_filter_value(font)}'"
                    f":text='{name_txt}':expansion=none"
                    f":fontsize={21 * k}:fontcolor={zc}:x={182 * k}:y={band_y + 94 * k}"
                )
        if font:
            f2 = _escape_filter_value(font)
            overlay += (
                f",drawtext=fontfile='{f2}':text='slag/min':expansion=none:fontsize={22 * k}"
                f":fontcolor=white@0.85:x={32 * k}:y={band_y + 102 * k}"
            )
            if b.max_bpm:
                overlay += (
                    f",drawtext=fontfile='{f2}':text='max {b.max_bpm}':expansion=none"
                    f":fontsize={18 * k}:fontcolor=0x8a8a8a:x={32 * k}:y={band_y + 134 * k}"
                )
    return overlay


def build_plan(job: Job, headcam_infos: Sequence[MediaInfo], livelox_info: MediaInfo,
               encoder: str, font: Optional[str] = None, bold_font: Optional[str] = None,
               tmpdir: Optional[str] = None, hwaccel: Optional[str] = None,
               gpu_scale: bool = False) -> Plan:
    if not headcam_infos:
        raise VideoMakerError("Välj minst en headcam-fil.")
    total_hc = sum(i.duration for i in headcam_infos)

    if not (0 <= job.headcam_sync <= total_hc):
        raise VideoMakerError(
            f"Synktiden i headcam ({format_time(job.headcam_sync)}) ligger utanför videon "
            f"(som är {format_time(total_hc)} lång)."
        )
    if not (0 <= job.livelox_sync <= livelox_info.duration):
        raise VideoMakerError(
            f"Synktiden i Livelox ({format_time(job.livelox_sync)}) ligger utanför inspelningen "
            f"(som är {format_time(livelox_info.duration)} lång)."
        )
    if not (LIVELOX_SPEED_MIN <= job.livelox_speed <= LIVELOX_SPEED_MAX):
        raise VideoMakerError("Hastigheten i Livelox måste vara mellan 1x och 32x.")
    if not (160 <= job.livelox_width <= OUT_W - 640):
        raise VideoMakerError("Livelox-kolumnens bredd måste vara mellan 160 och 1280 pixlar.")
    if sum(x is not None for x in (job.pulse, job.placing, job.terrain, job.clock)) > 1:
        raise VideoMakerError("Fältet under videon räcker till en sak: välj puls, höjd och fart, "
                              "placering eller klocka.")
    if job.scale not in (1, 2):
        raise VideoMakerError("Upplösningen måste vara Full HD eller 4K.")
    if job.fps is not None and _fps_value(job.fps) <= 0:
        raise VideoMakerError("Ogiltig bildfrekvens.")
    # Full HD (1920x1080) eller 4K (3840x2160): allt mäts i Full HD-pixlar och skalas upp.
    k = job.scale
    W, H = OUT_W * k, OUT_H * k
    lw = _even(job.livelox_width * k)

    start = max(0.0, job.headcam_sync - max(0.0, job.lead_in))
    end = total_hc if job.end_time is None else min(job.end_time, total_hc)
    if job.tail_seconds:
        start = max(start, end - job.tail_seconds)
    if end <= start:
        raise VideoMakerError("Sluttiden måste ligga efter starttiden.")
    duration = end - start

    ll_seek, ll_delay = livelox_seek(start, job.headcam_sync, job.livelox_sync,
                                     job.livelox_speed, livelox_info.duration)

    ffmpeg = find_tool("ffmpeg")
    cmd: List[str] = [ffmpeg, "-hide_banner", "-y", "-nostdin"]
    temp_files: List[str] = []

    # Headcam-inputs: bara de kapitelfiler som behövs för [start, end]. Varje fil får en
    # egen -i med -ss, så att ffmpeg kan hoppa direkt till rätt ställe. (concat-demuxern
    # avkodar i stället allt från filens början, vilket tar minuter med 4K-film.)
    segments: List[Tuple[MediaInfo, float]] = []  # (fil, starttid i filen)
    offset = 0.0
    for info in headcam_infos:
        file_end = offset + info.duration
        if file_end > start and offset < end:
            segments.append((info, max(0.0, start - offset)))
        offset = file_end
    if not segments:  # avrundning: ta sista filen
        segments.append((headcam_infos[-1], max(0.0, headcam_infos[-1].duration - duration)))
    gpu_scale = gpu_scale and hwaccel == "d3d11va"
    for info, local_start in segments:
        if hwaccel:
            # Grafikkortet avkodar 4K-filmen. Med gpu_scale stannar bilderna i grafikkortet
            # tills de skalats ner till rutans storlek (#64); annars kopieras hela 4K-bilden
            # till processorn för skalning och montering.
            cmd += ["-hwaccel", hwaccel]
            if gpu_scale:
                cmd += ["-hwaccel_output_format", "d3d11"]
        cmd += ["-ss", f"{local_start:.3f}", "-i", info.path]
    n_hc = len(segments)
    ll_idx = n_hc
    # Bildfrekvensen i videon. Ett lägre värde än kamerans sätts direkt efter avkodningen, så
    # att skalning, band och kodning bara görs för de bilder som blir kvar.
    out_fps = job.fps or segments[0][0].fps
    reduce_fps = job.fps is not None and _fps_value(job.fps) < _fps_value(segments[0][0].fps) - 0.01

    # Livelox
    cmd += ["-ss", f"{ll_seek:.3f}", "-i", livelox_info.path]

    # Tyst ljud om headcam saknar ljud
    hc_audio = all(info.has_audio for info, _ in segments)
    if not hc_audio:
        cmd += ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000"]

    hc_box_w = W - lw
    ll_x = hc_box_w
    # Flyttat lager (#29): puls, placering m.m. ritas genomskinligt i den ruta som användaren
    # valt, ovanpå videon. Headcam-filmen får då hela höjden.
    from .layers import active_kind, band_layer, overlay_xy
    kind = active_kind(job)
    box = job.boxes.get(kind) if kind else None
    layer_chains: List[str] = []
    layer_xy = None
    if box is not None:
        box = box.clamped()
        lx, ly, ow, oh = overlay_xy(box, k)
        if tmpdir is None:
            tmpdir = tempfile.mkdtemp(prefix="olvm_lager_")
            temp_files.append(tmpdir)
        layer_chains, _tmp = band_layer(job, kind, k, box.src_w, ow, oh, start, duration,
                                        out_fps, (font, bold_font), cmd, tmpdir,
                                        _escape_filter_value, label="vis", shadow=True)
        temp_files += _tmp
        layer_xy = (lx, ly)
    # Med puls: headcam-bilden får plats ovanför pulsbandet längst ner, så bandet aldrig
    # täcker filmen. En 16:9-film hamnar på samma ställe som utan puls.
    band = None
    pband = None
    hc_box_h = H
    if job.placing is not None and box is None:
        from .placing_video import BAND_H as PBAND_H, build_band as build_placing
        hc_box_h = H - PBAND_H * k
        if tmpdir is None:
            tmpdir = tempfile.mkdtemp(prefix="olvm_placering_")
            temp_files.append(tmpdir)
        first = ll_idx + 1 + (0 if hc_audio else 1)
        pband = build_placing(job.placing, tmpdir, k, hc_box_w // k, start, duration, first,
                              (font, bold_font), _escape_filter_value)
        cmd += pband.inputs
    if job.pulse is not None and box is None:
        from .pulse_video import BAND_H, build_band
        hc_box_h = H - BAND_H * k
        if tmpdir is None:
            tmpdir = tempfile.mkdtemp(prefix="olvm_puls_")
            temp_files.append(tmpdir)
        first = ll_idx + 1 + (0 if hc_audio else 1)
        band = build_band(job.pulse, tmpdir, k, hc_box_w, H, start, duration, first,
                          fps=out_fps)
        cmd += band.inputs
    tband = None
    if job.terrain is not None and box is None:
        from .terrain_video import BAND_H as TBAND_H, build_band as build_terrain
        hc_box_h = H - TBAND_H * k
        if tmpdir is None:
            tmpdir = tempfile.mkdtemp(prefix="olvm_hojd_")
            temp_files.append(tmpdir)
        first = ll_idx + 1 + (0 if hc_audio else 1)
        tband = build_terrain(job.terrain, tmpdir, k, hc_box_w, H, start, duration, first,
                              (font, bold_font), _escape_filter_value, fps=out_fps)
        cmd += tband.inputs
    clock = None
    if job.clock is not None and box is None:
        from .clock_video import BAND_H as CBAND_H, build_clock
        hc_box_h = H - CBAND_H * k
        if tmpdir is None:
            tmpdir = tempfile.mkdtemp(prefix="olvm_klocka_")
            temp_files.append(tmpdir)
        # Varje input har precis ett "-i", så nästa inputs nummer är antalet hittills.
        clock = build_clock(job.clock, tmpdir, k, start, duration, cmd.count("-i"),
                            (font, bold_font), _escape_filter_value, fps=out_fps,
                            box_w=hc_box_w // k, out_h=OUT_H)
        cmd += clock.inputs

    hc_fit_h = hc_box_h

    def gpu(i: int) -> str:
        if not gpu_scale:
            return ""
        info = segments[i][0]
        return gpu_scale_chain(*fit_size(info.width, info.height, hc_box_w, hc_fit_h))

    chains: List[str] = []
    if n_hc == 1:
        hc_v = (f"[0:v:0]fps={out_fps}," if reduce_fps else "[0:v:0]") + gpu(0)
        audio_map = "0:a:0" if hc_audio else f"{ll_idx + 1}:a:0"
    else:
        # concat-filtret kräver samma bildstorlek, SAR, bildfrekvens och ljudformat i alla
        # delar. Normalisera därför varje del till headcam-rutans storlek och första
        # filens bildfrekvens, så att även filer från olika kameror går att foga ihop.
        fps = out_fps
        pads = ""
        for i in range(n_hc):
            early = f"fps={fps}," if reduce_fps else ""
            chains.append(
                f"[{i}:v:0]{early}{gpu(i)}scale={hc_box_w}:{hc_fit_h}:force_original_aspect_ratio=decrease"
                f":force_divisible_by=2,pad={hc_box_w}:{hc_fit_h}:(ow-iw)/2:(oh-ih)/2:color=black,"
                f"setsar=1,fps={fps},format=yuv420p[hv{i}]"
            )
            pads += f"[hv{i}]"
            if hc_audio:
                chains.append(
                    f"[{i}:a:0]aresample=48000,"
                    f"aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[ha{i}]"
                )
                pads += f"[ha{i}]"
        chains.append(f"{pads}concat=n={n_hc}:v=1:a={1 if hc_audio else 0}[hcv]"
                      + ("[hca]" if hc_audio else ""))
        hc_v = "[hcv]"
        audio_map = "[hca]" if hc_audio else f"{ll_idx + 1}:a:0"

    flip = "hflip,vflip," if job.headcam_flip else ""  # 180° = spegla både vågrätt och lodrätt
    hc_chain = (
        f"{hc_v}{flip}scale={hc_box_w}:{hc_fit_h}:force_original_aspect_ratio=decrease:force_divisible_by=2,"
        f"setsar=1,"
        f"pad={W}:{H}:0:'min((oh-ih)/2,{hc_box_h}-ih)':color=black,"
        f"format=yuv420p[base]"
    )
    # Kartan skalas först och saktas ner sedan: toningen i livelox_slowdown blir då billig.
    ll_chain = (
        f"[{ll_idx}:v]scale={lw}:{H}:force_original_aspect_ratio=decrease:force_divisible_by=2,"
        f"setsar=1,format=yuv420p,{livelox_slowdown(job.livelox_speed, out_fps)}"
    ).rstrip(",")
    if ll_delay > 0:
        ll_chain += f",tpad=start_duration={ll_delay:.3f}:start_mode=add:color=black"
    ll_chain += "[ll]"
    # Livelox centreras i höger kolumn. eof_action=repeat: sista kartbilden står kvar
    # om Livelox-inspelningen tar slut före headcam-videon.
    overlay = f"[base][ll]overlay=x={ll_x}+({lw}-w)/2:y=({H}-h)/2:eof_action=repeat"
    credit_drawn = False
    credit = job.credit_text
    if credit == DEFAULT_CREDIT and job.placing is not None:
        credit = PLACING_CREDIT
    if credit and font:
        # Källtexten ritas längst ner i Livelox-kolumnen, aldrig över headcam. En lång text
        # görs mindre så att den får plats i en smal kolumn.
        size = max(14, min(28, int(job.livelox_width * 0.9 / (0.52 * max(1, len(credit))))))
        overlay += (
            f",drawtext=fontfile='{_escape_filter_value(font)}'"
            f":text='{_escape_filter_value(credit)}'"
            f":expansion=none:fontsize={size * k}:fontcolor=white:box=1:boxcolor=black@0.55:boxborderw={8 * k}"
            f":x={ll_x}+({lw}-text_w)/2:y=h-text_h-{24 * k}"
        )
        credit_drawn = True
    pulse_drawn = False
    if band is not None:
        overlay += pulse_overlays(band, k, H, font, bold_font)
        chains += band.chains
        pulse_drawn = True
    placing_drawn = False
    if pband is not None:
        overlay += pband.overlays
        chains += pband.chains
        placing_drawn = True
    terrain_drawn = False
    if tband is not None:
        overlay += tband.overlays
        chains += tband.chains
        terrain_drawn = True
    clock_drawn = False
    if clock is not None:
        overlay += clock.overlays
        chains += clock.chains
        clock_drawn = True
    if layer_xy is not None:
        chains += layer_chains
        overlay += f"[lay];[lay][vis]overlay=x={layer_xy[0]}:y={layer_xy[1]}:format=auto"
        pulse_drawn = kind == "pulse"
        placing_drawn = kind == "placing"
        terrain_drawn = kind == "terrain"
        clock_drawn = kind == "clock"
    overlay += ",format=yuv420p[v]"
    filtergraph = ";".join(chains + [hc_chain, ll_chain, overlay])

    cmd += [
        "-filter_complex", filtergraph,
        "-map", "[v]", "-map", audio_map,
        "-t", f"{duration:.3f}",
    ]
    cmd += encoder_args(encoder, k)
    cmd += [
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-movflags", "+faststart",
        "-progress", "pipe:1", "-nostats",
        job.output_file,
    ]
    return Plan(cmd=cmd, duration=duration, encoder=encoder, hwaccel=hwaccel,
                gpu_scale=gpu_scale, temp_files=temp_files, credit_drawn=credit_drawn, pulse_drawn=pulse_drawn,
                placing_drawn=placing_drawn, terrain_drawn=terrain_drawn,
                clock_drawn=clock_drawn)


# ---------------------------------------------------------------------------
# Felmeddelanden
# ---------------------------------------------------------------------------

_ERROR_HINTS = (
    (("permission denied",),
     "Programmet fick inte skriva eller läsa en fil. Stäng videon i andra program "
     "(till exempel en videospelare) och försök igen."),
    (("no space left",),
     "Disken är full. Frigör utrymme eller spara videon på en annan disk."),
    (("unable to choose an output format", "unable to find a suitable output format"),
     "Filnamnet för den färdiga videon måste sluta på .mp4."),
    (("invalid data found when processing input", "moov atom not found"),
     "En av videofilerna verkar vara skadad eller ofullständig. Kopiera den från kameran igen."),
    (("no such file or directory",),
     "En fil eller mapp hittades inte. Kontrollera att filerna finns kvar och att mappen "
     "du sparar i finns."),
    (("error while opening encoder", "could not open encoder", "cannot load", "no capable devices"),
     "Videokodaren kunde inte starta. Installera ffmpeg enligt guiden (Del A)."),
)


def explain_ffmpeg_error(lines: Sequence[str]) -> str:
    text = "\n".join(lines).lower()
    for needles, hint in _ERROR_HINTS:
        if any(n in text for n in needles):
            return hint
    return "Något gick fel när videon skulle skapas."


def _write_log(cmd: Sequence[str], lines: Sequence[str]) -> Optional[str]:
    try:
        path = os.path.join(tempfile.gettempdir(), "ol_video_maker_logg.txt")
        with open(path, "w", encoding="utf-8") as f:
            f.write("Kommando:\n" + " ".join(cmd) + "\n\nUtskrift från ffmpeg:\n")
            f.write("\n".join(lines) + "\n")
        return path
    except OSError:
        return None


# ---------------------------------------------------------------------------
# Körning
# ---------------------------------------------------------------------------

ProgressCallback = Callable[[float], None]


def render(job: Job, progress: Optional[ProgressCallback] = None,
           log: Optional[Callable[[str], None]] = None,
           cancel_flag: Optional[Callable[[], bool]] = None,
           on_process: Optional[Callable[[subprocess.Popen], None]] = None) -> str:
    """Skapa videon. progress får ett värde 0.0-1.0. Returnerar sökvägen till filen.

    on_process får ffmpeg-processen när den startat, så att anroparen kan avsluta den
    (till exempel när fönstret stängs).
    """
    if not job.headcam_files:
        raise VideoMakerError("Välj minst en headcam-fil (steg 1 i programmet).")
    if not job.livelox_file:
        raise VideoMakerError("Välj Livelox-inspelningen (steg 2 i programmet).")
    if not job.output_file or not job.output_file.strip():
        raise VideoMakerError("Välj var den färdiga videon ska sparas.")
    job.output_file = ensure_mp4(job.output_file)
    for src in list(job.headcam_files) + [job.livelox_file]:
        if same_file(src, job.output_file):
            raise VideoMakerError("Den färdiga videon får inte skriva över en av dina originalfiler.")
    out_dir = os.path.dirname(os.path.abspath(job.output_file))
    if not os.path.isdir(out_dir):
        raise VideoMakerError(f"Mappen finns inte: {out_dir}")

    hc_infos = [probe(p) for p in job.headcam_files]
    ll_info = probe(job.livelox_file)
    font = bold_font = None
    if job.placing is not None and not has_filter("ass"):
        raise VideoMakerError("Den här ffmpeg kan inte rita placeringslinjen (filtret ass "
                              "saknas). Använd ffmpeg som följer med programmet.")
    if (job.credit_text or job.pulse is not None or job.placing is not None
            or job.terrain is not None) \
            and has_filter("drawtext"):
        font = find_font()
        bold_font = find_font(bold=True)

    # Först med grafikkortet (avkodning och/eller kodning) om det fungerar, annars eller om
    # det går fel: en gång till med bara processorn, precis som tidigare versioner.
    encoder = choose_encoder(job.encoder)
    hwaccel = choose_hwaccel(hc_infos[0])
    attempts = []
    if hwaccel and all(choose_gpu_scale(i, hwaccel) for i in hc_infos):
        attempts.append((encoder, hwaccel, True))
    attempts.append((encoder, hwaccel, False))
    if hwaccel or is_hardware_encoder(encoder):
        attempts.append((choose_encoder(job.encoder, hardware=False), None, False))

    for n, (enc, accel, gscale) in enumerate(attempts):
        last = n == len(attempts) - 1
        plan = build_plan(job, hc_infos, ll_info, enc, font=font, bold_font=bold_font,
                          hwaccel=accel, gpu_scale=gscale)
        if log:
            log("Kodare: " + enc + (f", avkodning: {accel}" if accel else "")
                + (", skalning: grafikkortet" if gscale else ""))
            if job.credit_text and not plan.credit_drawn:
                log("Källtexten kunde inte ritas (typsnitt eller drawtext saknas).")
            log("Kommando: " + " ".join(plan.cmd))
        returncode, all_lines, cancelled = _run_plan(plan, progress, cancel_flag, on_process)
        if cancelled:
            _remove(job.output_file)
            raise VideoMakerError("Avbrutet.")
        if returncode == 0:
            break
        _remove(job.output_file)  # ta bort halvfärdig fil
        if not last:
            if log:
                log("Grafikkortet klarade inte videon. Försöker igen "
                    + ("utan skalning i grafikkortet." if gscale else "med processorn."))
            if progress:
                progress(0.0)
            continue
        log_path = _write_log(plan.cmd, all_lines)
        msg = explain_ffmpeg_error(all_lines)
        details = "\n".join(all_lines[-8:])
        if log_path:
            msg += f"\n\nTekniska detaljer finns i filen:\n{log_path}"
        msg += "\n\nSista raderna från ffmpeg:\n" + details
        raise VideoMakerError(msg)
    if progress:
        progress(1.0)
    return job.output_file


def _remove(path: str) -> None:
    try:
        os.remove(path)
    except OSError:
        pass


def _run_plan(plan: Plan, progress: Optional[ProgressCallback],
              cancel_flag: Optional[Callable[[], bool]],
              on_process: Optional[Callable[[subprocess.Popen], None]]
              ) -> Tuple[int, List[str], bool]:
    """Kör ffmpeg-kommandot. Returnerar (felkod, ffmpegs sista rader, avbrutet)."""
    kw = {}
    if os.name == "nt":
        kw["creationflags"] = CREATE_NO_WINDOW
    all_lines: List[str] = []
    cancelled = False
    try:
        try:
            proc = subprocess.Popen(plan.cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                    text=True, encoding="utf-8", errors="replace", **kw)
        except OSError as e:
            raise tool_start_error(plan.cmd, e) from e
        if on_process:
            on_process(proc)

        def _drain_stderr():
            for line in proc.stderr:  # type: ignore[union-attr]
                all_lines.append(line.rstrip())
                if len(all_lines) > 400:
                    del all_lines[:100]

        def _watch_cancel():
            while proc.poll() is None:
                if cancel_flag and cancel_flag():
                    proc.terminate()
                    return
                time.sleep(0.2)

        t_err = threading.Thread(target=_drain_stderr, daemon=True)
        t_err.start()
        if cancel_flag:
            threading.Thread(target=_watch_cancel, daemon=True).start()
        for line in proc.stdout:  # type: ignore[union-attr]
            line = line.strip()
            if line.startswith("out_time_us="):
                try:
                    us = int(line.split("=", 1)[1])
                except ValueError:
                    continue
                if progress and plan.duration > 0:
                    progress(min(1.0, us / 1_000_000 / plan.duration))
        proc.wait()
        t_err.join(timeout=2)
        proc.stdout.close()  # type: ignore[union-attr]
        proc.stderr.close()  # type: ignore[union-attr]
        cancelled = bool(cancel_flag and cancel_flag())
    finally:
        for f in plan.temp_files:
            if os.path.isdir(f):
                shutil.rmtree(f, ignore_errors=True)
                continue
            _remove(f)
    return proc.returncode, all_lines, cancelled
