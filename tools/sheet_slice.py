#!/usr/bin/env python3
"""sheet_slice.py — knipt cellen uit een gegenereerde raster-sheet.

CLI:
  slice <sheet.png> --cols N --rows M [--out DIR] [--team kat|schaduw] [--height N]
      Knip NxM cellen uit, converteer elke cel naar game-ready.

  check <sheet.png> --cols N --rows M
      Rapporteer per cel: leeg / bezet / afmeting (voor validatie).
"""
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sprite_measure import read_png, measure  # noqa: E402
from sprite_convert import (  # noqa: E402
    bg_remove, crop_bbox, scale_tile, quantize, snap_to_tile, despeckle, defleck,
    prune_components, tight_bbox, scale_nearest, place_bottom,
    prune_relative, body_stats,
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


def slice_sheet(path, cols, rows, out_dir, team="kat", height=48, prefix="cell",
                mode="char", rho=None, order=None):
    """mode='char': het lichaam vult de tegel (houdings-onafhankelijk via rho).
       mode='obj' : voorwerpen/projectielen houden de cel->tegelverhouding, want
                    een taart hoort klein te blijven.
       order      : optionele lijst, order[i] = celnummer dat id i moet worden.
                    Zo kan een heropgenomen vel in een andere volgorde staan zonder
                    dat de bestaande sprite-id's (BLOCK-HIGH, CLOAK-SHIELD, ...) hun
                    beteknis verliezen."""
    if order is not None:
        assert sorted(order) == list(range(cols * rows)), "order moet een permutatie zijn"

    w, h, rgba = read_png(path)
    cw, ch = w // cols, h // rows
    os.makedirs(out_dir, exist_ok=True)
    pal = KAT_PAL if team == "kat" else SHADOW_PAL

    results = []
    ruis = {}
    res = {}
    # ---- pas A: elk celvenster keyen en de content-bbox meten -----------------
    # Vroeger per cel apart gecropd + geschaald, waardoor een staande pose op
    # 40 px uitkwam in plaats van 48 en elke frame een eigen schaal had.
    inset = max(4, int(min(cw, ch) * 0.02))
    iw, ih = cw - inset * 2, ch - inset * 2
    cells = []
    for ry in range(rows):
        for rx in range(cols):
            n = ry * cols + rx
            x0, y0 = rx * cw, ry * ch
            win = bytearray(iw * ih * 4)
            for yy in range(ih):
                s0 = ((y0 + inset + yy) * w + x0 + inset) * 4
                win[yy * iw * 4:(yy + 1) * iw * 4] = rgba[s0:s0 + iw * 4]
            cel2 = bg_remove(bytes(win), iw, ih)
            opaque = sum(1 for i in range(iw * ih) if cel2[i * 4 + 3] > 16)
            if opaque < iw * ih * 0.02:
                results.append((n, "leeg", 0, 0))
                continue
            # kwaliteit: als de art >92% van de cel vult is er rest-bg over
            tr = 1 - opaque / (iw * ih)
            if tr < 0.08:
                results.append((n, "te vol (rest-bg) %.0f%% tr" % (tr * 100), 0, 0))
                continue
            bb_raw = tight_bbox(cel2, iw, ih)
            if bb_raw is None:
                results.append((n, "leeg na bg", 0, 0))
                continue
            # raster-resten / zwarte-mat weg vóór de meting, anders rekken de
            # vlekjes in de hoeken de bbox naar het hele venster
            cel2, rest = prune_relative(cel2, iw, ih, share=0.02)
            res[n] = rest
            ruis[n] = 0
            body = body_stats(cel2, iw, ih)
            if body is None:
                results.append((n, "leeg na prune", 0, 0))
                continue
            cells.append((n, cel2, body))

    # ---- sheet-brede schaalfactor + gemeenschappelijke as ---------------------
    # De normalisering mag NIET op bbox-hoogte gebeuren: een liggende kat is een
    # derde zo hoog als een staande maar even zwaar, en zou dan opgeblazen worden
    # tot een reus. Oppervlakte is houdings-onafhankelijk, en rho (gemeten op een
    # staand referentie-vel, tools/scale_calib.py) zet oppervlakte om in hoogte.
    factor = None
    as_cx = None
    if cells:
        opps = sorted(c[2][4] for c in cells)
        hoogtes = sorted(c[2][3] - c[2][1] + 1 for c in cells)
        ref_opp = opps[len(opps) // 2]
        ref_h = hoogtes[len(hoogtes) // 2]
        if mode == "obj":
            factor = height / ih
            modus = "voorwerp: cel->%d px (klein is de bedoeld)" % height
        elif rho:
            factor = height / (rho * math.sqrt(ref_opp))
            modus = "lichaam: wortel(opp) %.0f px -> %d px (rho %.3f)" % (math.sqrt(ref_opp), height, rho)
        else:
            factor = height / ref_h
            modus = "lichaam-hoogte %d -> %d px (geen rho, valtfallback)" % (ref_h, height)
        # zekerheid: geen enkel lichaam mag meer dan 1,6x de tegelhoogte worden
        if max(hoogtes) * factor > height * 1.6:
            old = factor
            factor = height * 1.6 / max(hoogtes)
            modus += " | afgetopt %.3f->%.3f" % (old, factor)
        # liggende/uitgespreide poses (knockdown) zijn breed, en de AI tekent ze
        # kleiner in de cel. De oppervlakteregel compenseert dat dan te ruimschoots,
        # waardoor een liggende kat dikker wordt dan een staande. Begrens de
        # compensatie tot 1,15x de zoals-getekende celverhouding.
        breedtes = sorted(c[2][3] - c[2][1] + 1 for c in cells)
        if mode != "obj" and ref_h / breedtes[len(breedtes) // 2] < 0.9:
            plas = height / ih * 1.15
            if factor > plas:
                old = factor
                factor = plas
                modus += " | liggend: beperkt %.3f->%.3f" % (old, factor)
        # horizontale as = mediaan van de lichaamsmiddens (stabiel tegen een
        # frame met uitgestoken arm of vliegt projectiel)
        middens = sorted((c[2][0] + c[2][2]) / 2 for c in cells)
        as_cx = middens[len(middens) // 2]
        print("  schaal: %s, factor %.4f, %d cellen" % (modus, factor, len(cells)))

    # ---- pas B: schalen, opkuisen, ankeren -----------------------------------
    for n, cel2, bb in cells:
        x0, y0, x1, y1, _opp = bb
        if factor is None:
            results.append((n, "geen referentie", 0, 0))
            continue
        tw, th, cel4 = scale_nearest(cel2, iw, ih, factor)
        cel5 = quantize(cel4, tw, th, pal)
        cel5, vlek = despeckle(cel5, tw, th)
        cel5, maal = defleck(cel5, tw, th)
        cel5, los = prune_components(cel5, tw, th)
        ruis[n] += vlek + maal + los
        # verschuiving t.o.v. de sheet-as, in bestemmings-pixels
        mid = ((x0 + x1) / 2) * factor
        placed = place_bottom(cel5, tw, th, canvas_h=height, x_shift=mid - as_cx * factor)
        if placed is None:
            results.append((n, "leeg na plaats", 0, 0))
            continue
        sw, sh, cel6 = placed
        idn = order.index(n) if order else n
        out = os.path.join(out_dir, "%s_%02d_ready.png" % (prefix, idn))
        write_png(out, sw, sh, cel6)
        results.append((idn, "ok", sw, sh))

    # samenvatting
    ok = sum(1 for _, s, _, _ in results if s == "ok")
    vlekken = sum(ruis.values())
    print("sheet %s: %dx%d grid, %d/%d cellen bruikbaar | celschoonmaak %d px, "
          "sheet-residu %d px" % (os.path.basename(path), cols, rows, ok, len(results),
                                  vlekken, sum(res.values())))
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
        cal = {}
        cp = os.path.join(ROOT, "inventory/scale_calib.json")
        if os.path.exists(cp):
            cal = json.load(open(cp)).get("rho", {})
        modus = "obj" if "--mode" in sys.argv and sys.argv[sys.argv.index("--mode") + 1] == "obj" else "char"
        slice_sheet(path, cols, rows, out, team, height, prefix,
                    mode=modus, rho=cal.get(team))
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
