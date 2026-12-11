"""YouTube-kapitel: en rad per kontroll till videons beskrivning på YouTube.

Kapitlet börjar några sekunder innan du når kontrollen, så att man ser när du kommer fram.
Tiderna kommer från dina inklistrade sträcktider (samma som placeringen och klockan), via
splits.race_time: filmens tid mellan starten (steg 2) och målgången (steg 3) motsvarar din
sluttid i sträcktiderna.

YouTube gör bara kapitel av texten om
1. det första kapitlet börjar på 0:00,
2. det finns minst tre kapitel och
3. varje kapitel är minst 10 sekunder långt.
Kapitel som blir för korta slås ihop med kapitlet före ("Kontroll 3 och 4").
Allt görs här med Pythons standardbibliotek; inget skickas någonstans.
"""

from __future__ import annotations

import math
import os
from dataclasses import dataclass, field
from typing import List, Optional, Sequence

BEFORE = 5.0        # kapitlet börjar så många sekunder före kontrollen
MIN_LENGTH = 10     # YouTube: varje kapitel minst 10 s
MIN_COUNT = 3       # YouTube: minst tre kapitel
# Marginal för det sista kapitlet: den färdiga filen kan bli några bildrutor kortare än
# beräknat, och blir ett kapitel under 10 s struntar YouTube i alla kapitel.
LAST_MARGIN = 1


@dataclass
class Chapter:
    start: int                                  # hela sekunder från videons början
    labels: List[str] = field(default_factory=list)  # "Start", "1", "2" … "Mål"

    @property
    def title(self) -> str:
        return chapter_title(self.labels)


def chapter_title(labels: Sequence[str]) -> str:
    """["Start"] -> "Start", ["3"] -> "Kontroll 3", ["3", "4"] -> "Kontroll 3 och 4",
    ["3", "4", "5"] -> "Kontroll 3–5", ["12", "Mål"] -> "Kontroll 12 och mål"."""
    words = [x for x in labels if x in ("Start", "Mål")]
    nums = [x for x in labels if x not in ("Start", "Mål")]
    parts: List[str] = []
    if "Start" in words:
        parts.append("Start")
    if len(nums) == 1:
        parts.append(f"kontroll {nums[0]}" if parts else f"Kontroll {nums[0]}")
    elif len(nums) == 2 and not words:
        parts.append(f"Kontroll {nums[0]} och {nums[1]}")
    elif nums:
        parts.append(("kontroll" if parts else "Kontroll") + f" {nums[0]}–{nums[-1]}")
    if "Mål" in words:
        parts.append("mål" if parts else "Mål")
    if len(parts) <= 2:
        return " och ".join(parts)
    return ", ".join(parts[:-1]) + " och " + parts[-1]


def stamp(seconds: int, long: bool = False) -> str:
    """0 -> "0:00", 754 -> "12:34", 3754 -> "1:02:34". long = timmar med (videon >= 1 h)."""
    h, rest = divmod(max(0, int(seconds)), 3600)
    m, s = divmod(rest, 60)
    return f"{h}:{m:02d}:{s:02d}" if long or h else f"{m}:{s:02d}"


def make(punches: Sequence[Optional[float]], race_start: float, race_end: Optional[float],
         finish: Optional[float], video_start: float, video_length: float,
         before: float = BEFORE) -> List[Chapter]:
    """Kapitlen för hela videon.

    punches: din tid totalt (sekunder från start enligt sträcktiderna) vid varje kontroll,
    sista = målet; None där tiden saknas (sådana kontroller hoppas över).
    race_start/race_end: starten och målgången i headcam-filmen (steg 2 och 3).
    finish: din sluttid i sträcktiderna. video_start: där videon börjar i headcam-filmen.
    video_length: videons längd i sekunder.
    Ger en tom lista om det inte blir minst tre kapitel som YouTube godtar.
    """
    if video_length < MIN_LENGTH * MIN_COUNT:
        return []
    scale = 1.0
    if race_end is not None and finish and race_end > race_start:
        scale = (race_end - race_start) / finish     # filmsekunder per loppsekund
    end = int(math.floor(video_length))
    chapters = [Chapter(0, ["Start"])]
    n = len(punches)
    for k, t in enumerate(punches):
        if t is None:
            continue
        at = race_start + t * scale - before - video_start
        sec = int(math.floor(at))
        label = "Mål" if k == n - 1 else str(k + 1)
        if k == n - 1:
            # Videon slutar bara 5 s efter målgången: börja mål-kapitlet lite tidigare så
            # att det räcker till minst 10 s med marginal.
            sec = min(sec, end - MIN_LENGTH - LAST_MARGIN)
        last = chapters[-1]
        if sec <= last.start or sec - last.start < MIN_LENGTH or sec >= end:
            last.labels.append(label)        # för nära förra kapitlet: slå ihop
        else:
            chapters.append(Chapter(sec, [label]))
    # Det sista kapitlet räcker till videons slut; är det för kort slås det ihop bakåt.
    while len(chapters) > 1 and end - chapters[-1].start < MIN_LENGTH + LAST_MARGIN:
        tail = chapters.pop()
        chapters[-1].labels.extend(tail.labels)
    return chapters if len(chapters) >= MIN_COUNT else []


def text(chapters: Sequence[Chapter], credit: Optional[str] = None) -> str:
    """Texten att klistra in i beskrivningen på YouTube."""
    if not chapters:
        return ""
    long = chapters[-1].start >= 3600
    lines = [f"{stamp(c.start, long)} {c.title}" for c in chapters]
    if credit:
        lines += ["", credit]
    return "\n".join(lines) + "\n"


def chapters_path(video: str) -> str:
    """OL-video.mp4 -> OL-video_kapitel.txt (bredvid videon)."""
    base, _ = os.path.splitext(video)
    return base + "_kapitel.txt"
