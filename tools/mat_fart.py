"""Mät hur snabbt videon skapas (för utvecklare, issue #64).

    python mat_fart.py --repo MAPP HEADCAM1 [HEADCAM2] --livelox LL.mp4
                       [--livelox-fart 4] [--start 600] [--sekunder 60] [--skala 1|2]
                       [--band ingen|placering] [--kodare-snabb] [--namn TEXT]

--repo pekar på den version av programmet som ska mätas (t.ex. en utcheckning av main
och en av den nya grenen), så att före och efter mäts med samma filer.
Miljövariabler som vanligt: OLVM_NO_HW=1 (bara processorn), OLVM_NO_GPU_SCALE=1 (ingen
skalning i grafikkortet).

Skriver en rad JSON: kodare/avkodning/skalning, hastighet (sekunder video per sekund)
under körningen och totalt inklusive start, och tiden i sekunder.
"""
import argparse
import json
import os
import sys
import tempfile
import time

p = argparse.ArgumentParser()
p.add_argument("headcam", nargs="+")
p.add_argument("--repo", required=True)
p.add_argument("--livelox", required=True)
p.add_argument("--livelox-fart", type=float, default=1.0)
p.add_argument("--start", type=float, default=600.0)
p.add_argument("--sekunder", type=float, default=60.0)
p.add_argument("--skala", type=int, default=1, choices=[1, 2])
p.add_argument("--band", default="ingen", choices=["ingen", "placering"])
p.add_argument("--flyttad", action="store_true",
               help="placeringen flyttad upp till vänster (lager över filmen, #29)")
p.add_argument("--fps30", action="store_true", help="4K med halva bildfrekvensen")
p.add_argument("--kodare-snabb", action="store_true",
               help="grafikkortets snabbaste kodarinställning (AMF speed, NVENC p3, QSV veryfast)")
p.add_argument("--namn", default="")
a = p.parse_args()
sys.path.insert(0, os.path.abspath(a.repo))
from ol_video_maker import core  # noqa: E402

if a.kodare_snabb:
    _ea = core.encoder_args

    def encoder_args(enc, scale=1):
        args = list(_ea(enc, scale))
        for flag, fast in (("-quality", "speed"), ("-preset", None)):
            if flag in args:
                i = args.index(flag) + 1
                if flag == "-preset":
                    fast = {"h264_nvenc": "p3", "h264_qsv": "veryfast"}.get(enc, args[i])
                args[i] = fast
        return args
    core.encoder_args = encoder_args

extra = {}
if a.band == "placering":
    from ol_video_maker import splits as S
    from ol_video_maker.placing_video import PlacingTrack
    # Helt påhittade sträcktider, framräknade av tools/readme_bilder/gen_strecktider.py.
    tsv = os.path.join(a.repo, "tools", "readme_bilder", "strecktider_paahittade.tsv")
    with open(tsv, encoding="utf-8") as f:
        sp = S.parse(f.read())
    extra["placing"] = PlacingTrack(sp, [0, 1, 2, 4], me=3, consent=True,
                                    race_start=a.start - 900)

kw = {}
if "livelox_speed" in core.Job.__dataclass_fields__:
    kw["livelox_speed"] = a.livelox_fart

out = os.path.join(tempfile.gettempdir(), "olvm_mat_fart.mp4")
job = core.Job(list(a.headcam), a.livelox, out, headcam_sync=a.start, livelox_sync=0,
               lead_in=0, end_time=a.start + a.sekunder, scale=a.skala, **extra, **kw)
if a.flyttad and hasattr(job, "boxes"):
    from ol_video_maker.layers import Box
    job.boxes = {"placing": Box(40, 40, 960, 180)}
if a.fps30:
    job.fps = core.half_fps(core.probe(a.headcam[0]).fps)
logs, marks = [], []
t = time.monotonic()
core.render(job, log=logs.append, progress=lambda q: marks.append((time.monotonic(), q)))
tot = time.monotonic() - t
os.remove(out)
mv = [m for m in marks if 0 < m[1] < 1]
tiondelar, last = [], mv[0] if mv else None
for m in mv[1:]:
    if m[1] - last[1] >= 0.1:
        tiondelar.append(round((m[1] - last[1]) * a.sekunder / (m[0] - last[0]), 2))
        last = m
steady = ((mv[-1][1] - mv[0][1]) * a.sekunder / (mv[-1][0] - mv[0][0])) if len(mv) >= 2 else 0
print(json.dumps({
    "namn": a.namn, "skala": a.skala, "livelox_fart": a.livelox_fart, "band": a.band,
    "kodare_snabb": a.kodare_snabb,
    "kodare": next((l for l in logs if l.startswith("Kodare")), ""),
    "omforsok": [l for l in logs if l.startswith("Grafikkortet klarade")],
    "fart_under": round(steady, 2), "fart_totalt": round(a.sekunder / tot, 2),
    "tid_s": round(tot, 1), "fart_per_tiondel": tiondelar,
}, ensure_ascii=False), flush=True)
