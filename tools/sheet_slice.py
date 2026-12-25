#!/usr/bin/env python3
"""sheet_slice.py — knipt cellen uit een gegenereerde raster-sheet.

CLI:
  slice <sheet.png> --cols N --rows M [--out DIR] [--team kat|schaduw] [--height N]
      Knip NxM cellen uit, converteer elke cel naar game-ready.

  check <sheet.png> --cols N --rows M
      Rapporteer per cel: leeg / bezet / afmeting (voor validatie).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sprite_measure import read_png, measure  # noqa: E402
from sprite_convert import (  # noqa: E402
    bg_remove, crop_bbox, scale_tile, quantize, snap_to_tile, despeckle, defleck,
    prune_components,
    write_png, KAT_PAL, SHADOW_PAL,
)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _lum(r, g, b):
    return (r * 30 + g * 59 + b * 11) // 100


def peel_frame(rgba, w, h, dark=90, max_frac=0.45):
    """Schuif de randen naar binnen zolang ze (vrijwel) volledig donker zijn.

    AI-sheets tekenen elke cel op een zwarte mat; die mat moet weg vóórdat
    de witte cel-achtergrond wordt weggekeyd, anders blijft er een ondoor-
    zichtig zwart vierkant over.
    """
    x0, y0, x1, y1 = 0, 0, w - 1, h - 1

    def row_dark(y):
        n = d = 0
        for x in range(x0, x1 + 1):
            i = (y * w + x) * 4
            if rgba[i + 3] < 16:
                continue
            n += 1
            if _lum(rgba[i], rgba[i + 1], rgba[i + 2]) < dark:
                d += 1
        return n and d / n > 0.92

    def col_dark(x):
        n = d = 0
        for y in range(y0, y1 + 1):
            i = (y * w + x) * 4
            if rgba[i + 3] < 16:
                continue
            n += 1
            if _lum(rgba[i], rgba[i + 1], rgba[i + 2]) < dark:
                d += 1
        return n and d / n > 0.92

    lim = int(min(w, h) * max_frac / 2)
    step = 0
    while step < lim:
        if row_dark(y0):
            y0 += 1
        elif row_dark(y1):
            y1 -= 1
        elif col_dark(x0):
            x0 += 1
        elif col_dark(x1):
            x1 -= 1
        else:
            break
        step += 1
    if x1 - x0 < 8 or y1 - y0 < 8:
        return rgba, w, h, 0
    nw, nh = x1 - x0 + 1, y1 - y0 + 1
    out = bytearray(nw * nh * 4)
    for y in range(nh):
        s0 = ((y0 + y) * w + x0) * 4
        out[y * nw * 4:(y + 1) * nw * 4] = rgba[s0:s0 + nw * 4]
    return bytes(out), nw, nh, (x0 + y0)


def slice_sheet(path, cols, rows, out_dir, team="kat", height=48, prefix="cell"):
    w, h, rgba = read_png(path)
    cw, ch = w // cols, h // rows
    os.makedirs(out_dir, exist_ok=True)
    pal = KAT_PAL if team == "kat" else SHADOW_PAL

    results = []
    ruis = {}
    for ry in range(rows):
        for rx in range(cols):
            n = ry * cols + rx
            x0, y0 = rx * cw, ry * ch
            # cel uitknippen
            cel = bytearray(cw * ch * 4)
            for y in range(ch):
                for x in range(cw):
                    si = ((y0 + y) * w + (x0 + x)) * 4
                    di = (y * cw + x) * 4
                    cel[di:di + 4] = rgba[si:si + 4]

            # valideren: bezet?
            opaque = sum(1 for i in range(cw * ch) if cel[i * 4 + 3] > 16)
            if opaque < cw * ch * 0.02:
                results.append((n, "leeg", 0, 0))
                continue

            # conversie-pipeline: kleine inset (rasterlijnen), dan keyen
            inset = max(4, int(min(cw, ch) * 0.02))
            iw, ih = cw - inset * 2, ch - inset * 2
            win = bytearray(iw * ih * 4)
            for yy in range(ih):
                s0 = ((y0 + inset + yy) * w + x0 + inset) * 4
                win[yy * iw * 4:(yy + 1) * iw * 4] = rgba[s0:s0 + iw * 4]
            cel2 = bg_remove(bytes(win), iw, ih)
            pw, ph = iw, ih
            cropped = crop_bbox(cel2, pw, ph)
            if cropped is None:
                results.append((n, "leeg na bg", 0, 0))
                continue
            # kwaliteit: als de art >88% van de cel vult is er rest-achtergrond over
            tr = sum(1 for i in range(pw * ph) if cel2[i * 4 + 3] < 16)
            if tr / (pw * ph) < 0.08:
                results.append((n, "te vol (rest-bg) %.0f%% tr" % (tr / (pw * ph) * 100), 0, 0))
                continue
            bw, bh, cel3 = cropped
            tw, th, cel4 = scale_tile(cel3, bw, bh, height)
            cel5 = quantize(cel4, tw, th, pal)
            cel5, vlek = despeckle(cel5, tw, th)
            cel5, maal = defleck(cel5, tw, th)
            cel5, los = prune_components(cel5, tw, th)
            ruis[n] = vlek + maal + los
            snapped = snap_to_tile(cel5, tw, th)
            ruis[n] = vlek
            if snapped is None:
                results.append((n, "leeg na snap", 0, 0))
                continue
            sw, sh, cel6 = snapped
            out = os.path.join(out_dir, "%s_%02d_ready.png" % (prefix, n))
            write_png(out, sw, sh, cel6)
            results.append((n, "ok", sw, sh))

    # samenvatting
    ok = sum(1 for _, s, _, _ in results if s == "ok")
    vlekken = sum(ruis.values())
    print("sheet %s: %dx%d grid, %d/%d cellen bruikbaar | ruis-pixels verwijderd: %d" % (
        os.path.basename(path), cols, rows, ok, len(results), vlekken))
    for n, s, ww, hh in results:
        if s != "ok":
            print("  cel %02d: %s" % (n, s))
    return results


def check_sheet(path, cols, rows):
    w, h, rgba = read_png(path)
    cw, ch = w // cols, h // rows
    print("sheet %dx%d, cel %dx%d" % (w, h, cw, ch))
    for ry in range(rows):
        row = ""
        for rx in range(cols):
            x0, y0 = rx * cw, ry * ch
            opaque = sum(
                1 for y in range(0, ch, 4) for x in range(0, cw, 4)
                if rgba[((y0 + y) * w + (x0 + x)) * 4 + 3] > 16)
            tot = (ch // 4 + 1) * (cw // 4 + 1)
            frac = opaque / tot if tot else 0
            row += "." if frac < 0.02 else ("+" if frac < 0.3 else "#")
        print("  " + row)


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        return
    cmd = sys.argv[1]
    path = sys.argv[2]
    args = sys.argv[3:]
    cols = rows = None
    out = None
    team, height, prefix = "kat", 48, "cell"
    i = 0
    while i < len(args):
        if args[i] == "--cols":
            cols = int(args[i + 1]); i += 2
        elif args[i] == "--rows":
            rows = int(args[i + 1]); i += 2
        elif args[i] == "--out":
            out = args[i + 1]; i += 2
        elif args[i] == "--team":
            team = args[i + 1]; i += 2
        elif args[i] == "--height":
            height = int(args[i + 1]); i += 2
        elif args[i] == "--prefix":
            prefix = args[i + 1]; i += 2
        else:
            i += 1
    if not cols or not rows:
        print("--cols en --rows verplicht")
        return
    if cmd == "check":
        check_sheet(path, cols, rows)
    elif cmd == "slice":
        out = out or os.path.join(ROOT, "extracted/assets/battle/hk_ready")
        slice_sheet(path, cols, rows, out, team, height, prefix)
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
