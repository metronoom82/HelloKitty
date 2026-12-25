#!/usr/bin/env python3
"""scale_calib.py — kalibreer de lichaamsschaal per team (houdings-onafhankelijk).

De slice-pipeline schaalt elke sheet zó dat het lichaam van het personage op de
tegelhoogte (48 px) uitkomt. "Lichaam" mag niet de bbox-hoogte zijn, want een
liggende of gehurkte pose is korter terwijl de massa gelijk is. Daarom wordt er
per team één verhouding rho gemeten op een staand-referentie-sheet:

    rho = mediaan( bbox-hoogte / wortel(oppervlakte) )

en elders factor = hoogte / (rho * wortel(oppervlakte)).

  python3 tools/scale_calib.py            # meten en inventory/scale_calib.json schrijven
"""
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from sprite_measure import read_png              # noqa: E402
from sprite_convert import bg_remove, prune_relative, body_stats   # noqa: E402

SHEETS = os.path.join(ROOT, "extracted/assets/battle/hk_sheets")
UIT = os.path.join(ROOT, "inventory/scale_calib.json")

# staand referentie-vel per team (idle/core:rechte houdingen, geen sprongen)
REFERENTIE = {
    "kat": ("v2_kat_core.png", 4, 2),
    "schaduw": ("v2_shadow_core.png", 4, 2),
}


def meet(team, sheet, cols, rows):
    w, h, rgba = read_png(os.path.join(SHEETS, sheet))
    cw, ch = w // cols, h // rows
    inset = max(4, int(min(cw, ch) * 0.02))
    iw, ih = cw - inset * 2, ch - inset * 2
    ratio, hoogtes = [], []
    for n in range(cols * rows):
        rx, ry = n % cols, n // cols
        win = bytearray(iw * ih * 4)
        for y in range(ih):
            s0 = ((ry * ch + inset + y) * w + rx * cw + inset) * 4
            win[y * iw * 4:(y + 1) * iw * 4] = rgba[s0:s0 + iw * 4]
        k = bg_remove(bytes(win), iw, ih)
        k, _rest = prune_relative(k, iw, ih, share=0.02)
        st = body_stats(k, iw, ih)
        if not st:
            continue
        x0, y0, x1, y1, opp = st
        bh = y1 - y0 + 1
        ratio.append(bh / math.sqrt(opp))
        hoogtes.append(bh)
    ratio.sort()
    hoogtes.sort()
    rho = ratio[len(ratio) // 2]
    print("%-8s %s: %d cellen, mediaan-bbox-hoogte %d px, rho %.3f"
          % (team, sheet, len(ratio), hoogtes[len(hoogtes) // 2], rho))
    return rho


def main():
    uit = {}
    for team, (sheet, cols, rows) in REFERENTIE.items():
        if not os.path.exists(os.path.join(SHEETS, sheet)):
            print("referentie-vel ontbreekt:", sheet)
            continue
        uit[team] = round(meet(team, sheet, cols, rows), 4)
    json.dump({"note": "rho = mediaan(bbox-hoogte / wortel(lichaamsoppervlakte)) op staande referentie-vels",
               "rho": uit}, open(UIT, "w"), ensure_ascii=False, indent=1)
    print("geschreven:", UIT, uit)


if __name__ == "__main__":
    main()
