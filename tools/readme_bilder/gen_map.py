"""Användning: python gen_map.py <demomapp> strecktider_paahittade.tsv

Ritar en påhittad orienteringskarta (ingen riktig terräng) och banan ur sträcktidernas sträcklängder."""
import json, math, os, random, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from ol_video_maker import splits as S

OUT = sys.argv[1]
W, H = 3000, 2600
rng = np.random.default_rng(7)
random.seed(7)

yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)

def field(n, smin, smax, amp):
    f = np.zeros((H, W), np.float32)
    for _ in range(n):
        cx, cy = rng.uniform(-200, W + 200), rng.uniform(-200, H + 200)
        sx, sy = rng.uniform(smin, smax), rng.uniform(smin, smax)
        a = rng.uniform(-amp, amp) if amp < 0 else rng.uniform(amp * 0.3, amp)
        th = rng.uniform(0, math.pi)
        dx, dy = xx - cx, yy - cy
        u = dx * math.cos(th) + dy * math.sin(th)
        v = -dx * math.sin(th) + dy * math.cos(th)
        f += a * np.exp(-(u * u / (2 * sx * sx) + v * v / (2 * sy * sy)))
    return f

height = field(38, 120, 420, 30) + field(60, 50, 140, 8) - field(10, 200, 400, 15)
height += 0.004 * xx
np.save(OUT + "/height.npy", height[::10, ::10])

img = Image.new("RGB", (W, H), (255, 255, 255))
px = np.array(img)

# öppen mark (gul) och grön skog
veg = field(50, 60, 200, 1.0)
open_ = field(14, 80, 220, 1.0)
yellow = open_ > 0.75
light_y = (open_ > 0.5) & ~yellow
green = (veg > 0.85) & ~yellow
green2 = (veg > 1.35) & ~yellow
px[light_y] = (255, 221, 154)
px[yellow] = (255, 196, 92)
px[green] = (197, 233, 181)
px[green2] = (139, 208, 125)

# sjö i en sänka
lake = ((xx - 520) / 330) ** 2 + ((yy - 2230) / 190) ** 2 < 1
lake |= ((xx - 760) / 260) ** 2 + ((yy - 2330) / 150) ** 2 < 1
px[lake] = (0, 190, 240)
img = Image.fromarray(px)

# höjdkurvor
step = 4.0
lvl = np.floor(height / step).astype(np.int32)
edge = np.zeros((H, W), bool)
edge[:, 1:] |= lvl[:, 1:] != lvl[:, :-1]
edge[1:, :] |= lvl[1:, :] != lvl[:-1, :]
idx_edge = np.zeros((H, W), bool)
l5 = np.floor(height / (step * 5)).astype(np.int32)
idx_edge[:, 1:] |= l5[:, 1:] != l5[:, :-1]
idx_edge[1:, :] |= l5[1:, :] != l5[:-1, :]
e = Image.fromarray((edge * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(3))
ei = Image.fromarray((idx_edge * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(5))
mask = np.maximum(np.array(e), np.array(ei))
mask[lake] = 0
m = Image.fromarray(mask).filter(ImageFilter.GaussianBlur(0.8))
brown = Image.new("RGB", (W, H), (190, 105, 40))
img = Image.composite(brown, img, m)
d = ImageDraw.Draw(img)

# sjöns strandlinje
lm = Image.fromarray((lake * 255).astype(np.uint8))
edge_l = np.array(lm.filter(ImageFilter.MaxFilter(7))) ^ np.array(lm)
img.paste((0, 0, 0), mask=Image.fromarray(edge_l))
d = ImageDraw.Draw(img)

# stigar (svart streckat) och en väg
def curve(pts, n=200):
    out = []
    for i in range(len(pts) - 1):
        (x0, y0), (x1, y1) = pts[i], pts[i + 1]
        for k in range(n):
            t = k / n
            out.append((x0 + (x1 - x0) * t + 30 * math.sin(t * 6 + i), y0 + (y1 - y0) * t + 30 * math.cos(t * 5 + i)))
    return out

def dashed(pts, width, dash, gap, col=(0, 0, 0)):
    acc, on = 0.0, True
    for a, b in zip(pts, pts[1:]):
        seg = math.dist(a, b)
        if on:
            d.line([a, b], fill=col, width=width)
        acc += seg
        if acc > (dash if on else gap):
            acc, on = 0.0, not on

road = curve([(0, 300), (900, 520), (1800, 380), (3000, 640)], 300)
d.line(road, fill=(0, 0, 0), width=14)
d.line(road, fill=(214, 140, 60), width=8)
dashed(curve([(1200, 2600), (1300, 1700), (1700, 1100), (1650, 450)]), 5, 28, 14)
dashed(curve([(2900, 2500), (2300, 1900), (2400, 1200), (3000, 900)]), 5, 28, 14)
dashed(curve([(0, 1300), (700, 1250), (1300, 1700)]), 4, 18, 12)

# stenar och gropar
for _ in range(260):
    x, y = random.uniform(0, W), random.uniform(0, H)
    if lake[int(min(y, H - 1)), int(min(x, W - 1))]:
        continue
    r = random.choice([5, 6, 7, 9])
    d.ellipse([x - r, y - r, x + r, y + r], fill=(0, 0, 0))
for _ in range(25):
    x, y = random.uniform(100, W - 100), random.uniform(100, H - 100)
    a = random.uniform(0, math.pi)
    d.line([(x - 40 * math.cos(a), y - 40 * math.sin(a)), (x + 40 * math.cos(a), y + 40 * math.sin(a))], fill=(0, 0, 0), width=7)

# --- banan ---
sp = S.parse(open(sys.argv[2], encoding="utf-8").read())
lengths = [float(str(l).split()[0]) if l else 300.0 for l in sp.lengths] if sp.lengths else []
print("legs", len(lengths), lengths)
scale = 0.5  # px per meter -> ytterligare skalning
n_legs = len(sp.runners[0].splits)
best = None
for seed in range(400):
    r = random.Random(seed)
    pts = [(1150.0, 1900.0)]
    ang = -math.pi / 2
    ok = True
    for i in range(n_legs):
        L = (lengths[i] if i < len(lengths) and lengths[i] else 200) * 1.25
        L = max(L, 160)
        for _try in range(40):
            a = ang + r.uniform(-1.6, 1.6)
            x = pts[-1][0] + L * math.cos(a)
            y = pts[-1][1] + L * math.sin(a)
            if 180 < x < W - 180 and 180 < y < H - 180 and not lake[int(y), int(x)] and \
                    all(math.dist((x, y), p) > 150 for p in pts[:-1]):
                break
        else:
            ok = False
            break
        ang = a
        pts.append((x, y))
    if ok:
        best = pts
        break
assert best, "ingen bana"
pts = best
PURPLE = (200, 50, 170)
R = 38
course = Image.new("RGBA", (W, H), (0, 0, 0, 0))
cd = ImageDraw.Draw(course)
for a, b in zip(pts, pts[1:]):
    dx, dy = b[0] - a[0], b[1] - a[1]
    L = math.hypot(dx, dy)
    ux, uy = dx / L, dy / L
    ra = 50 if a == pts[0] else R + 6
    rb = R + 6 if b != pts[-1] else R + 18
    cd.line([(a[0] + ux * ra, a[1] + uy * ra), (b[0] - ux * rb, b[1] - uy * rb)], fill=PURPLE + (235,), width=6)
# start-triangel
sx, sy = pts[0]
a0 = math.atan2(pts[1][1] - sy, pts[1][0] - sx)
tri = [(sx + 52 * math.cos(a0 + k * 2 * math.pi / 3), sy + 52 * math.sin(a0 + k * 2 * math.pi / 3)) for k in range(3)]
cd.polygon(tri, outline=PURPLE + (235,), width=6)
font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 54)
for i, (x, y) in enumerate(pts[1:-1], 1):
    cd.ellipse([x - R, y - R, x + R, y + R], outline=PURPLE + (235,), width=6)
    # siffran åt sidan som är fri
    prev, nxt = pts[i - 1], pts[i + 1]
    vx = -((prev[0] - x) / math.dist(prev, (x, y)) + (nxt[0] - x) / math.dist(nxt, (x, y)))
    vy = -((prev[1] - y) / math.dist(prev, (x, y)) + (nxt[1] - y) / math.dist(nxt, (x, y)))
    n = math.hypot(vx, vy) or 1
    cd.text((x + vx / n * 80, y + vy / n * 80), str(i), font=font, fill=PURPLE + (240,), anchor="mm")
fx, fy = pts[-1]
cd.ellipse([fx - 30, fy - 30, fx + 30, fy + 30], outline=PURPLE + (235,), width=6)
cd.ellipse([fx - 46, fy - 46, fx + 46, fy + 46], outline=PURPLE + (235,), width=6)
img = Image.alpha_composite(img.convert("RGBA"), course).convert("RGB")
img.save(OUT + "/karta.png")
json.dump({"pts": pts}, open(OUT + "/bana.json", "w"))
print("ok", pts)
