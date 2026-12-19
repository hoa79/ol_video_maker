"""Delar av loppet (#83): en Full HD- eller 4K-video av bara de delar man valt.

Användaren markerar var varje del börjar och slutar i headcam-filmen (Avancerade val i steg 5).
Varje del skapas för sig med samma inställningar som hela videon (Livelox, puls, placering,
klocka och så vidare räknas från rätt ställe i loppet) och delarna fogas sedan ihop utan att
kodas om. Det är samma sätt som i den korta videon (short_video.py).
"""

from __future__ import annotations

import dataclasses
import os
import shutil
import tempfile
from typing import Callable, List, Optional, Sequence, Tuple

from .core import (Job, Plan, ProgressCallback, VideoMakerError, _remove, _run_plan,
                   ensure_mp4, explain_ffmpeg_error, render)
from .short_video import _concat_line, build_join_cmd

MIN_PART = 2.0      # en del kortare än så sparas inte
MAX_PARTS = 30
Part = Tuple[float, float]  # (start, slut) i headcam-filmen, sekunder


def normalize(parts: Sequence[Part], duration: float) -> List[Part]:
    """Inom filmen, sorterade, överlappande delar ihopslagna, för korta borttagna."""
    items = sorted((max(0.0, min(a, b)), min(duration, max(a, b))) for a, b in parts)
    out: List[Part] = []
    for a, b in items:
        if b - a < 1e-6:
            continue
        if out and a <= out[-1][1] + 0.05:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return [p for p in out if p[1] - p[0] >= MIN_PART - 1e-6]


def total(parts: Sequence[Part]) -> float:
    return sum(b - a for a, b in parts)


def render_parts(job: Job, parts: Sequence[Part], progress: Optional[ProgressCallback] = None,
                 log: Optional[Callable[[str], None]] = None,
                 cancel_flag: Optional[Callable[[], bool]] = None,
                 on_process: Optional[Callable] = None) -> str:
    """Skapa en video av delarna. Returnerar sökvägen till filen."""
    parts = list(parts)
    if not parts:
        raise VideoMakerError("Välj minst en del av loppet.")
    job.output_file = ensure_mp4(job.output_file)
    whole = max(0.1, total(parts))
    if len(parts) == 1:
        return render(dataclasses.replace(job, start_time=parts[0][0], end_time=parts[0][1],
                                          lead_in=0.0),
                      progress=progress, log=log, cancel_flag=cancel_flag, on_process=on_process)
    tmp = tempfile.mkdtemp(prefix="olvm_delar_")
    try:
        files: List[str] = []
        done = 0.0
        for i, (a, b) in enumerate(parts):
            f = os.path.join(tmp, f"del_{i + 1:02d}.mp4")
            lo, hi = done / whole, (done + b - a) / whole
            cb = None
            if progress:
                # 97 % till delarna, resten till ihopfogningen.
                cb = (lambda p, lo=lo, hi=hi: progress(0.97 * (lo + (hi - lo) * p)))
            sub = dataclasses.replace(job, start_time=a, end_time=b, lead_in=0.0, output_file=f)
            render(sub, progress=cb, log=log, cancel_flag=cancel_flag, on_process=on_process)
            files.append(f)
            done += b - a
        list_file = os.path.join(tmp, "delar.txt")
        with open(list_file, "w", encoding="utf-8") as fh:
            fh.writelines(_concat_line(p) for p in files)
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
