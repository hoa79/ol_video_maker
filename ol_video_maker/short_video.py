"""Kort video för mobilen: ca 1 minut i stående format (9:16) för TikTok, Instagram och Reels.

Användaren väljer själv bitarna ur loppet (Reels i steg 5). Programmet föreslår ett förval: starten,
några kontroller och målgången. Varje bit skapas för sig och bitarna fogas sedan ihop utan
att kodas om. Då behöver ffmpeg bara öppna en headcam-fil i taget (4K-avkodning på
grafikkortet tål inte många filer samtidigt), och förloppet blir jämnt.

Layout (1080 x 1920), skiss D2 som valdes 2026-12-11 (#56):
    +-----------------------+  0
    |        .--------.     |      Livelox-kartan uppe till höger som ett lager ovanpå filmen.
    |        | karta  |     |      Det vita i kartan tas bort (genomskinligt), kanterna tonas
    |        '--------'     |      ut mjukt och en svag vit slöja bakom gör linjerna läsbara.
    |                       |
    |  Headcam i helbild    |      headcam fyller hela bilden; den liggande filmen beskärs på
    |  (mitten av filmen)   |      sidorna till stående. Ingen skylt med kontroll och tid.
    |                       |
    |░░░░░░░░░░░░░░░░░░░░░░░|  1660 mjuk mörk toning nertill (läsbar text över filmen)
    |    Karta: Livelox     |
    |  ==== förlopp ====    |      appens egen text hamnar här
    +-----------------------+  1920
"""

from __future__ import annotations

import os
import shutil
import tempfile
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Callable, List, Optional, Sequence, Tuple

from .core import (DEFAULT_CREDIT, MediaInfo, Plan, ProgressCallback, VideoMakerError,
                   _escape_filter_value, _remove, _run_plan, _write_log, choose_encoder,
                   choose_hwaccel, encoder_args, ensure_mp4, explain_ffmpeg_error, find_font,
                   find_tool, has_filter, is_hardware_encoder, livelox_seek, livelox_slowdown,
                   _run_hidden, probe, same_file)

if TYPE_CHECKING:  # pragma: no cover
    from .clock_video import ClockTrack
    from .placing_video import PlacingTrack
    from .pulse_video import PulseTrack
    from .splits import Splits
    from .terrain_video import TerrainTrack

W, H = 1080, 1920
MAP_MAX_W, MAP_MAX_H = 700, 874   # största kartan uppe till höger (D2)
MAP_MARGIN = 10             # avstånd till högerkanten
MAP_TOP = 30                # avstånd till överkanten
MAP_EDGE = 80               # så brett kartans kanter tonas ut (px)
MAP_OPACITY = 0.75          # hela kartan är lite genomskinlig, så att sjöar och öppen mark
                            # inte döljer filmen (0,65 2026-12-11; 0,75 2026-12-12: kartan syntes för svagt)
MAP_VEIL = 0.6              # den vita slöjan bakom kartan (0 = ingen, 1 = helt vit) i ljus film
                            # (0,35 2026-12-11; 0,6 2026-12-12: kartans bakgrund för genomskinlig)
# I mörk film (natt-OL) skulle kartans genomskinliga vita bli svart (#70). Därför mäts hur
# ljus filmen är i varje bit, och slöjan blir starkare ju mörkare filmen är: VEIL_DARK när
# filmens ljushet (0-255) är DARK_LUMA eller lägre, MAP_VEIL från BRIGHT_LUMA och uppåt.
VEIL_DARK = 0.8
DARK_LUMA, BRIGHT_LUMA = 30.0, 100.0
KEY_SIMILARITY = 0.12       # colorkey: så nära vitt som blir helt genomskinligt
KEY_BLEND = 0.18            # och mjuk övergång därifrån (inga taggiga kanter)
SHADE_H = 260               # mörk toning nertill bakom källan och förloppet
SHADE_BAND_H = 560          # högre toning när puls, placering m.m. ligger nertill (#57)
BAND_H = 180                # fältet för puls, placering, höjd och fart eller klocka (som i
BAND_ZOOM = 1.5             # den vanliga videon) ritas 720 px brett och förstoras 1,5 gånger,
BAND_SRC_W = 720            # så att texten blir läsbar på mobilen
BAND_OUT_H = 270
SHADE_MAX = 0.8             # så mörk den är längst ner
BOTTOM_Y = H - 180          # överkanten på området där källan och förloppet står
BAR_H = 12
BAR_Y = BOTTOM_Y + 50       # förloppsstapeln, med marginal på sidorna
BAR_X = 48
BAND_Y = BOTTOM_Y - BAND_OUT_H  # ligger direkt ovanför källan och förloppet
# Flera saker samtidigt (#67) staplas nertill, den första närmast förloppet. Varje rad blir
# då lite lägre (förstoras 1,2 gånger i stället för 1,5), så att filmen syns ovanför.
STACK_SRC_W = 900
STACK_OUT_H = 216
FPS = "30"                  # mobilerna visar 30 bilder/s, och det går snabbt att skapa
CLIP_SECONDS = 8.0          # en bit som användaren lägger till
MAX_SECONDS = 60.0          # Reels, TikTok och Instagram: högst ca 1 minut
MAX_CLIPS = 15
PRIMARY = "0xb0127f"        # samma färg som knapparna i programmet
BEFORE_PUNCH = 6.0          # en kontrollbit börjar så långt före stämplingen
START_BEFORE = 1.0          # startbiten börjar en sekund före starten


@dataclass
class Clip:
    start: float            # tid i headcam-filmen (alla filer efter varandra)
    length: float
    name: str = ""          # "Start", "Kontroll 7", "Målgång" eller "" (en bit du valde)


@dataclass
class ShortJob:
    headcam_files: List[str]
    livelox_file: str
    output_file: str
    clips: List[Clip]
    headcam_sync: float = 0.0
    livelox_sync: float = 0.0
    livelox_speed: float = 1.0        # farten i Livelox vid inspelningen, se Job
    headcam_flip: bool = False
    credit_text: Optional[str] = DEFAULT_CREDIT
    encoder: Optional[str] = None
    # Lopptiden på skyltarna räknas som placeringslinjen (splits.race_time, #33):
    # målgången i filmen (steg 3) och din sluttid från sträcktiderna, om de finns.
    race_end: Optional[float] = None
    finish: Optional[float] = None
    # Det som är valt i videon läggs ovanpå filmen nertill med genomskinlig bakgrund (#57),
    # staplat i ordningen order om det är flera (#67). Samma spår som i den vanliga videon.
    pulse: Optional["PulseTrack"] = None
    placing: Optional["PlacingTrack"] = None
    terrain: Optional["TerrainTrack"] = None
    clock: Optional["ClockTrack"] = None
    order: List[str] = field(default_factory=list)


def band_rows(n: int) -> Tuple[int, int]:
    """(dukens bredd, radens höjd) för n saker staplade nertill."""
    return (BAND_SRC_W, BAND_OUT_H) if n <= 1 else (STACK_SRC_W, STACK_OUT_H)


def band_ys(n: int) -> List[int]:
    """Överkanten för varje rad: den första direkt ovanför källan och förloppet."""
    _, h = band_rows(n)
    return [BOTTOM_Y - (i + 1) * h for i in range(n)]


def short_path(output: str) -> str:
    """OL-video.mp4 -> OL-video_kort.mp4 (bredvid den vanliga videon)."""
    out = ensure_mp4(output or "OL-video.mp4")
    base, ext = os.path.splitext(out)
    return base + "_kort" + ext


def race_clock(seconds: float) -> str:
    s = int(max(0.0, seconds) + 0.5)
    if s >= 3600:
        return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}"
    return f"{s // 60}:{s % 60:02d}"


def label(clip: Clip, hc_sync: float, number: int = 0, count: int = 0,
          race_end: Optional[float] = None, finish: Optional[float] = None) -> str:
    """Texten överst i videon, t.ex. "Kontroll 7 · 23:14" eller "Bit 3 av 7 · 23:14".
    Tiden är samma lopptid som placeringslinjen och klockan (splits.race_time)."""
    from .splits import race_time
    if clip.name == "Start":
        return "Start"
    t = race_clock(race_time(clip.start + clip.length / 2, hc_sync, race_end, finish))
    name = clip.name or (f"Bit {number} av {count}" if number and count else "")
    return f"{name} · {t}" if name else t


def total(clips: Sequence[Clip]) -> float:
    return sum(c.length for c in clips)


# ---------------------------------------------------------------------------
# Förval
# ---------------------------------------------------------------------------


def _fit(start: float, length: float, lo: float, hi: float) -> Optional[Tuple[float, float]]:
    """Flytta biten så att den ligger inom [lo, hi]. None om det inte går."""
    length = min(length, hi - lo)
    if length < 1.0:
        return None
    start = max(lo, min(start, hi - length))
    return start, length


def add_clip(clips: List[Clip], clip: Clip, lo: float, hi: float) -> bool:
    """Lägg till en bit i tidsordning. En bit som överlappar en annan kapas så att samma sak
    inte visas två gånger, och biten kortas om det bara finns lite plats kvar av minuten.
    False om biten inte får plats."""
    room = MAX_SECONDS - total(clips)          # finns det bara lite plats kvar blir biten kortare
    if room < 2.0 or len(clips) >= MAX_CLIPS:
        return False
    f = _fit(clip.start, min(clip.length, room), lo, hi)
    if f is None:
        return False
    start, length = f
    end = start + length
    for c in clips:
        c_end = c.start + c.length
        if start < c_end and end > c.start:   # överlapp: kapa mot grannen
            if start >= c.start:
                start = c_end
            else:
                end = c.start
    if end - start < 2.0:
        return False
    if total(clips) + (end - start) > MAX_SECONDS + 0.01:
        return False
    clips.append(Clip(start, end - start, clip.name))
    clips.sort(key=lambda c: c.start)
    return True


def suggest(hc_sync: float, end: float, duration: float, splits: Optional["Splits"] = None,
            me: Optional[int] = None, n_middle: int = 5, race_end: Optional[float] = None,
            finish: Optional[float] = None) -> List[Clip]:
    """Förvalda bitar: starten, n_middle bitar mitt i loppet och målgången.

    Har användaren klistrat in sträcktider och valt sig själv tas de kontroller där man var
    snabbast och där man tappade mest mot den bästa på sträckan. Kontrolltiderna kommer
    från sträcktiderna (inte från videons eller klockans tid). Annars sprids bitarna jämnt.
    race_end/finish: målgången i filmen och sluttiden; då räknas sträcktiderna om till filmens
    tid på samma sätt som splits.race_time (fast baklänges).
    """
    scale = 1.0
    if race_end is not None and finish and race_end > hc_sync:
        scale = (race_end - hc_sync) / finish
    end = min(end, duration)
    clips: List[Clip] = []
    if end - hc_sync < 10:
        add_clip(clips, Clip(max(0.0, hc_sync - START_BEFORE), CLIP_SECONDS, "Start"), 0.0, end)
        return clips
    add_clip(clips, Clip(hc_sync - START_BEFORE, CLIP_SECONDS, "Start"), 0.0, end)
    finish = Clip(end - CLIP_SECONDS, CLIP_SECONDS, "Målgång")
    punches = _punches(splits, me, n_middle) if splits is not None and me is not None else None
    if punches:
        for idx, t in punches:
            add_clip(clips, Clip(hc_sync + t * scale - BEFORE_PUNCH, CLIP_SECONDS,
                                 f"Kontroll {idx + 1}"),
                     0.0, finish.start)
    else:
        span = finish.start - (hc_sync + CLIP_SECONDS)
        for i in range(n_middle):
            mid = hc_sync + CLIP_SECONDS + span * (i + 0.5) / n_middle
            add_clip(clips, Clip(mid - CLIP_SECONDS / 2, CLIP_SECONDS, ""), 0.0, finish.start)
    add_clip(clips, finish, 0.0, end)
    return clips


def _punches(sp: "Splits", me: int, n: int) -> List[Tuple[int, float]]:
    """(kontrollens ordningsnummer, tid från start) för de n mest intressanta kontrollerna:
    de sträckor där du tappade mest mot den bästa och de där du var snabbast."""
    r = sp.runners[me]
    n_ctrl = len(sp.controls) - 1          # sista är målet
    legs = []
    for i in range(min(n_ctrl, len(r.splits))):
        t = r.splits[i]
        prev = 0 if i == 0 else r.splits[i - 1]
        if t is None or prev is None:
            continue
        mine = t - prev
        best = None
        for o in sp.runners:
            if len(o.splits) <= i or o.splits[i] is None:
                continue
            op = 0 if i == 0 else o.splits[i - 1]
            if op is None:
                continue
            leg = o.splits[i] - op
            if leg > 0 and (best is None or leg < best):
                best = leg
        if best is None or mine <= 0:
            continue
        legs.append((i, float(t), mine / best))
    if not legs:
        return []
    by_loss = sorted(legs, key=lambda x: -x[2])
    by_fast = sorted(legs, key=lambda x: x[2])
    picked: List[Tuple[int, float, float]] = []
    n_loss = (n + 1) // 2
    for x in by_loss[:n_loss] + by_fast:
        if len(picked) >= n:
            break
        if x not in picked:
            picked.append(x)
    return sorted([(i, t) for i, t, _ in picked], key=lambda p: p[1])


# ---------------------------------------------------------------------------
# ffmpeg
# ---------------------------------------------------------------------------


def _pieces(clip: Clip, infos: Sequence[MediaInfo]) -> List[Tuple[MediaInfo, float, float]]:
    """(fil, start i filen, längd) för biten. En bit kan gå över en kapitelgräns."""
    out = []
    offset = 0.0
    end = clip.start + clip.length
    for info in infos:
        f_end = offset + info.duration
        a, b = max(clip.start, offset), min(end, f_end)
        if b - a > 0.05:
            out.append((info, a - offset, b - a))
        offset = f_end
    return out


def map_size(ll_w: int, ll_h: int) -> Tuple[int, int]:
    """Kartans storlek uppe till höger: hela inspelningen syns och får plats i
    MAP_MAX_W x MAP_MAX_H (jämna mått)."""
    s = min(MAP_MAX_W / max(1, ll_w), MAP_MAX_H / max(1, ll_h))
    return max(2, int(ll_w * s) // 2 * 2), max(2, int(ll_h * s) // 2 * 2)


def _smooth(d: float, edge: float) -> float:
    """0 vid kanten, 1 en bit in, mjuk övergång (smoothstep)."""
    x = min(1.0, max(0.0, d / edge))
    return x * x * (3 - 2 * x)


def _pam(w: int, h: int, rows) -> bytes:
    head = (b"P7\nWIDTH %d\nHEIGHT %d\nDEPTH 4\nMAXVAL 255\nTUPLTYPE RGB_ALPHA\nENDHDR\n"
            % (w, h))
    return head + b"".join(rows)


def _feather(w: int, h: int) -> Tuple[List[float], List[float]]:
    edge = min(MAP_EDGE, w / 4, h / 4)
    fx = [_smooth(min(x + 0.5, w - x - 0.5), edge) for x in range(w)]
    fy = [_smooth(min(y + 0.5, h - y - 0.5), edge) for y in range(h)]
    return fx, fy


def mask_image(w: int, h: int) -> bytes:
    """Grå PGM-bild: vit inne i kartan, mjukt mot svart vid kanterna. Kartans genomskinlighet
    (efter colorkey) multipliceras med den, så att även färgade ytor tonas ut mot filmen."""
    fx, fy = _feather(w, h)
    head = b"P5\n%d %d\n255\n" % (w, h)
    return head + b"".join(bytes(int(255 * MAP_OPACITY * fx[x] * fy[y] + 0.5) for x in range(w))
                           for y in range(h))


def veil_image(w: int, h: int) -> bytes:
    """Den vita slöjan bakom kartan, med samma mjuka kanter. Bilden är helt vit inne i kartan;
    hur stark slöjan blir (veil_strength) sätts i filtret för varje bit."""
    fx, fy = _feather(w, h)
    rows = []
    for y in range(h):
        rows.append(b"".join(b"\xff\xff\xff" + bytes((int(255 * fx[x] * fy[y] + 0.5),))
                             for x in range(w)))
    return _pam(w, h, rows)


def shade_image(height: int = SHADE_H) -> bytes:
    """Mörk toning nertill: genomskinlig överst, SHADE_MAX svart längst ner."""
    rows = []
    for y in range(height):
        a = int(255 * SHADE_MAX * _smooth(y, height - 1) + 0.5)
        rows.append((b"\x00\x00\x00" + bytes((a,))) * W)
    return _pam(W, height, rows)


@dataclass
class LayerFiles:
    """Bilderna till kartlagret; skapas en gång för hela den korta videon."""
    edge: str
    veil: str
    shade: str
    map_w: int
    map_h: int
    shade_h: int = SHADE_H


def write_layer_files(folder: str, ll_info: MediaInfo, band: int = 0) -> LayerFiles:
    """band: hur många saker (puls, placering …) som ligger nertill. Toningen räcker upp
    bakom alla."""
    mw, mh = map_size(ll_info.width or 16, ll_info.height or 9)
    n = int(band)
    sh = SHADE_H if n <= 0 else SHADE_BAND_H if n == 1 else \
        min(H - MAP_TOP, BOTTOM_Y - band_ys(n)[-1] + SHADE_BAND_H - BAND_OUT_H)
    paths = []
    for name, data in (("kant.pgm", mask_image(mw, mh)), ("sloja.pam", veil_image(mw, mh)),
                       ("toning.pam", shade_image(sh))):
        path = os.path.join(folder, name)
        with open(path, "wb") as f:
            f.write(data)
        paths.append(path)
    return LayerFiles(paths[0], paths[1], paths[2], mw, mh, sh)


def _band_chain(job: ShortJob, start: float, length: float,
                fonts: Tuple[Optional[str], Optional[str]], cmd: List[str],
                tmpdir: Optional[str]) -> List[Tuple[str, int, List[str]]]:
    """Lägger till inputs i cmd och returnerar en rad per vald sak: (etikett, y, filterkedjor
    som skapar [etikett], W x radhöjd med genomskinlig bakgrund). Samma lager som när fältet
    flyttas i den vanliga videon (layers.py, #29). Flera saker staplas (#67)."""
    from .layers import active_kinds, band_layer
    kinds = active_kinds(job)
    if not kinds:
        return []
    if tmpdir is None:
        tmpdir = tempfile.mkdtemp(prefix="olvm_kort_band_")
    src_w, out_h = band_rows(len(kinds))
    rows = []
    for i, (kind, y) in enumerate(zip(kinds, band_ys(len(kinds)))):
        lab = "band" if i == 0 else f"band{i}"
        chains, _ = band_layer(job, kind, 1, src_w, W, out_h, start, length, FPS, fonts,
                               cmd, os.path.join(tmpdir, kind), _escape_filter_value, label=lab)
        rows.append((lab, y, chains))
    return rows


def veil_strength(luma: Optional[float]) -> float:
    """Slöjans styrka för en bit vars film har ljusheten luma (0-255, medel uppe i bilden där
    kartan ligger). Okänd ljushet ger den vanliga slöjan."""
    if luma is None:
        return MAP_VEIL
    k = min(1.0, max(0.0, (luma - DARK_LUMA) / (BRIGHT_LUMA - DARK_LUMA)))
    return VEIL_DARK + (MAP_VEIL - VEIL_DARK) * k


def film_luma(pieces: Sequence[Tuple[MediaInfo, float, float]], flip: bool = False,
              samples: int = 3) -> Optional[float]:
    """Medelljusheten (0-255) i övre halvan av filmen, där kartan ligger, från några bildrutor
    i biten (undre halvan om filmen vänds upp och ner). None om det inte gick att mäta."""
    total = sum(p[2] for p in pieces)
    if total <= 0:
        return None
    y = "ih-oh" if flip else "0"
    values: List[float] = []
    for k in range(samples):
        t = total * (k + 0.5) / samples
        info, local, dur = pieces[-1]
        for piece in pieces:
            if t < piece[2]:
                info, local, dur = piece
                break
            t -= piece[2]
        # -noaccurate_seek: den första bilden blir nyckelbilden före tidpunkten, så bara den
        # avkodas och mätningen går fort även i 4K HEVC (#64). Den kan ligga några sekunder
        # tidigare, vilket inte spelar någon roll för ljusheten. (-skip_frame nokey gav ingen
        # bild alls tillsammans med -ss.)
        cmd = [find_tool("ffmpeg"), "-v", "error", "-nostdin", "-noaccurate_seek",
               "-ss", f"{local + min(t, dur):.3f}", "-i", info.path, "-frames:v", "1", "-vf",
               f"crop='min(iw,ih*9/16)':'min(ih,iw*16/9)/2':(iw-ow)/2:{y},scale=32:16,format=gray",
               "-f", "rawvideo", "-"]
        try:
            res = _run_hidden(cmd, capture_output=True, timeout=60)
        except Exception:  # mätningen får aldrig stoppa videon
            continue
        if res.returncode == 0 and res.stdout:
            values.append(sum(res.stdout) / len(res.stdout))
    return sum(values) / len(values) if values else None


def build_clip_plan(job: ShortJob, index: int, infos: Sequence[MediaInfo], ll_info: MediaInfo,
                    encoder: str, out: str, fonts: Tuple[Optional[str], Optional[str]],
                    layer: LayerFiles, hwaccel: Optional[str], progress_from: float,
                    progress_to: float, tmpdir: Optional[str] = None,
                    luma: Optional[float] = None, measure_luma: bool = True) -> Plan:
    """luma: filmens ljushet i biten om den redan är mätt (render_short mäter varje bit en
    gång, inte vid varje försök med en ny kodare, #64)."""
    clip = job.clips[index]
    font, bold_font = fonts
    pieces = _pieces(clip, infos)
    if not pieces:
        raise VideoMakerError(f"Bit {index + 1} ligger utanför filmen.")
    length = sum(p[2] for p in pieces)
    cmd: List[str] = [find_tool("ffmpeg"), "-hide_banner", "-y", "-nostdin"]
    for info, local, dur in pieces:
        if hwaccel:
            cmd += ["-hwaccel", hwaccel]
        cmd += ["-ss", f"{local:.3f}", "-t", f"{dur:.3f}", "-i", info.path]
    n = len(pieces)
    ll_t, ll_delay = livelox_seek(clip.start, job.headcam_sync, job.livelox_sync,
                                  job.livelox_speed, ll_info.duration)
    cmd += ["-ss", f"{ll_t:.3f}", "-i", ll_info.path]
    ll_idx = n
    has_audio = all(p[0].has_audio for p in pieces)
    if not has_audio:
        cmd += ["-f", "lavfi", "-t", f"{length:.3f}", "-i",
                "anullsrc=channel_layout=stereo:sample_rate=48000"]
    nxt = ll_idx + (1 if has_audio else 2)
    bar_w = W - 2 * BAR_X
    i_bar, i_track, i_edge, i_veil, i_shade = range(nxt, nxt + 5)
    cmd += ["-f", "lavfi", "-t", f"{length:.3f}", "-i", f"color=c={PRIMARY}:s={bar_w}x{BAR_H}:r={FPS}",
            "-f", "lavfi", "-t", f"{length:.3f}", "-i", f"color=c=0x5a5a5a:s={bar_w}x{BAR_H}:r={FPS}",
            "-i", layer.edge, "-i", layer.veil, "-i", layer.shade]

    chains: List[str] = []
    # Headcam i helbild: mitten av filmen beskärs till 9:16 först (billigt) och skalas sedan.
    norm = (f"fps={FPS},crop='min(iw,ih*9/16)':'min(ih,iw*16/9)',"
            f"scale={W}:{H}:flags=bicubic,setsar=1,format=yuv420p")
    afmt = "aresample=48000,aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo"
    if n == 1:
        chains.append(f"[0:v:0]{norm}[hcv]")
        if has_audio:
            chains.append(f"[0:a:0]{afmt}[hca]")
    else:
        pads = ""
        for i in range(n):
            chains.append(f"[{i}:v:0]{norm}[hv{i}]")
            pads += f"[hv{i}]"
            if has_audio:
                chains.append(f"[{i}:a:0]{afmt}[ha{i}]")
                pads += f"[ha{i}]"
        chains.append(f"{pads}concat=n={n}:v=1:a={1 if has_audio else 0}[hcv]"
                      + ("[hca]" if has_audio else ""))
    flip = "hflip,vflip," if job.headcam_flip else ""
    chains.append(f"[hcv]{flip}null[base]")
    # Stillbilderna läses en gång och upprepas av loop-filtret (som i pulse_video).
    rep = f"loop=loop=-1:size=1,setpts=N/({FPS})/TB"
    if luma is None and measure_luma:
        luma = film_luma(pieces, job.headcam_flip)
    veil = veil_strength(luma)
    # Slöjan och toningen görs om till videons färgformat redan här, en gång, i stället för
    # i varje bildruta.
    chains += [f"[{i_edge}:v]format=gray,{rep}[edge]",
               f"[{i_veil}:v]format=rgba,colorchannelmixer=aa={veil:.3f},format=yuva420p,{rep}"
               f"[veil]",
               f"[{i_shade}:v]format=yuva420p,{rep}[shade]"]
    # Kartan: skalas till sin ruta och allt vitt görs genomskinligt (colorkey). Sedan tonas
    # kanterna ut: genomskinligheten multipliceras med en mjuk mask (UX-granskningen av PR 63:
    # färgade ytor som sjöar slutade annars tvärt vid kanten). Innan inspelningen börjar är
    # rutan vit = genomskinlig.
    mw, mh = layer.map_w, layer.map_h
    mx, my = W - MAP_MARGIN - mw, MAP_TOP
    ll = (f"[{ll_idx}:v]{livelox_slowdown(job.livelox_speed, str(FPS))}fps={FPS},"
          f"scale={mw}:{mh}:flags=bicubic,setsar=1,format=rgb24")
    if ll_delay > 0:
        ll += f",tpad=start_duration={ll_delay:.3f}:start_mode=add:color=white"
    ll += (f",colorkey=color=0xFFFFFF:similarity={KEY_SIMILARITY}:blend={KEY_BLEND},"
           f"format=rgba,split[lk1][lk2];[lk2]alphaextract[la];"
           f"[la][edge]blend=all_mode=multiply:shortest=1[la2];[lk1][la2]alphamerge[ll]")
    chains.append(ll)
    # Förloppet för hela den korta videon: fylls från progress_from till progress_to. Stapeln
    # glider in i sin grå ränna; det som hamnar utanför rännan klipps bort av overlay.
    chains.append(f"[{i_track}:v][{i_bar}:v]overlay=eval=frame:y=0:shortest=1"
                  f":x='-{bar_w}+{bar_w}*({progress_from:.5f}+{progress_to - progress_from:.5f}"
                  f"*min(t/{length:.3f},1))'[bar]")
    # Puls, placering, höjd och fart eller klocka (#57): samma bilder som i den vanliga videon
    # ritas på en svart duk som är lika bred som Reels-videon, och det svarta görs genomskinligt.
    rows = _band_chain(job, clip.start, length, fonts, cmd, tmpdir)
    v = (f"[base][veil]overlay=x={mx}:y={my}[m0];"
         f"[m0][ll]overlay=x={mx}:y={my}:eof_action=repeat[m1];"
         f"[m1][shade]overlay=x=0:y={H - layer.shade_h}[m2];"
         f"[m2][bar]overlay=x={BAR_X}:y={BAR_Y}:eof_action=repeat")
    for i, (lab, y, ch_) in enumerate(rows):
        chains += ch_
        v += f"[m{3 + i}];[m{3 + i}][{lab}]overlay=x=0:y={y}"
    if font and job.credit_text:
        f2 = _escape_filter_value(font)
        v += (f",drawtext=fontfile='{f2}':text='{_escape_filter_value(job.credit_text)}'"
              f":expansion=none:fontsize=24:fontcolor=white@0.9:shadowcolor=black@0.6"
              f":shadowx=2:shadowy=2:x=(w-text_w)/2:y={BOTTOM_Y}+({BAR_Y - BOTTOM_Y}-text_h)/2")
    v += ",format=yuv420p[v]"
    chains.append(v)
    if has_audio:
        fade = min(0.3, length / 4)
        chains.append(f"[hca]afade=t=in:d={fade:.2f},afade=t=out:st={length - fade:.3f}"
                      f":d={fade:.2f}[a]")
        amap = "[a]"
    else:
        amap = f"{ll_idx + 1}:a:0"
    cmd += ["-filter_complex", ";".join(chains), "-map", "[v]", "-map", amap,
            "-t", f"{length:.3f}"]
    cmd += encoder_args(encoder, 1)
    cmd += ["-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
            "-progress", "pipe:1", "-nostats", out]
    return Plan(cmd=cmd, duration=length, encoder=encoder, hwaccel=hwaccel,
                credit_drawn=bool(font and job.credit_text))


def build_join_cmd(list_file: str, out: str) -> List[str]:
    return [find_tool("ffmpeg"), "-hide_banner", "-y", "-nostdin", "-f", "concat", "-safe", "0",
            "-i", list_file, "-c", "copy", "-movflags", "+faststart", out]


def _concat_line(path: str) -> str:
    return "file '" + path.replace("\\", "/").replace("'", "'\\''") + "'\n"


def render_short(job: ShortJob, progress: Optional[ProgressCallback] = None,
                 cancel_flag: Optional[Callable[[], bool]] = None,
                 on_process: Optional[Callable] = None,
                 log: Optional[Callable[[str], None]] = None) -> str:
    """Skapa den korta videon. Returnerar sökvägen till filen."""
    if not job.clips:
        raise VideoMakerError("Välj minst en bit till den korta videon.")
    if total(job.clips) > MAX_SECONDS + 0.5:
        raise VideoMakerError("Den korta videon får vara högst 60 sekunder. Ta bort en bit.")
    job.output_file = ensure_mp4(job.output_file)
    for src in list(job.headcam_files) + [job.livelox_file]:
        if same_file(src, job.output_file):
            raise VideoMakerError("Den korta videon får inte skriva över en av dina originalfiler.")
    out_dir = os.path.dirname(os.path.abspath(job.output_file))
    if not os.path.isdir(out_dir):
        raise VideoMakerError(f"Mappen finns inte: {out_dir}")
    infos = [probe(p) for p in job.headcam_files]
    ll_info = probe(job.livelox_file)
    fonts: Tuple[Optional[str], Optional[str]] = (None, None)
    if has_filter("drawtext"):
        fonts = (find_font(), find_font(bold=True))

    encoder = choose_encoder(job.encoder)
    hwaccel = choose_hwaccel(infos[0])
    attempts = [(encoder, hwaccel)]
    if hwaccel or is_hardware_encoder(encoder):
        attempts.append((choose_encoder(job.encoder, hardware=False), None))

    lengths = [sum(p[2] for p in _pieces(c, infos)) for c in job.clips]
    whole = max(0.1, sum(lengths))
    tmp = tempfile.mkdtemp(prefix="olvm_kort_")
    try:
        n_band = sum(x is not None for x in (job.pulse, job.placing, job.terrain, job.clock))
        layer = write_layer_files(tmp, ll_info, band=n_band)
        # Filmens ljushet mäts en gång per bit, före försöken med olika kodare.
        lumas = [film_luma(_pieces(c, infos), job.headcam_flip) for c in job.clips]
        for n_try, (enc, accel) in enumerate(attempts):
            last_try = n_try == len(attempts) - 1
            parts: List[str] = []
            failed: Optional[Tuple[Plan, List[str]]] = None
            done = 0.0
            for i in range(len(job.clips)):
                part = os.path.join(tmp, f"bit_{i + 1:02d}.mp4")
                a, b = done / whole, (done + lengths[i]) / whole
                plan = build_clip_plan(job, i, infos, ll_info, enc, part, fonts, layer,
                                       accel, a, b, tmpdir=os.path.join(tmp, f"band_{i}"),
                                       luma=lumas[i], measure_luma=False)
                if log:
                    log("Kommando: " + " ".join(plan.cmd))
                cb = None
                if progress:
                    # 95 % till bitarna, sista 5 % till ihopfogningen.
                    cb = (lambda p, a=a, b=b: progress(0.95 * (a + (b - a) * p)))
                code, lines, cancelled = _run_plan(plan, cb, cancel_flag, on_process)
                if cancelled:
                    _remove(job.output_file)
                    raise VideoMakerError("Avbrutet.")
                if code != 0:
                    failed = (plan, lines)
                    break
                parts.append(part)
                done += lengths[i]
            if failed is None:
                break
            if not last_try:
                if progress:
                    progress(0.0)
                continue
            plan, lines = failed
            msg = explain_ffmpeg_error(lines)
            log_path = _write_log(plan.cmd, lines)
            if log_path:
                msg += f"\n\nTekniska detaljer finns i filen:\n{log_path}"
            raise VideoMakerError(msg + "\n\nSista raderna från ffmpeg:\n" + "\n".join(lines[-8:]))
        list_file = os.path.join(tmp, "bitar.txt")
        with open(list_file, "w", encoding="utf-8") as f:
            f.writelines(_concat_line(p) for p in parts)
        join = Plan(cmd=build_join_cmd(list_file, job.output_file), duration=0.0, encoder="copy")
        code, lines, cancelled = _run_plan(join, None, cancel_flag, on_process)
        if cancelled:
            _remove(job.output_file)
            raise VideoMakerError("Avbrutet.")
        if code != 0:
            _remove(job.output_file)
            raise VideoMakerError(explain_ffmpeg_error(lines) + "\n\nSista raderna från ffmpeg:\n"
                                  + "\n".join(lines[-8:]))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if progress:
        progress(1.0)
    return job.output_file
