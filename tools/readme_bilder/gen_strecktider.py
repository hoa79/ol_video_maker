"""Skriver helt påhittade sträcktider i samma tabellformat som Livelox (för README-bilderna).

Banan, sträcklängderna, tiderna och namnen räknas fram här med ett fast slumpfrö.
Användning: python gen_strecktider.py <fil.tsv>
"""
import random
import sys

rnd = random.Random(2026)
CODES = ["41", "47", "52", "58", "63", "66", "71", "74", "80", "85", "92"]
LENGTHS = [420, 610, 260, 380, 540, 300, 700, 230, 450, 330, 160, 120]  # sista = till mål
NAMES = [("Saga Ek", "OK Granen"), ("Nils Bark", "IK Stenen"), ("Ella Myr", "OK Granen"),
         ("Hugo Ås", "SK Bäcken"), ("Klara Vik", "SK Bäcken"), ("Alma Ljung", "OK Lyktan"),
         ("Viggo Rot", "IK Stenen"), ("Stina Kärr", "OK Granen"), ("Lukas Sten", "OK Lyktan"),
         ("Freja Hed", "SK Bäcken"), ("Arne Tjärn", "IK Stenen"), ("Wilma Mo", "OK Lyktan"),
         ("Olle Kulle", "OK Granen"), ("Tyra Sly", "SK Bäcken"), ("Melker Lid", "IK Stenen")]


def mmss(s):
    s = int(round(s))
    h, m, sec = s // 3600, s % 3600 // 60, s % 60
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"


runners = []
for i, (name, club) in enumerate(NAMES):
    pace = rnd.uniform(5.6, 8.6)  # min/km
    legs = []
    for L in LENGTHS:
        t = L / 1000 * pace * 60 * rnd.uniform(0.9, 1.12)
        if rnd.random() < 0.12:
            t += rnd.uniform(40, 200)  # bom
        legs.append(round(t))
    runners.append({"name": name, "club": club, "legs": legs, "status": "ok"})
# Klara Vik (du i bilderna): stark start, en bom på sträcka 7
me = next(r for r in runners if r["name"] == "Klara Vik")
me["legs"] = [round(L / 1000 * 6.3 * 60) for L in LENGTHS]
me["legs"][6] += 95
runners[-2]["status"] = "mp"
runners[-1]["status"] = "dns"

ok = [r for r in runners if r["status"] == "ok"]
for r in ok:
    r["total"] = sum(r["legs"])
ok.sort(key=lambda r: r["total"])
n = len(LENGTHS)
for k in range(n):  # placering på sträckan och efter kontrollen
    for key, val in (("lp", lambda r: r["legs"][k]), ("cp", lambda r: sum(r["legs"][:k + 1]))):
        order = sorted(ok, key=val)
        for r in ok:
            r.setdefault(key, [0] * n)[k] = 1 + sum(1 for o in order if val(o) < val(r))

rows = []
head = ["Pl", "Name", "Time", "Time behind"]
for c in CODES:
    head += [c, ""]
head += ["", ""]
rows.append(head)
sub = ["", "Club", "", ""]
for L in LENGTHS:
    sub += [f"{L} m", ""]
rows.append(sub)
best = ok[0]["total"]
for pl, r in enumerate(ok, 1):
    beh = "-" + mmss(ok[1]["total"] - best) if pl == 1 else "+" + mmss(r["total"] - best)
    a = [str(pl), r["name"], mmss(r["total"]), beh.replace("-", "−")]
    b = ["", r["club"], "", ""]
    cum = 0
    for k, t in enumerate(r["legs"]):
        cum += t
        a += [mmss(t), f"({r['lp'][k]})"]
        b += [mmss(cum), f"({r['cp'][k]})"]
    rows += [a, b]
for r in runners:
    if r["status"] == "ok":
        continue
    a = [" ", r["name"], r["status"], ""]
    b = ["", r["club"], "", ""]
    cum = 0
    for k, t in enumerate(r["legs"]):
        cum += t
        if r["status"] == "mp" and k in (4, 5):
            a += ["", " "]
            b += ["", " "]
        elif r["status"] == "mp":
            a += [mmss(t), "(-)"]
            b += [mmss(cum), " "]
        else:
            a += ["", " "]
            b += ["", " "]
    rows += [a, b]
with open(sys.argv[1], "w", encoding="utf-8", newline="") as f:
    for row in rows:
        f.write("\t".join(row) + "\t\r\n")
