"""Pulsbandet i videon (design A, godkänd 2026-11-27).

Under headcam-bilden, i det svarta fältet, visas hela loppets pulskurva. Till vänster står
pulsen nu i stora siffror. Ett rött hjärta åker längs kurvan vid aktuell tid och slår i samma
takt som pulsen (159 slag/min = 159 slag per minut). Ytan under kurvan till vänster om hjärtat
är färgad (det man har sprungit, vit linje överst), till höger grå (det som är kvar).

Allt ritas av ffmpeg:
- Två bilder av kurvan (röd och grå) ritas här i Python som PPM, utan extra bibliotek.
  Den grå bilden beskärs och läggs över den röda från hjärtats position och åt höger.
- Hjärtat är en PAM-bild med genomskinlighet. Det flyttas och slår med kommandon från
  en sendcmd-fil, som också byter siffran.

Pulszoner (issue #30, design A "kurvan färgas efter zon"): om klockfilen har zongränser (eller
en maxpuls) får den sprungna kurvan och siffran zonens färg, och en skylt "ZON 4" med zonens
namn står under "slag/min" (december 2026: hela ytan under kurvan har zonens färg, som höjd och fart, och
maxpulsen visas inte längre). Kurvan har samma ruta som höjd och fart, så att de linjerar.
Skylten är en PAM-bild med rundade hörn (en rad per zon, beskärs med crop). Kurvans färg och
skylten använder samma zonföljd (zone_series, med fördröjning), så de byter zon samtidigt
(issue #48). Före första pulsvärdet syns ingen skylt.
"""

from __future__ import annotations

import math
import os
from dataclasses import dataclass
from typing import List, Optional, Tuple

from .fitfile import HeartRate, zone_of

BAND_H = 180          # pulsbandets höjd i Full HD-pixlar (svarta fältet under en 16:9-headcam)
SS = 2                # kurvan ritas i dubbel storlek och skalas ner (mjuka kanter)
RED = (255, 90, 106)
WHITE = (255, 255, 255)
GREY_FILL = (42, 42, 42)     # det som är kvar: grå yta och grå linje (som höjd och fart)
GREY_LINE = (102, 102, 102)
BEAT_SECONDS = 0.13   # hur länge hjärtat är stort vid varje slag

# Zonfärger (som i Garmin Connect): 0 = under zon 1, sedan zon 1–5.
ZONE_COLORS = [(110, 110, 110), (160, 166, 174), (59, 143, 224), (63, 191, 95), (240, 150, 46),
               (232, 67, 79)]
ZONE_NAMES = ["under zon 1", "Uppvärmning", "Lätt", "Aerob", "Tröskel", "Maximal"]
ZONE_CHIPS = ["VILA", "ZON 1", "ZON 2", "ZON 3", "ZON 4", "ZON 5"]
ZONE_HYST = 1.0       # slag/min över/under gränsen innan skylten byter zon (inget fladder)
ZONE_STEP = 0.5       # sekunder mellan zonbyten/sifferbyten
CHIP_X, CHIP_Y = 32, 134   # skyltens övre vänstra hörn i bandet, under "slag/min"
CHIP_W, CHIP_H, CHIP_R = 62, 26, 7     # skyltens storlek och hörnradie
CHIP_FONT = 16                         # skylttextens storlek
NAME_X, NAME_FONT = CHIP_X + CHIP_W + 8, 17   # zonens namn till höger om skylten
# Kurvans ruta i bandet: samma som höjd och fart (terrain_video.py), så att kurvorna blir lika
# långa och står rakt under varandra när båda visas (man ser att pulsen stiger i backen).
GX, GY, GH, GPAD, G_RIGHT = 200, 40, 124, 10, 70


def hex_color(c) -> str:
    return "0x%02x%02x%02x" % tuple(c)


@dataclass
class PulseTrack:
    """Puls som ska visas i videon.

    offset: klocktid (Unix-sekunder) = headcam-tid + offset.
    graph_start/graph_end: vilken del av headcam-filmen kurvan visar (hela loppet), även när
    bara en provbit skapas. None = videons början/slut.
    """
    hr: HeartRate
    offset: float
    graph_start: Optional[float] = None
    graph_end: Optional[float] = None


@dataclass
class Band:
    inputs: List[str]      # extra ffmpeg-argument (-loop 1 -i bild …)
    chains: List[str]      # filterkedjor som skapar [pband], [phs] och [phb]
    files: List[str]       # temporära filer att ta bort efteråt
    cmd_file: str          # sendcmd-filen
    gx: int                # kurvans vänsterkant i videon
    gy: int                # kurvans överkant i videon
    gw: int
    gh: int
    heart: int             # hjärtats storlek (litet)
    heart_big: int
    x_expr: str            # hjärtats mittpunkt i x som funktion av t (videons tid)
    max_bpm: Optional[int]
    first_bpm: str
    zones: bool = False    # zonskylt och zonfärger (filen hade zoner)
    first_zone: Optional[int] = None   # None = ingen puls ännu, skylten göms


def _y_of(bpm: float, lo: float, hi: float, h: int, pad: int) -> float:
    return pad + (hi - bpm) / (hi - lo) * (h - 2 * pad)


def _draw_curve(ys: List[Optional[float]], w: int, h: int, line, fill, r: float,
                colors: Optional[List[int]] = None) -> bytes:
    """PPM-bild med en kurva (y per kolumn, None = inget värde) och fyllning under.
    colors: zon per kolumn; då får fyllningen zonens färg i stället för fill (som höjd och fart)."""
    img = bytearray(w * h * 3)
    line_b, fill_b = bytes(line), bytes(fill) if fill else None
    for c in range(w):
        y = ys[c]
        if y is None:
            continue
        if colors is not None:
            fill_b = bytes(ZONE_COLORS[colors[c]])
        nb = [v for v in ys[max(0, c - 1):c + 2] if v is not None]
        top = max(0, int(min(nb) - r))
        bot = min(h - 1, int(max(nb) + r))
        if fill_b is not None:
            for row in range(max(0, int(y)), h):
                i = (row * w + c) * 3
                img[i:i + 3] = fill_b
        for row in range(top, bot + 1):
            i = (row * w + c) * 3
            img[i:i + 3] = line_b
    return b"P6\n%d %d\n255\n" % (w, h) + bytes(img)


def _in_heart(x: float, y: float) -> bool:
    """Klassisk hjärtkurva, (x² + y² - 1)³ - x²y³ <= 0, med y uppåt."""
    a = x * x + y * y - 1
    return a * a * a - x * x * y * y * y <= 0


def _draw_heart(size: int) -> bytes:
    """PAM-bild (RGBA) av ett rött hjärta med vit kant i en svagt röd ring."""
    out = bytearray(size * size * 4)
    n = 3  # 3x3 delpunkter per pixel för mjuka kanter
    for py in range(size):
        for px in range(size):
            acc = [0.0, 0.0, 0.0, 0.0]
            for sy in range(n):
                for sx in range(n):
                    # -1..1 över bilden
                    u = ((px + (sx + 0.5) / n) / size) * 2 - 1
                    v = ((py + (sy + 0.5) / n) / size) * 2 - 1
                    hx, hy = u * 1.75, -(v * 1.75) + 0.15
                    if _in_heart(hx / 0.92 * 1.0, hy / 0.92) and not _in_heart(hx / 0.78, hy / 0.78):
                        c = (255, 255, 255, 1.0)       # vit kant
                    elif _in_heart(hx / 0.78, hy / 0.78):
                        c = (255, 60, 80, 1.0)         # hjärtat
                    elif u * u + v * v <= 1.0:
                        c = (255, 60, 80, 0.30)        # ring
                    else:
                        continue
                    acc[0] += c[0] * c[3]
                    acc[1] += c[1] * c[3]
                    acc[2] += c[2] * c[3]
                    acc[3] += c[3]
            a = acc[3] / (n * n)
            i = (py * size + px) * 4
            if acc[3] > 0:
                out[i:i + 4] = bytes((int(acc[0] / acc[3]), int(acc[1] / acc[3]),
                                      int(acc[2] / acc[3]), int(round(a * 255))))
    head = (b"P7\nWIDTH %d\nHEIGHT %d\nDEPTH 4\nMAXVAL 255\nTUPLTYPE RGB_ALPHA\nENDHDR\n"
            % (size, size))
    return head + bytes(out)


def _draw_chips(w: int, h: int, r: float) -> bytes:
    """PAM-bild (RGBA) med en skylt med rundade hörn per zon, uppifrån zon 0 till zon 5."""
    n = len(ZONE_COLORS)
    out = bytearray(w * h * n * 4)
    sub = 4
    for py in range(h):
        for px in range(w):
            hit = 0
            for sy in range(sub):
                for sx in range(sub):
                    x = px + (sx + 0.5) / sub
                    y = py + (sy + 0.5) / sub
                    dx = max(r - x, 0.0, x - (w - r))
                    dy = max(r - y, 0.0, y - (h - r))
                    if dx * dx + dy * dy <= r * r:
                        hit += 1
            if not hit:
                continue
            a = int(round(255 * hit / (sub * sub)))
            for z, c in enumerate(ZONE_COLORS):
                i = ((z * h + py) * w + px) * 4
                out[i:i + 4] = bytes((c[0], c[1], c[2], a))
    head = (b"P7\nWIDTH %d\nHEIGHT %d\nDEPTH 4\nMAXVAL 255\nTUPLTYPE RGB_ALPHA\nENDHDR\n"
            % (w, h * n))
    return head + bytes(out)


def zone_series(hr: HeartRate, offset: float, t0: float, n: int,
                step: float = ZONE_STEP) -> List[Optional[int]]:
    """Zonen vid headcam-tiderna t0, t0+step, … (n st), med fördröjning så att zonen byts
    först när pulsen är en bit över/under gränsen (inget fladder). None före första värdet.
    Både kurvans färg och skylten använder denna följd, så de byter samtidigt."""
    out: List[Optional[int]] = []
    zone: Optional[int] = None
    for i in range(n):
        v = hr.at(t0 + i * step + offset)
        if v is not None and hr.zones is not None:
            z = zone_of(v, hr.zones)
            if zone is None or (z > zone and v > hr.zones[z - 1] + ZONE_HYST) or \
                    (z < zone and v <= hr.zones[z] - ZONE_HYST):
                zone = z
        out.append(zone)
    return out


def _write(path: str, data: bytes) -> str:
    with open(path, "wb") as f:
        f.write(data)
    return path


def build_band(track: PulseTrack, tmpdir: str, k: int, box_w: int, H: int, start: float,
               duration: float, first_input: int, fps: str = "30") -> Band:
    """Rita bilderna och skriv kommandofilen. start/duration: videons del av headcam-filmen."""
    hr = track.hr
    g0 = start if track.graph_start is None else track.graph_start
    g1 = start + duration if track.graph_end is None else track.graph_end
    if g1 <= g0:
        g0, g1 = start, start + max(duration, 1.0)
    band_y = H - BAND_H * k
    zones = hr.zones is not None
    gx = GX * k
    gw = max(100 * k, box_w - gx - G_RIGHT * k)
    gw -= gw % 2
    gy = band_y + GY * k
    gh = GH * k
    pad = GPAD * k

    lo_hi = hr.window(g0 + track.offset, g1 + track.offset)
    lo, hi = (lo_hi if lo_hi[0] is not None else (min(hr.bpm), max(hr.bpm)))
    max_bpm = hi
    lo, hi = float(lo) - 4, float(hi) + 4
    if hi - lo < 40:
        mid = (hi + lo) / 2
        lo, hi = mid - 20, mid + 20

    # Zonföljden på ett rutnät med steget ZONE_STEP som börjar vid kurvans början (g0), så att
    # kurvans färg och skylten byter zon vid samma tid. Rutnätet börjar tidigare om videon
    # börjar före kurvan.
    step = ZONE_STEP
    a = g0 - math.ceil(max(0.0, g0 - start) / step) * step
    n_grid = int(math.ceil((max(g1, start + duration) - a) / step)) + 2
    zser = zone_series(hr, track.offset, a, n_grid, step) if zones else []

    def zone_at(t: float) -> Optional[int]:
        return zser[min(len(zser) - 1, max(0, int(math.floor((t - a) / step + 1e-9))))]

    # Kurvan, en y per kolumn (i dubbel storlek).
    W2, H2 = gw * SS, gh * SS
    ys: List[Optional[float]] = []
    cols: Optional[List[int]] = [] if zones else None
    for c in range(W2):
        t = g0 + (g1 - g0) * c / max(1, W2 - 1)
        v = hr.at(t + track.offset)
        ys.append(None if v is None else _y_of(v, lo, hi, H2, pad * SS))
        if cols is not None:
            z = zone_at(t)
            cols.append(z if z is not None else (0 if v is None else zone_of(v, hr.zones)))
    r = 1.6 * k * SS
    red = _write(os.path.join(tmpdir, "puls_rod.ppm"),
                 _draw_curve(ys, W2, H2, WHITE, RED, r * 0.7, cols))
    grey = _write(os.path.join(tmpdir, "puls_gra.ppm"),
                  _draw_curve(ys, W2, H2, GREY_LINE, GREY_FILL, r * 0.7))
    hs, hb = 44 * k, 56 * k
    h_small = _write(os.path.join(tmpdir, "hjarta.pam"), _draw_heart(hs))
    h_big = _write(os.path.join(tmpdir, "hjarta_stort.pam"), _draw_heart(hb))
    chips = None
    if zones:
        chips = _write(os.path.join(tmpdir, "zonskylt.pam"),
                       _draw_chips(CHIP_W * k, CHIP_H * k, CHIP_R * k))

    # Hjärtats x (mitt) som funktion av videons tid t. Samma uttryck flyttar gränsen röd/grå.
    span = g1 - g0
    rel = f"clip(({start - g0:.3f}+t)/{span:.3f},0,1)"
    cut = f"trunc({rel}*{gw})"
    x_expr = f"{gx}+{rel}*{gw}"

    # Kommandon: hjärtats höjd och siffran varje halv sekund (vid rutnätets tider),
    # stora hjärtat vid varje slag.
    lines: List[str] = []
    last_txt = None
    first_bpm = "–"
    zone: Optional[int] = None
    first_zone: Optional[int] = None
    taus = [0.0]
    j = int(math.floor((start - a) / step + 1e-9)) + 1
    while a + j * step - start < duration:
        taus.append(a + j * step - start)
        j += 1
    for i, tau in enumerate(taus):
        v = hr.at(start + tau + track.offset)
        if v is None:
            y = -1000
            txt = "–"
        else:
            y = int(gy + _y_of(v, lo, hi, gh, pad) - hs / 2)
            txt = str(int(round(v)))
        new_zone = zone_at(start + tau) if zones else None
        if i == 0:
            first_bpm = txt
            first_zone = new_zone
            zone = new_zone
            last_txt = txt
        cmd = f"overlay@phs y {y}"
        if txt != last_txt or new_zone != zone:
            cmd += f", drawtext@pbpm reinit text={txt}"
            if zones and new_zone is not None:
                cmd += f"\\:fontcolor={hex_color(ZONE_COLORS[new_zone])}"
            last_txt = txt
        if zones and new_zone != zone and new_zone is not None:
            col = hex_color(ZONE_COLORS[new_zone])
            cmd += (f", crop@pzc y {new_zone * CHIP_H * k}"
                    f", overlay@pzchip y {band_y + CHIP_Y * k}"
                    f", drawtext@pzon reinit text={zone_chip_text(new_zone)}"
                    f", drawtext@pzname reinit text={zone_name_text(new_zone)}\\:fontcolor={col}")
        zone = new_zone
        lines.append(f"{tau:.2f} {cmd};")
    # Slagen: räkna upp fasen (slag) med pulsen och lägg ett slag när den passerar ett heltal.
    phase, dt, tau = 0.0, 0.02, 0.0
    while tau < duration:
        v = hr.at(start + tau + track.offset)
        if v:
            phase += v / 60.0 * dt
            if phase >= 1.0:
                phase -= 1.0
                y = int(gy + _y_of(v, lo, hi, gh, pad) - hb / 2)
                lines.append(f"{tau:.3f} overlay@phb y {y};")
                lines.append(f"{tau + BEAT_SECONDS:.3f} overlay@phb y -1000;")
        tau += dt
    lines.sort(key=lambda s: float(s.split(" ", 1)[0]))
    cmd_file = os.path.join(tmpdir, "puls_kommandon.txt")
    with open(cmd_file, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    i_r, i_g, i_hs, i_hb = range(first_input, first_input + 4)
    # Varje bild läses och skalas EN gång och upprepas sedan av loop-filtret (billigt, samma
    # bildruta återanvänds). Med "-loop 1" lästes, avkodades och skalades bilderna om för
    # varje bildruta i videon, vilket kostade runt 10 % av renderingstiden.
    inputs = []
    for p in (red, grey, h_small, h_big) + ((chips,) if chips else ()):
        inputs += ["-i", p]
    rep = f"loop=loop=-1:size=1,setpts=N/({fps})/TB"
    chains = [
        f"[{i_r}:v]scale={gw}:{gh}:flags=area,format=rgba,{rep}[pr]",
        f"[{i_g}:v]scale={gw}:{gh}:flags=area,format=rgba,"
        f"pad={2 * gw}:{gh}:0:0:color=black@0,{rep}[pg]",
        f"[pg]crop={gw}:{gh}:x='{cut}':y=0[pgc]",
        f"[pr][pgc]overlay=x='{cut}':y=0:format=rgb[pband]",
        f"[{i_hs}:v]format=rgba,{rep}[phs]",
        f"[{i_hb}:v]format=rgba,{rep}[phb]",
    ]
    if chips:
        z0 = first_zone or 0
        chains.append(f"[{first_input + 4}:v]format=rgba,{rep},"
                      f"crop@pzc={CHIP_W * k}:{CHIP_H * k}:0:{z0 * CHIP_H * k}[pzc]")
    return Band(inputs=inputs, chains=chains, files=[red, grey, h_small, h_big, cmd_file] + ([chips] if chips else []),
                cmd_file=cmd_file, gx=gx, gy=gy, gw=gw, gh=gh, heart=hs, heart_big=hb,
                x_expr=x_expr, max_bpm=max_bpm, first_bpm=first_bpm, zones=zones,
                first_zone=first_zone)


def zone_chip_text(z: int) -> str:
    """Skylttexten med hårt mellanslag (U+00A0): ett vanligt mellanslag delar upp
    sendcmd-kommandot."""
    return ZONE_CHIPS[z].replace(" ", "\u00a0")


def zone_name_text(z: int) -> str:
    return ZONE_NAMES[z].replace(" ", "\u00a0")
