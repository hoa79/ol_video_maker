"""Användning: python gen_media.py <demomapp> forest livelox fit

Påhittade demofiler: skogsfilm (headcam), Livelox-liknande inspelning av den egna kartan och en .fit-fil."""
import json, math, os, random, subprocess, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from ol_video_maker import splits as S
from ol_video_maker.fitfile import write_fit

OUT = sys.argv[1]
D = OUT  # karta.png, bana.json och height.npy från gen_map.py
what = sys.argv[2:]
os.makedirs(OUT, exist_ok=True)

sp = S.parse(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "strecktider_paahittade.tsv"), encoding="utf-8").read())
ME = next(r for r in sp.runners if r.name == "Klara Vik")
pts = json.load(open(D + "/bana.json"))["pts"]
PXM = 1.25  # px per meter på kartan

# --- vägen löparen springer: en böjd linje per sträcka ---
rnd = random.Random(3)
legs = []
for a, b in zip(pts, pts[1:]):
    mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
    dx, dy = b[0] - a[0], b[1] - a[1]
    off = rnd.uniform(-0.18, 0.18)
    c = (mx - dy * off, my + dx * off)
    poly = [((1 - t) ** 2 * a[0] + 2 * (1 - t) * t * c[0] + t * t * b[0],
             (1 - t) ** 2 * a[1] + 2 * (1 - t) * t * c[1] + t * t * b[1]) for t in np.linspace(0, 1, 120)]
    cum = [0.0]
    for p, q in zip(poly, poly[1:]):
        cum.append(cum[-1] + math.dist(p, q))
    legs.append((poly, cum))
times = [0] + list(ME.splits)

def pos(t):
    """Löparens plats på kartan t sekunder efter start."""
    if t <= 0:
        return pts[0]
    if t >= times[-1]:
        return pts[-1]
    i = max(k for k in range(len(times) - 1) if times[k] <= t)
    poly, cum = legs[i]
    f = (t - times[i]) / (times[i + 1] - times[i])
    # lite ojämn fart inom sträckan
    f = f + 0.04 * math.sin(f * math.pi * 2)
    s = f * cum[-1]
    j = min(np.searchsorted(cum, s), len(cum) - 1)
    j = max(j, 1)
    p, q = poly[j - 1], poly[j]
    u = (s - cum[j - 1]) / max(1e-6, cum[j] - cum[j - 1])
    return (p[0] + (q[0] - p[0]) * u, p[1] + (q[1] - p[1]) * u)

FPS_HC = 30
HC_START = 150           # starten i headcam-filmen (s)
HC_LEN = 2160            # två filer à 18 min
LL_LEAD = 4
LL_LEN = LL_LEAD + times[-1] + 40


def forest():
    W, H = 1920, 1080
    N = int(os.environ.get('NF', 10 * FPS_HC))
    rr = random.Random(11)
    Z = 60.0  # skogens längd (m) som loopar
    trees = []
    for _ in range(170):
        x = rr.uniform(-28, 28)
        if abs(x) < 3.0:
            x += 3.0 * (1 if x >= 0 else -1)
        kind = rr.choices(["gran", "tall", "bjork"], [5, 3, 2])[0]
        trees.append((x, rr.uniform(0, Z), kind, rr.uniform(0.8, 1.3), rr.random()))
    horizon = 470
    sky = np.zeros((horizon, W, 3), np.uint8)
    for y in range(horizon):
        f = y / horizon
        sky[y] = (int(140 + 70 * f), int(185 + 45 * f), int(225 + 20 * f))
    # markens färgfläckar i världen
    spots = [(rr.uniform(-30, 30), rr.uniform(0, Z), rr.choice([(92, 120, 52), (120, 110, 60), (70, 105, 50), (140, 125, 70), (60, 90, 45)]))
             for _ in range(3000)]
    f_ = 900.0
    camh = 1.7
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                          "-r", str(FPS_HC), "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "26",
                          "-pix_fmt", "yuv420p", "-g", "60", OUT + "/loop.mp4"], stdin=subprocess.PIPE)
    for k in range(N):
        cz = Z * k / N  # kameran går framåt ett varv på 10 s (6 m/s känns som löpning)
        bob = 6 * math.sin(k / FPS_HC * 2 * math.pi * 2.7)
        sway = 10 * math.sin(k / FPS_HC * 2 * math.pi * 1.35)
        hz = horizon + bob
        img = Image.new("RGB", (W, H), (86, 110, 52))
        img.paste(Image.fromarray(sky), (0, int(hz) - horizon))
        d = ImageDraw.Draw(img)
        d.rectangle([0, hz, W, H], fill=(96, 116, 58))

        def proj(x, y, z):
            return (W / 2 + sway + f_ * x / z, hz + f_ * (camh - y) / z)
        # marken
        items = []
        for (x, z0, col) in spots:
            z = (z0 - cz) % Z + 0.5
            items.append((z, "spot", x, col))
        for (x, z0, kind, s, r) in trees:
            z = (z0 - cz) % Z + 0.5
            items.append((z, kind, x, (s, r)))
        items.sort(key=lambda it: -it[0])
        # stigen
        path = [proj(-0.6, 0, 40), proj(0.6, 0, 40), proj(1.0, 0, 0.9), proj(-1.0, 0, 0.9)]
        for z, kind, x, extra in items:
            if kind == "spot":
                if z > 40:
                    continue
                cx, cy = proj(x, 0, z)
                rx = f_ * 0.22 / z
                d.ellipse([cx - rx, cy - rx * 0.35, cx + rx, cy + rx * 0.35], fill=extra)
        d.polygon(path, fill=(150, 125, 85))
        for z, kind, x, extra in items:
            if kind == "spot":
                continue
            s, r = extra
            hgt = 15 * s
            bx, by = proj(x, 0, z)
            tx, ty = proj(x, hgt, z)
            w = f_ * (0.35 if kind == "tall" else 0.28) * s / z
            fog = min(1.0, z / 60)
            def mix(c):
                return tuple(int(c[i] * (1 - fog * 0.55) + (175, 200, 215)[i] * fog * 0.55) for i in range(3))
            if kind == "bjork":
                d.rectangle([bx - w / 2, ty, bx + w / 2, by], fill=mix((225, 225, 220)))
                for m in range(6):
                    yy = by - (by - ty) * (0.1 + 0.15 * m)
                    d.rectangle([bx - w / 2, yy, bx + w / 2, yy + max(1, w * 0.3)], fill=mix((40, 40, 40)))
                cr = f_ * 1.4 * s / z
                d.ellipse([bx - cr, ty - cr * 0.3, bx + cr, ty + cr * 1.2], fill=mix((120, 165, 70)))
            elif kind == "tall":
                d.rectangle([bx - w / 2, ty, bx + w / 2, by], fill=mix((150, 85, 50)))
                cr = f_ * 1.6 * s / z
                d.ellipse([bx - cr, ty - cr * 0.4, bx + cr, ty + cr * 0.6], fill=mix((45, 85, 45)))
            else:
                d.rectangle([bx - w / 2, ty, bx + w / 2, by], fill=mix((95, 65, 40)))
                bw = f_ * 2.4 * s / z
                bw = f_ * 1.5 * s / z
                for m in range(4):
                    top = ty + (by - ty) * 0.13 * m
                    bot = ty + (by - ty) * (0.2 + 0.15 * m)
                    d.polygon([(bx, top), (bx - bw * (0.35 + 0.15 * m), bot), (bx + bw * (0.35 + 0.15 * m), bot)], fill=mix((35, 80 + 6 * m, 45)))
        p.stdin.write(img.tobytes())
    p.stdin.close()
    p.wait()
    for i, name in ([] if os.environ.get("NF") else enumerate(["GS010042.MP4", "GS020042.MP4"])):
        n = HC_LEN // 2
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-stream_loop", "-1", "-i", OUT + "/loop.mp4",
                        "-f", "lavfi", "-i", "anoisesrc=color=brown:amplitude=0.05:sample_rate=48000",
                        "-t", str(n), "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "64k",
                        "-shortest", OUT + "/" + name], check=True)


def livelox():
    karta = Image.open(D + "/karta.png").convert("RGB")
    W, H = 800, 1000
    FPS = 5
    VW, VH = 1000, 1250
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                          "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "24",
                          "-pix_fmt", "yuv420p", "-r", "30", OUT + "/Inspelning 2026-11-15.mp4"], stdin=subprocess.PIPE)
    n = int(LL_LEN * FPS)
    cx, cy = pos(0)
    for k in range(n):
        t = k / FPS - LL_LEAD
        x, y = pos(t)
        # kartan följer löparen mjukt
        cx += (x - cx) * 0.08
        cy += (y - cy) * 0.08
        l = int(min(max(cx - VW / 2, 0), karta.width - VW))
        u = int(min(max(cy - VH / 2, 0), karta.height - VH))
        view = karta.crop((l, u, l + VW, u + VH)).resize((W, H), Image.BILINEAR)
        d = ImageDraw.Draw(view)
        sc = W / VW
        tail = [pos(t - s) for s in np.arange(0, 60, 2)] if t > 0 else []
        tail = [((a - l) * sc, (b - u) * sc) for a, b in tail]
        if len(tail) > 1:
            d.line(tail, fill=(230, 20, 20), width=5, joint="curve")
        px, py = (x - l) * sc, (y - u) * sc
        d.ellipse([px - 10, py - 10, px + 10, py + 10], fill=(230, 20, 20), outline=(255, 255, 255), width=3)
        p.stdin.write(view.tobytes())
    p.stdin.close()
    p.wait()


def fit():
    hmap = np.load(D + "/height.npy")
    import datetime
    T0 = int(datetime.datetime(2026, 11, 15, 9, 25, tzinfo=datetime.timezone.utc).timestamp())
    pre, post = 300, 150
    hr, ter = [], []
    rr = random.Random(5)
    pulse = 95.0
    for s in range(-pre, times[-1] + post):
        x, y = pos(s)
        alt = 40 + 1.2 * float(hmap[min(int(y / 10), hmap.shape[0] - 1), min(int(x / 10), hmap.shape[1] - 1)])
        if 0 <= s < times[-1]:
            x2, y2 = pos(s + 1)
            v = math.dist((x, y), (x2, y2)) / PXM
            target = 150 + 18 * min(1.0, s / 400) + 6 * math.sin(s / 170) + (8 if v < 2.4 else 0)
        elif s < 0:
            v = 1.3 if s < -60 else 2.2
            target = 105 if s < -60 else 125
        else:
            v = 0.8
            target = 110
        pulse += (target - pulse) * 0.03 + rr.uniform(-1, 1)
        hr.append((T0 + pre + s, int(pulse)))
        ter.append((alt, v + rr.uniform(-0.15, 0.15)))
    # Pulszonerna som klockan sparar (time_in_zone), påhittade gränser.
    write_fit(OUT + "/Morning_Run.fit", hr, ter, zone_bounds=[110, 128, 146, 160, 172, 190])
    json.dump({"T0": T0, "pre": pre, "race": times[-1], "hcStart": HC_START, "llStart": LL_LEAD}, open(OUT + "/fit_meta.json", "w"))


if "forest" in what:
    forest()
if "livelox" in what:
    livelox()
if "fit" in what:
    fit()
print("klart", what)
