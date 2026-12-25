#!/usr/bin/env python3
"""tile_compare.py — zet oude en nieuwe tegel naast elkaar in één montage-PNG.

  python3 tools/tile_compare.py --oud /tmp/ready_voor --nieuw extracted/assets/battle/hk_ready \
      --tiles s2gd_06 s2gd_07 k2ar_00 --zoom 5 --out extracted/assets/battle/hk_sheets/qa_vergelijking.png

Per rij: linksouds = voor de fix, rechts = na de fix. Linksboven in elke cel een
streepje dat de oude grondlijn markeert, zodat de hoogtewinst zichtbaar is.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from sprite_measure import read_png        # noqa: E402
from sprite_convert import write_png       # noqa: E402


def laden(dirpad, naam):
    p = os.path.join(dirpad, naam + "_ready.png")
    if not os.path.exists(p):
        return None
    return read_png(p)


def montage(oud_dir, nieuw_dir, tiles, zoom, out):
    vak = 48 * zoom + 8
    breete = vak * 2 + 24
    hooogte = (vak + 6) * len(tiles)
    canvas = bytearray(breete * hooogte * 4)

    def zet(x, y, r, g, b, a=255):
        if 0 <= x < breete and 0 <= y < hooogte:
            i = (y * breete + x) * 4
            canvas[i:i + 4] = bytes((r, g, b, a))

    # achtergrond
    for i in range(breete * hooogte):
        canvas[i * 4:i * 4 + 4] = bytes((32, 30, 38, 255))

    for rij, naam in enumerate(tiles):
        top = rij * (vak + 6) + 4
        for k, (dirpad, x0) in enumerate(((oud_dir, 4), (nieuw_dir, vak + 16))):
            m = laden(dirpad, naam)
            if m is None:
                continue
            w, h, rgba = m
            ys = [j // w for j in range(w * h) if rgba[j * 4 + 3] > 16]
            for y in range(h):
                for x in range(w):
                    i = (y * w + x) * 4
                    if rgba[i + 3] <= 16:
                        continue
                    for dy in range(zoom):
                        for dx in range(zoom):
                            zet(x0 + x * zoom + dx, top + y * zoom + dy,
                                rgba[i], rgba[i + 1], rgba[i + 2])
            # grondlijn van deze tegel
            gy = top + (max(ys) + 1) * zoom
            for xx in range(x0, x0 + w * zoom):
                zet(xx, gy + 2, 240, 90, 200)
        # scheiding
        for yy in range(top, top + vak):
            zet(vak + 8, yy, 90, 86, 104)

    write_png(out, breete, hooogte, bytes(canvas))
    print("montage %dx%d -> %s" % (breete, hooogte, out))


def main():
    arg = sys.argv[1:]

    def vlag(naam, default=None):
        return arg[arg.index(naam) + 1] if naam in arg else default

    def lijst(naam):
        """Alle tokens ná --tiles, tot de volgende vlag."""
        if naam not in arg:
            return []
        out = []
        for x in arg[arg.index(naam) + 1:]:
            if x.startswith("--"):
                break
            out.append(x)
        return out

    tiles = lijst("--tiles")
    if not tiles:
        import glob as g
        nd = vlag("--nieuw", os.path.join(ROOT, "extracted/assets/battle/hk_ready"))
        tiles = [os.path.basename(x).replace("_ready.png", "") for x in sorted(g.glob(nd + "/*_ready.png"))][:12]
    montage(vlag("--oud", "/tmp/ready_voor"), vlag("--nieuw", os.path.join(ROOT, "extracted/assets/battle/hk_ready")),
            tiles, int(vlag("--zoom", "5")), vlag("--out", os.path.join(ROOT, "extracted/assets/battle/hk_sheets/qa_vergelijking.png")))


if __name__ == "__main__":
    main()
