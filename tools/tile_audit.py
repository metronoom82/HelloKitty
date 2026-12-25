#!/usr/bin/env python3
"""tile_audit.py — meet de geometrie van elke game-ready tegel.

De eerste versie markeerde 75/424 tegels, maar een deel daarvan was onterecht:

  * projectielen/voorwerpen (manifest-mode "obj") *moeten* klein zijn;
  * een liggende kat is kort maar breed — die meet je op breedte, niet op hoogte.

Deel dus drie klassen:
  char-upright  → eis hoogte >= 44 px
  char-prone    → eis breedte >= 44 px
  object        → geen maat-eis, wel contourvulling

  python3 tools/tile_audit.py
  python3 tools/tile_audit.py --vergelijk /tmp/ready_voor
"""
import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from sprite_measure import read_png   # noqa: E402

KAR = os.path.join(ROOT, "extracted/assets/battle/hk_ready")
MAN = os.path.join(ROOT, "inventory/sheet_manifest.json")

MIN_LICHAM = 44      # staand: bbox-hoogte
MIN_BREED = 44       # liggend: bbox-breedte
MIN_CONTOUR = 0.34   # ingekleurd deel van de bbox (dunne silhoueten mogen)


def maten(path):
    w, h, r = read_png(path)
    xs, ys, opq = [], [], 0
    for i in range(w * h):
        if r[i * 4 + 3] > 16:
            opq += 1
            xs.append(i % w)
            ys.append(i // w)
    if not xs:
        return None
    bh, bw = max(ys) - min(ys) + 1, max(xs) - min(xs) + 1
    return dict(canvas=(w, h), h=bh, b=bw, vul=opq / (w * h),
                contour=opq / float(bw * bh), voet=h - max(ys) - 1, top=min(ys))


def voorwerp_prefixen():
    if not os.path.exists(MAN):
        return set()
    return {e["prefix"] for e in json.load(open(MAN)) if e.get("mode") == "obj"}


def klasse(m, obj_pref, pref):
    if pref in obj_pref:
        return "object"
    return "char-prone" if m["b"] > m["h"] * 1.1 else "char-upright"


def main():
    vergelijk = sys.argv[sys.argv.index("--vergelijk") + 1] if "--vergelijk" in sys.argv else None
    obj = voorwerp_prefixen()
    tiles = {}
    for pad in sorted(glob.glob(os.path.join(KAR, "*_ready.png"))):
        naam = os.path.basename(pad).replace("_ready.png", "")
        m = maten(pad)
        if m:
            tiles[naam] = (naam.rsplit("_", 1)[0], m)

    telling = {"char-upright": 0, "char-prone": 0, "object": 0}
    tekort = []
    for naam, (pref, m) in tiles.items():
        k = klasse(m, obj, pref)
        telling[k] += 1
        fout = []
        if k == "char-upright" and m["h"] < MIN_LICHAM:
            fout.append("hoogte %d < %d" % (m["h"], MIN_LICHAM))
        if k == "char-prone" and m["b"] < MIN_BREED:
            fout.append("breedte %d < %d" % (m["b"], MIN_BREED))
        if k != "object" and m["contour"] < MIN_CONTOUR:
            fout.append("contour %.2f" % m["contour"])
        if fout:
            tekort.append((naam, k, m, fout))

    print("tegels: %d   (staand %d · liggend %d · voorwerp %d, vrijgewaard: %s)"
          % (len(tiles), telling["char-upright"], telling["char-prone"], telling["object"],
             ", ".join(sorted(obj)) or "geen"))
    for k in ("char-upright", "char-prone"):
        ws = [m["h"] if k.endswith("upright") else m["b"] for _, (p, m) in tiles.items()
              if klasse(m, obj, p) == k]
        if ws:
            ws.sort()
            print("  %-12s maat: mediaan %d px, 10%%-ptiel %d, minimum %d, <44 px: %d/%d"
                  % (k, ws[len(ws) // 2], ws[len(ws) // 10], ws[0],
                     sum(1 for x in ws if x < 44), len(ws)))
    print("gemarkeerd: %d van %d" % (len(tekort), len(tiles)))

    if vergelijk and os.path.isdir(vergelijk):
        ouder = {}
        for pad in sorted(glob.glob(os.path.join(vergelijk, "*_ready.png"))):
            naam = os.path.basename(pad).replace("_ready.png", "")
            m = maten(pad)
            if m:
                ouder[naam] = m
        gem = lambda d, k: (sum(v["h"] for v in d.values()) / len(d)) if d else 0.0
        print("--- voor/na ---")
        print("  gemiddelde tegelhoogte: %.1f px -> %.1f px over %d gemeenschappelijke id's"
              % (gem(ouder, "h"), gem({k: v for k, v in tiles.values()}, "h"),
                 len(set(ouder) & set(tiles))))
        gestegen = sum(1 for k, (p, m) in tiles.items()
                       if ouder.get(k, {}).get("h", 0) < MIN_LICHAM <= m["h"]
                       and klasse(m, obj, p) == "char-upright")
        gedaald = sum(1 for k, (p, m) in tiles.items()
                      if ouder.get(k, {}).get("h", 99) >= MIN_LICHAM > m["h"]
                      and klasse(m, obj, p) == "char-upright")
        print("  staand tegels naar >= %d px: %d   |   van >= %d px naar lager: %d"
              % (MIN_LICHAM, gestegen, MIN_LICHAM, gedaald))

    if tekort:
        print("--- aandachtpunten ---")
        for naam, k, m, fout in sorted(tekort, key=lambda t: (t[1], t[2]["h"]))[:18]:
            print("  %-16s %-12s h=%2d b=%2d contour %.2f  %s"
                  % (naam, k, m["h"], m["b"], m["contour"], ", ".join(fout)))


if __name__ == "__main__":
    main()
