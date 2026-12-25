#!/usr/bin/env python3
"""reslice_all.py — alle raster-sheets opnieuw uitknippen met de huidige pipeline.

Elke pipeline-fix (keying, inset, despeckle) zit in sheet_slice/sprite_convert.
Dit script draait die fix door over élke sheet in inventory/sheet_manifest.json,
zodat de tiles op schijf altijd overeenkomen met de huidige code — en meet danach
per sheet hoeveel witte ruis er nog in zit.

  python3 tools/reslice_all.py            # alles
  python3 tools/reslice_all.py --only k3  # alleen prefixes met 'k3'
"""
import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from sheet_slice import slice_sheet          # noqa: E402
from sprite_measure import read_png          # noqa: E402

SHEETS = os.path.join(ROOT, "extracted/assets/battle/hk_sheets")
OUT = os.path.join(ROOT, "extracted/assets/battle/hk_ready")


def spekken(path):
    """Aantal geisoleerde helder-witte pixels in een tile."""
    w, h, rgba = read_png(path)

    def opq(i):
        return rgba[i * 4 + 3] > 16

    def isw(i):
        return rgba[i * 4] >= 200 and rgba[i * 4 + 1] >= 200 and rgba[i * 4 + 2] >= 200

    n = 0
    for i in range(w * h):
        if not opq(i) or not isw(i):
            continue
        x, y = i % w, i // w
        buren = [j for j in ((y - 1) * w + x, (y + 1) * w + x, y * w + x - 1, y * w + x + 1)
                 if 0 <= j < w * h and opq(j) and isw(j)]
        if len(buren) == 0:
            n += 1
    return n


def main():
    only = None
    if "--only" in sys.argv:
        only = sys.argv[sys.argv.index("--only") + 1]
    entries = json.load(open(os.path.join(ROOT, "inventory/sheet_manifest.json")))
    if only:
        entries = [e for e in entries if only in e["prefix"]]

    # rho = houdingsonafhankelijke lichaamsschaal, gemeten door tools/scale_calib.py
    rho = {}
    cp = os.path.join(ROOT, "inventory/scale_calib.json")
    if os.path.exists(cp):
        rho = json.load(open(cp)).get("rho", {})
    else:
        print("WAARSCHUWING: inventory/scale_calib.json ontbreekt, loop eerst"
              " python3 tools/scale_calib.py")

    tot_ok = tot_bad = tot_sp = 0
    for e in entries:
        src = os.path.join(SHEETS, e["sheet"])
        res = slice_sheet(src, e["cols"], e["rows"], OUT, e["team"], 48, e["prefix"],
                          mode=e.get("mode", "char"), rho=rho.get(e["team"]),
                          order=e.get("volgorde"))
        ok = sum(1 for _, s, _, _ in res if s == "ok")
        sp = sum(spekken(p) for p in glob.glob(os.path.join(OUT, "%s_??_ready.png" % e["prefix"])))
        tot_ok += ok
        tot_bad += len(res) - ok
        tot_sp += sp
        print("  %-20s %d/%d cellen · ruis %d px" % (e["prefix"], ok, len(res), sp))
    print("\nKLAAR: %d cellen geslicet, %d verworpen, nog %d geisoleerde witte pixels over %d tiles"
          % (tot_ok, tot_bad, tot_sp, tot_ok))


if __name__ == "__main__":
    main()
