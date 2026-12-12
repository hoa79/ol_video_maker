"""Puls, placering, höjd och fart eller klocka som ett genomskinligt lager ovanpå videon (#29).

Fältet ritas med samma kod som det vanliga fältet under filmen, på en svart duk. Det svarta
görs sedan genomskinligt (colorkey), fältet skalas till rutan som användaren valt och läggs
ovanpå videon där användaren vill ha det. Samma kod används för Reels (#57), där rutan alltid
ligger nertill.

Rutan (Box) mäts i Full HD-pixlar (1920 x 1080) och skalas upp för 4K. Höjden bestämmer hur
stort allt blir; bredden bestämmer hur lång kurvan blir. Duken är alltid BAND_H hög och
src_w = w * BAND_H / h bred, och skalas sedan lika mycket åt båda hållen, så att text och
figurer aldrig blir hoptryckta.

Flera saker samtidigt (#67, skiss B): den första saken i ordningen ligger i fältet under
filmen (om den inte är flyttad), resten ligger som lager uppe i hörnen tills användaren
flyttar dem. band_layer anropas en gång per lager. Se placements.
"""

from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple

BAND_H = 180               # fältets höjd i den vanliga videon (Full HD-pixlar)
FULL_W, FULL_H = 1920, 1080
MIN_H, MAX_H = 90, 540     # rutans höjd (halva till tre gånger det vanliga fältet)
MIN_SRC_W = 480            # smalare duk än så får inte plats med siffran och en kurva
MAX_SRC_W = FULL_W
KEY = (0.06, 0.12)         # colorkey mot svart: bakgrunden blir genomskinlig, mörka fält halvt
SHADOW = 0.6               # mjuk mörk skugga bakom text och kurvor (läsbart mot ljus himmel)
KINDS = ("pulse", "placing", "terrain", "clock")


def _even(x: float) -> int:
    return max(2, int(round(x / 2.0)) * 2)


@dataclass(frozen=True)
class Box:
    """Var lagret ligger och hur stort det är, i Full HD-pixlar."""
    x: int
    y: int
    w: int
    h: int

    def clamped(self) -> "Box":
        """Samma ruta, fast inom bilden och med en bredd som går att rita."""
        h = max(MIN_H, min(MAX_H, int(round(self.h))))
        w = int(round(self.w))
        w = max(int(MIN_SRC_W * h / BAND_H), min(int(MAX_SRC_W * h / BAND_H), w, FULL_W))
        h = min(h, int(w * BAND_H / MIN_SRC_W))   # en mycket smal ruta blir lägre i stället
        x = max(0, min(FULL_W - w, int(round(self.x))))
        y = max(0, min(FULL_H - h, int(round(self.y))))
        return Box(x, y, w, h)

    @property
    def src_w(self) -> int:
        """Dukens bredd (vid höjden BAND_H)."""
        return _even(min(MAX_SRC_W, max(MIN_SRC_W, self.w * BAND_H / self.h)))

    def to_dict(self) -> dict:
        return {"x": self.x, "y": self.y, "w": self.w, "h": self.h}

    @staticmethod
    def from_dict(d: Any) -> Optional["Box"]:
        try:
            return Box(int(round(float(d["x"]))), int(round(float(d["y"]))),
                       int(round(float(d["w"]))), int(round(float(d["h"])))).clamped()
        except (KeyError, TypeError, ValueError):
            return None


def default_box(livelox_width: int) -> Box:
    """Där fältet ligger i dag: under filmen, lika brett som headcam-kolumnen."""
    return Box(0, FULL_H - BAND_H, FULL_W - livelox_width, BAND_H)


def active_kinds(job: Any) -> List[str]:
    """De saker som är valda i jobbet, i användarens ordning (job.order) och sedan resten."""
    order = [k for k in (getattr(job, "order", None) or ()) if k in KINDS]
    order += [k for k in KINDS if k not in order]
    return [k for k in order if getattr(job, k, None) is not None]


def active_kind(job: Any) -> Optional[str]:
    """Den första valda saken (den som ligger under filmen om den inte är flyttad)."""
    kinds = active_kinds(job)
    return kinds[0] if kinds else None


CORNER_MARGIN = 24
CORNER_TOP = 15            # ovanför filmen finns 180 px svart när fältet ligger under den
CORNER_H = 150
CORNER_GAP = 15


def corner_box(kind: str, index: int, livelox_width: int) -> Box:
    """Där saken nummer index (1, 2, 3 …) i ordningen ligger tills användaren flyttar den:
    1 uppe till vänster, 2 uppe till höger, 3 och 4 en rad längre ner (skiss B, #67)."""
    h = CORNER_H
    w = int(MIN_SRC_W * h / BAND_H) if kind == "clock" else int(744 * h / BAND_H)
    hc_w = FULL_W - livelox_width
    row, right = divmod(max(0, index - 1), 2)
    x = hc_w - w - CORNER_MARGIN if right else CORNER_MARGIN
    y = CORNER_TOP + row * (h + CORNER_GAP)
    return Box(x, y, w, h).clamped()


def placements(kinds: Sequence[str], boxes: Dict[str, Box],
               livelox_width: int) -> Dict[str, Optional[Box]]:
    """Var varje vald sak ligger: None = i fältet under filmen (bara den första, och bara om
    den inte är flyttad), annars rutan (flyttad, eller förvald uppe i ett hörn)."""
    out: Dict[str, Optional[Box]] = {}
    for i, kind in enumerate(kinds):
        if kind in boxes:
            out[kind] = boxes[kind]
        elif i == 0:
            out[kind] = None
        else:
            out[kind] = corner_box(kind, i, livelox_width)
    return out


def band_layer(job: Any, kind: str, k: int, src_w: int, out_w: int, out_h: int,
               start: float, length: float, fps: Any,
               fonts: Tuple[Optional[str], Optional[str]], cmd: List[str],
               tmpdir: Optional[str], escape, label: str = "band",
               shadow: bool = False) -> Tuple[List[str], List[str]]:
    """Lägger till inputs i cmd och returnerar (filterkedjor, tillfälliga mappar). Kedjorna
    skapar [label]: fältet för kind ("pulse", "placing", "terrain" eller "clock") med
    genomskinlig bakgrund, out_w x out_h pixlar. k: skalan som fältet ritas i (1 = Full HD)."""
    temp: List[str] = []
    if tmpdir is None:
        tmpdir = tempfile.mkdtemp(prefix="olvm_lager_")
        temp.append(tmpdir)
    os.makedirs(tmpdir, exist_ok=True)
    font, bold_font = fonts
    bw, bh = src_w * k, BAND_H * k
    # Duken: placeringen ritas med ASS-undertexter i Full HD-koordinater och beskärs sedan;
    # de andra ritas direkt i ett fält som är BAND_H högt.
    cw, ch = (FULL_W * k, FULL_H * k) if kind == "placing" else (bw, bh)
    i_canvas = cmd.count("-i")
    canvas_at = len(cmd)
    cmd += ["-f", "lavfi", "-t", f"{length:.3f}", "-i", f"color=c=black:s={cw}x{ch}:r={fps}"]
    first = cmd.count("-i")
    chains: List[str] = []
    if kind == "pulse":
        from .core import pulse_overlays
        from .pulse_video import build_band
        b = build_band(job.pulse, tmpdir, k, bw, ch, start, length, first, fps=fps)
        ov = pulse_overlays(b, k, ch, font, bold_font)
    elif kind == "placing":
        from .placing_video import build_band as build_placing
        b = build_placing(job.placing, tmpdir, k, src_w, start, length, first,
                          (font, bold_font), escape)
        ov = b.overlays
        # Placeringen ändras bara några gånger per sekund: rita duken, beskärningen och
        # skuggan i den farten i stället för i videons (#64). overlay upprepar bilden.
        cmd[canvas_at + 5] = f"color=c=black:s={cw}x{ch}:r={b.fps}"
    elif kind == "terrain":
        from .terrain_video import build_band as build_terrain
        b = build_terrain(job.terrain, tmpdir, k, bw, ch, start, length, first,
                          (font, bold_font), escape, fps=fps)
        ov = b.overlays
    elif kind == "clock":
        from .clock_video import build_clock
        b = build_clock(job.clock, tmpdir, k, start, length, first, (font, bold_font),
                        escape, fps=fps, box_w=src_w, out_h=BAND_H)
        ov = b.overlays
    else:
        raise ValueError(kind)
    cmd += b.inputs
    chains += b.chains
    sim, blend = KEY
    chain = f"[{i_canvas}:v]format=yuv420p{ov}"
    if ch != bh:
        chain += f",crop={bw}:{bh}:0:{ch - bh}"
    if (out_w, out_h) != (bw, bh):
        chain += f",scale={out_w}:{out_h}:flags=bicubic"
    chain += f",format=rgb24,colorkey=color=0x000000:similarity={sim}:blend={blend}"
    if shadow:
        # En suddig, mörk kopia av allt som syns läggs under fältet, så att vit text och
        # kurvor går att läsa även mot ljus himmel eller snö.
        # Skuggan räknas i en fjärdedels storlek (suddig ändå) och förstoras sedan: mycket
        # snabbare än att sudda i full storlek (#64).
        sw, sh = _even(out_w / 4), _even(out_h / 4)
        r = max(1, round(out_h / 120))
        chain += (f",format=rgba,split[{label}_f][{label}_s];"
                  f"[{label}_s]scale={sw}:{sh}:flags=area,"
                  f"colorchannelmixer=rr=0:rg=0:rb=0:gr=0:gg=0:gb=0:br=0:bg=0:bb=0"
                  f":aa={SHADOW},boxblur=luma_radius={r}:luma_power=1,"
                  f"scale={out_w}:{out_h}:flags=bilinear[{label}_s2];"
                  f"[{label}_s2][{label}_f]overlay=format=auto")
    # Färgformatet som videon har, en gång per bild i fältet i stället för i varje bildruta
    # när fältet läggs på videon (#64).
    chains.append(chain + f",format=yuva420p[{label}]")
    return chains, temp


def overlay_xy(box: Box, k: int) -> Tuple[int, int, int, int]:
    """(x, y, bredd, höjd) i videons pixlar."""
    return box.x * k, box.y * k, _even(box.w * k), _even(box.h * k)


__all__: Sequence[str] = ("Box", "BAND_H", "KINDS", "active_kind", "active_kinds", "band_layer",
                          "corner_box", "default_box", "overlay_xy", "placements")
