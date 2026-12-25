#!/usr/bin/env python3
"""sprite_convert.py — maakt AI-sprites game-ready (pixel-perfect op raster).

Pipeline: bg-remove -> crop -> scale (tile-aligned) -> palet-quantisatie.

CLI:
  one <in.png> <out.png> [--team kat|schaduw] [--height N]
  batch <team> [--height N]      verwerkt alle sprites van een team
"""
import os
import struct
import sys
import zlib
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sprite_measure import read_png, measure  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GEN = os.path.join(ROOT, "extracted/assets/gen")
TILE = 8

# Rol-paletten uit tools/reskin_map.py (pixel-perfect reskin-kleuren)
KAT_PAL = [
    (16, 16, 16),    # 1 outline
    (16, 16, 16),    # 2
    (200, 200, 200), # 3 schaduw
    (232, 232, 232), # 4 licht
    (176, 24, 40),   # 5 rood
    (208, 208, 208), # 6
    (255, 255, 255), # 7 wit
    (255, 210, 50),  # 8 goud
    (232, 40, 60),   # 10 rood-2
    (232, 232, 232), # 11
    (255, 255, 255), # 15
]
SHADOW_PAL = [
    (10, 10, 10),    # 1 zwart
    (30, 16, 48),    # 2 donker-paars
    (58, 36, 80),    # 3 paars
    (232, 224, 240), # 4 licht
    (42, 16, 48),    # 5
    (106, 42, 176),  # 6 paars
    (138, 58, 208),  # 7 lila
    (255, 255, 255), # 8 wit
    (90, 16, 112),   # 9
    (154, 58, 224),  # 10
    (122, 42, 208),  # 11
    (154, 74, 255),  # 12
]


def write_png(path, w, h, rgba):
    def chunk(t, d):
        c = t + d
        return struct.pack(">I", len(d)) + c + struct.pack(">I", zlib.crc32(c))
    raw = b""
    for y in range(h):
        raw += b"\x00" + rgba[y * w * 4:(y + 1) * w * 4]
    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(raw, 6))
    png += chunk(b"IEND", b"")
    open(path, "wb").write(png)


def _rgb_lum(r, g, b):
    return (r * 30 + g * 59 + b * 11) // 100


def _luma(rgb):
    return _rgb_lum(rgb[0], rgb[1], rgb[2])


def border_dark(rgba, w, h):
    """Fractie van de rand-pixels die neutraal-donker is (sheet-achtergrond)."""
    n = dk = 0
    for x in range(w):
        for y in (0, 1, h - 2, h - 1):
            i = (y * w + x) * 4
            if rgba[i + 3] > 16:
                n += 1
                mx, mn = max(rgba[i], rgba[i+1], rgba[i+2]), min(rgba[i], rgba[i+1], rgba[i+2])
                sat = (mx - mn) / mx if mx else 0.0
                if _rgb_lum(rgba[i], rgba[i+1], rgba[i+2]) < 100 and sat < 0.35:
                    dk += 1
    for y in range(h):
        for x in (0, 1, w - 2, w - 1):
            i = (y * w + x) * 4
            if rgba[i + 3] > 16:
                n += 1
                mx, mn = max(rgba[i], rgba[i+1], rgba[i+2]), min(rgba[i], rgba[i+1], rgba[i+2])
                sat = (mx - mn) / mx if mx else 0.0
                if _rgb_lum(rgba[i], rgba[i+1], rgba[i+2]) < 100 and sat < 0.35:
                    dk += 1
    return dk / n if n else 0.0


def detect_bg(rgba, w, h, samples=2):
    """Dominante kleur van de cel-randen (dat is de sheet-achtergrond).

    Geeft (rgb, fractie) terug; fractie = deel van de rand-pixels.
    """
    from collections import Counter
    cnt = Counter()
    tot = 0
    for x in range(w):
        for y in range(min(samples, h)):
            for yy in (y, h - 1 - y):
                i = (yy * w + x) * 4
                if rgba[i + 3] > 16:
                    cnt[rgba[i:i + 3]] += 1
                    tot += 1
    for y in range(h):
        for x in range(samples):
            for xx in (x, w - 1 - x):
                i = (y * w + xx) * 4
                if rgba[i + 3] > 16:
                    cnt[rgba[i:i + 3]] += 1
                    tot += 1
    if not cnt or not tot:
        return None, 0.0
    (col, n) = cnt.most_common(1)[0]
    return bytes(col), n / tot


def bg_remove(rgba, w, h, bg=None, tol=24):
    """Achtergrond -> transparant via flood-fill vanaf randen.

    bg=None: detecteer de rand-kleur automatisch (AI-sheets hebben een
    donkere achtergrond #101010, niet puur wit). Vervolgens:
      pass 0: rand-dominante kleur (auto of meegegeven) wegkeyen
      pass 1: uniform wit + licht grijs-wit patroon
      pass 2: overige rand-dominante kleuren (checkerboard-randen)
    Donkere rand-kleur mag hier WEL weggekeyed worden (dat is de fix),
    maar alleen wanneer die kleurstreng (<48) duidelijk rand-dominant is.
    """
    out = bytearray(rgba)
    did_dark = False

    def flood(match):
        seen = [False] * (w * h)
        stack = []
        # seeds: randen + alle al-transparante pixels (diepere bg bereiken)
        for x in range(w):
            stack.append((x, 0)); stack.append((x, h - 1))
        for y in range(h):
            stack.append((0, y)); stack.append((w - 1, y))
        for i in range(w * h):
            if out[i * 4 + 3] < 16:
                stack.append((i % w, i // w))
        while stack:
            x, y = stack.pop()
            if not (0 <= x < w and 0 <= y < h):
                continue
            i = y * w + x
            if seen[i]:
                continue
            seen[i] = True
            r, g, b, a = out[i * 4], out[i * 4 + 1], out[i * 4 + 2], out[i * 4 + 3]
            if a < 16:
                continue
            if match(r, g, b):
                out[i * 4 + 3] = 0
                stack.extend([(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)])

    # pass 0: automatische donkere-sheetachtergrond (AI-gradiënt, niet vlak zwart)
    if bg is None:
        darkbg = border_dark(rgba, w, h) >= 0.5
        if darkbg:
            # strapsgewijs: neutral-dark (achtergrond) vs chromatic (karakter)
            def keyable(r, g, b, strict=True):
                mx, mn = max(r, g, b), min(r, g, b)
                sat = (mx - mn) / mx if mx else 0.0
                if strict:
                    return _rgb_lum(r, g, b) < 95 and sat < 0.30
                return _rgb_lum(r, g, b) < 140 and sat < 0.18

            def flood_dark(strict):
                seen = [False] * (w * h)
                stack = []
                for x in range(w):
                    stack.append((x, 0)); stack.append((x, h - 1))
                for y in range(h):
                    stack.append((0, y)); stack.append((w - 1, y))
                for i in range(w * h):
                    if out[i * 4 + 3] < 16:
                        stack.append((i % w, i // w))
                while stack:
                    x, y = stack.pop()
                    if not (0 <= x < w and 0 <= y < h):
                        continue
                    i = y * w + x
                    if seen[i]:
                        continue
                    seen[i] = True
                    if out[i * 4 + 3] < 16:
                        continue
                    r, g, b = out[i * 4], out[i * 4 + 1], out[i * 4 + 2]
                    if keyable(r, g, b, strict):
                        out[i * 4 + 3] = 0
                        stack.extend([(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)])

            flood_dark(True)
            flood_dark(False)
            # ingesloten achtergrondzakken (tussen benen/armen) mee:keyen
            def flood_holes():
                seen = [False] * (w * h)
                for y in range(h):
                    for x in range(w):
                        i = y * w + x
                        if out[i * 4 + 3] < 16 or seen[i]:
                            continue
                        # verzamel component (4-connected, dekkend)
                        comp = []
                        stack = [(x, y)]
                        boxed = False
                        while stack:
                            cx, cy = stack.pop()
                            if not (0 <= cx < w and 0 <= cy < h):
                                boxed = True
                                continue
                            ci = cy * w + cx
                            if seen[ci] or out[ci * 4 + 3] < 16:
                                continue
                            seen[ci] = True
                            comp.append(ci)
                            if len(comp) > 4000:
                                break
                            stack.extend([(cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)])
                        if boxed or len(comp) > 4000 or not comp:
                            continue
                        # component is een gat: als het overwegend neutraal-donker is -> weg
                        dk = 0
                        for ci in comp:
                            r, g, b = out[ci * 4], out[ci * 4 + 1], out[ci * 4 + 2]
                            mx, mn = max(r, g, b), min(r, g, b)
                            sat = (mx - mn) / mx if mx else 0.0
                            if _rgb_lum(r, g, b) < 120 and sat < 0.35:
                                dk += 1
                        if dk / len(comp) > 0.85:
                            for ci in comp:
                                out[ci * 4 + 3] = 0
            flood_holes()
            # outline-behoud: donkere transparante pixels direct naast de art terugzetten
            keep = bytearray(out)
            for y in range(h):
                for x in range(w):
                    i = y * w + x
                    if out[i * 4 + 3] > 16:
                        continue
                    r, g, b = out[i * 4], out[i * 4 + 1], out[i * 4 + 2]
                    if _rgb_lum(r, g, b) >= 95:
                        continue
                    nb = [(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)]
                    if any(0 <= nx < w and 0 <= ny < h and keep[(ny * w + nx) * 4 + 3] > 16
                           for nx, ny in nb):
                        out[i * 4 + 3] = 255
            left = sum(1 for i in range(w * h) if out[i * 4 + 3] > 16)
            if w * h * 0.03 <= left <= w * h * 0.92:
                did_dark = True
            else:
                out = bytearray(rgba)   # fallback: laat oude passes het doen

    if bg is None:
        bg = (255, 255, 255)
    if did_dark:
        # donkere-sheetachtergrond is al weg; wit- en rand-passes overslaan
        # (die zaaien vanuit transparante pixels en zouden witte delen van
        #  het karakter zelf wegkeyen)
        return bytes(out)

    # pass 1: wit + licht
    def m1(r, g, b):
        if abs(r - bg[0]) <= tol and abs(g - bg[1]) <= tol and abs(b - bg[2]) <= tol:
            return True
        return r > 185 and g > 185 and b > 185
    flood(m1)

    # pass 2: rand-dominante kleuren (top-2, >8% van rand-pixels, niet-heel-donker)
    from collections import Counter
    edge = Counter()
    for x in range(w):
        for y in (0, h - 1):
            i = (y * w + x) * 4
            if out[i + 3] > 16:
                edge[(out[i] // 16 * 16, out[i + 1] // 16 * 16, out[i + 2] // 16 * 16)] += 1
    for y in range(h):
        for x in (0, w - 1):
            i = (y * w + x) * 4
            if out[i + 3] > 16:
                edge[(out[i] // 16 * 16, out[i + 1] // 16 * 16, out[i + 2] // 16 * 16)] += 1
    total = sum(edge.values()) or 1
    # pak dominante kleuren die >8% van de randen zijn en niet bijna-zwart
    targets = [c for c, n in edge.most_common(4)
               if n / total > 0.08 and not (c[0] < 48 and c[1] < 48 and c[2] < 48)]
    if targets:
        def m2(r, g, b):
            q = (r // 16 * 16, g // 16 * 16, b // 16 * 16)
            for t in targets:
                if (abs(q[0] - t[0]) <= 16 and abs(q[1] - t[1]) <= 16
                        and abs(q[2] - t[2]) <= 16):
                    return True
            return False
        flood(m2)
    return bytes(out)


def crop_bbox(rgba, w, h):
    """Snijdt weg tot de niet-transparante bbox (tile-aligned naar buiten)."""
    minx, miny, maxx, maxy = w, h, -1, -1
    for y in range(h):
        for x in range(w):
            if rgba[(y * w + x) * 4 + 3] > 16:
                minx = min(minx, x); maxx = max(maxx, x)
                miny = min(miny, y); maxy = max(maxy, y)
    if maxx < 0:
        return None
    # tile-align naar buiten, maar binnen de afbeelding houden
    minx = (minx // TILE) * TILE
    miny = (miny // TILE) * TILE
    maxx = min(w - 1, ((maxx // TILE) + 1) * TILE - 1)
    maxy = min(h - 1, ((maxy // TILE) + 1) * TILE - 1)
    cw, ch = maxx - minx + 1, maxy - miny + 1
    out = bytearray(cw * ch * 4)
    # Let op: een korte slice-toewijzing zou de bytearray KRIPPEL (bbox buiten
    # de afbeelding = tekenfout). Daarom per pixel kopiëren met rand-clamp.
    for y in range(ch):
        sy = miny + y
        if sy >= h:
            continue
        for x in range(cw):
            sx = minx + x
            if sx >= w:
                continue
            si = (sy * w + sx) * 4
            di = (y * cw + x) * 4
            out[di:di + 4] = rgba[si:si + 4]
    assert len(out) == cw * ch * 4, (len(out), cw, ch)
    return cw, ch, bytes(out)


def scale_tile(rgba, w, h, target_h):
    """Schaalt naar doel-hoogte, breedte tile-aligned naar boven."""
    th = max(TILE, (target_h // TILE) * TILE)
    tw = max(TILE, round(w * th / h / TILE) * TILE)
    # nearest-neighbor (pixel-art)
    out = bytearray(tw * th * 4)
    for y in range(th):
        sy = min(h - 1, y * h // th)
        for x in range(tw):
            sx = min(w - 1, x * w // tw)
            si = (sy * w + sx) * 4
            di = (y * tw + x) * 4
            out[di:di + 4] = rgba[si:si + 4]
    return tw, th, bytes(out)


def quantize(rgba, w, h, palette):
    """Vindt voor elke pixel de dichtstbijzijnde paletkleur (euclidean)."""
    pal = list(palette)
    out = bytearray(rgba)
    cache = {}
    for i in range(w * h):
        a = out[i * 4 + 3]
        if a < 16:
            continue
        rgb = (out[i * 4], out[i * 4 + 1], out[i * 4 + 2])
        if rgb in cache:
            n = cache[rgb]
        else:
            best, bd = 0, 1 << 30
            for j, p in enumerate(pal):
                d = (rgb[0] - p[0]) ** 2 + (rgb[1] - p[1]) ** 2 + (rgb[2] - p[2]) ** 2
                if d < bd:
                    best, bd = j, d
            n = best
            cache[rgb] = n
        p = pal[n]
        out[i * 4] = p[0]; out[i * 4 + 1] = p[1]; out[i * 4 + 2] = p[2]
    return bytes(out)


def snap_to_tile(rgba, w, h):
    """Plaatst de sprite op (0,0) in een tile-aligned canvas (dims naar boven)."""
    minx, miny, maxx, maxy = w, h, -1, -1
    for y in range(h):
        for x in range(w):
            if rgba[(y * w + x) * 4 + 3] > 16:
                minx = min(minx, x); maxx = max(maxx, x)
                miny = min(miny, y); maxy = max(maxy, y)
    if maxx < 0:
        return None
    bw, bh = maxx - minx + 1, maxy - miny + 1
    # tile-aligned dims (naar boven), sprite op (0,0)
    cw = ((bw + TILE - 1) // TILE) * TILE
    ch = ((bh + TILE - 1) // TILE) * TILE
    out = bytearray(cw * ch * 4)
    for y in range(bh):
        for x in range(bw):
            si = ((miny + y) * w + (minx + x)) * 4
            di = (y * cw + x) * 4
            out[di:di + 4] = rgba[si:si + 4]
    return cw, ch, bytes(out)


def despeckle(rgba, w, h, bright=200, max_white_n=1, max_any_n=0):
    """Haalt losse ruis-pixels weg (1 wit dotje op het zwart = zichtbaar in game).

    Een dekkende pixel wordt transparant als:
      * hij geen enkele dekkende 4-buurder heeft, of
      * hij helder-wit is én <2 andere heldere buren heeft in 8-buur (los vlekje)
    Dunne features (snorhaar, oogcontour) hebben dekkende buren en blijven staan.
    """
    out = bytearray(rgba)

    def isw(i):
        return out[i * 4] >= bright and out[i * 4 + 1] >= bright and out[i * 4 + 2] >= bright

    def opq(i):
        return out[i * 4 + 3] > 16

    dropped = 0
    for i in range(w * h):
        if not opq(i):
            continue
        x, y = i % w, i // w
        n4 = 0
        for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            if 0 <= nx < w and 0 <= ny < h and opq(ny * w + nx):
                n4 += 1
        if n4 <= max_any_n:
            out[i * 4 + 3] = 0
            dropped += 1
            continue
        if isw(i):
            wn = 0
            for ny in range(max(0, y - 1), min(h, y + 2)):
                for nx in range(max(0, x - 1), min(w, x + 2)):
                    j = ny * w + nx
                    if j != i and opq(j) and isw(j):
                        wn += 1
            if wn <= max_white_n:
                out[i * 4 + 3] = 0
                dropped += 1
    return bytes(out), dropped


def defleck(rgba, w, h, bright=195, dark=110, dark_share=0.60):
    """Maalt helder-witte ruis die door donker is omringd bij.

    Witte dots op een donkere mantel en witte voet-blokken zijn in de bron-afbeelding
    kwantisatie-uitschieters: 70-100% van de buren is donker. Echte lichte delen
    (gezicht, afwerking) liggen tussen lichte buren en blijven dus ongemoeid.
    De pixel krijgt de kleur van zijn donkere buren, zo blijft het silhouet heel.
    """
    out = bytearray(rgba)

    def opq(i):
        return out[i * 4 + 3] > 16

    def isw(i):
        return out[i * 4] >= bright and out[i * 4 + 1] >= bright and out[i * 4 + 2] >= bright

    def luma(i):
        return (out[i * 4] * 30 + out[i * 4 + 1] * 59 + out[i * 4 + 2] * 11) // 100

    raak = 0
    for i in range(w * h):
        if not opq(i) or not isw(i):
            continue
        x, y = i % w, i // w
        darknb = []
        nb = 0
        for ny in range(max(0, y - 1), min(h, y + 2)):
            for nx in range(max(0, x - 1), min(w, x + 2)):
                j = ny * w + nx
                if j == i or not opq(j):
                    continue
                nb += 1
                if luma(j) < dark:
                    darknb.append(j)
        if nb < 2 or len(darknb) / nb < dark_share:
            continue
        # donkerste buur als doelkleur (mantel/lichaam), niet het gemiddelde
        tgt = min(darknb, key=luma)
        out[i * 4] = out[tgt * 4]
        out[i * 4 + 1] = out[tgt * 4 + 1]
        out[i * 4 + 2] = out[tgt * 4 + 2]
        raak += 1
    return bytes(out), raak


def prune_components(rgba, w, h, min_size=4):
    """Haalt losdeeltjes weg: alles wat niet aan het lichaam vast en kleiner dan
    min_size pixels is (zweemde inkt- of gloed-dotjes)."""
    out = bytearray(rgba)
    seen = [False] * (w * h)
    comps = []
    for start in range(w * h):
        if seen[start] or out[start * 4 + 3] < 16:
            continue
        stack = [start]
        comp = []
        seen[start] = True
        while stack:
            i = stack.pop()
            comp.append(i)
            x, y = i % w, i // w
            for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                if 0 <= nx < w and 0 <= ny < h:
                    j = ny * w + nx
                    if not seen[j] and out[j * 4 + 3] > 16:
                        seen[j] = True
                        stack.append(j)
        comps.append(comp)
    if len(comps) < 2:
        return bytes(out), 0
    comps.sort(key=len, reverse=True)
    main = set(comps[0])
    # klein los fragment = ruis, tenzij het tegen het lichaam aanligt
    removed = 0
    for comp in comps[1:]:
        if len(comp) >= min_size:
            continue
        x0 = min(i % w for i in comp); x1 = max(i % w for i in comp)
        y0 = min(i // w for i in comp); y1 = max(i // w for i in comp)
        raakt = False
        for i in comp:
            x, y = i % w, i // w
            for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                if 0 <= nx < w and 0 <= ny < h and (ny * w + nx) in main:
                    raakt = True
                    break
            if raakt:
                break
        if raakt:
            continue
        for i in comp:
            out[i * 4 + 3] = 0
        removed += len(comp)
    return bytes(out), removed


def tight_bbox(rgba, w, h, alpha_min=16):
    """Echte content-bbox. crop_bbox tegelt naar buiten met TILE, wat bij een cel
    die de rand raakt oneindig bijmaat (en de buffer kan verkruimelen); deze versie
    doet dat niet en is de juiste maat voor schaal- en verankeringsberekeningen."""
    minx, miny, maxx, maxy = w, h, -1, -1
    for y in range(h):
        base = y * w
        for x in range(w):
            if rgba[(base + x) * 4 + 3] > alpha_min:
                if x < minx:
                    minx = x
                if x > maxx:
                    maxx = x
                if y < miny:
                    miny = y
                if y > maxy:
                    maxy = y
    if maxx < 0:
        return None
    return minx, miny, maxx, maxy


def scale_nearest(rgba, w, h, s):
    """Schaalt met een vrije factor (nearest-neighbour). Sheet-breed: dezelfde
    factor voor elke cel, zodat crouch/staand-in-zelfde-schaal behouden blijft."""
    s = float(s)
    nw, nh = max(1, round(w * s)), max(1, round(h * s))
    out = bytearray(nw * nh * 4)
    for y in range(nh):
        sy = min(h - 1, int(y / s))
        for x in range(nw):
            sx = min(w - 1, int(x / s))
            si = (sy * w + sx) * 4
            di = (y * nw + x) * 4
            out[di:di + 4] = rgba[si:si + 4]
    return nw, nh, bytes(out)


def place_bottom(rgba, w, h, canvas_h=None, x_shift=0):
    """Zet de content op een gedeelde voet-lijn (onder-uitgelijnd) en horizontaal
    gecentreerd in een canvas van canvas_h ( anders tile-aligned naar boven).

    De engine centreert op de alpha-bbox, dus transparante marge bovenaan is
    onschadelijk; de gedeelde bodem maakt wel dat elke frame van een keten
    op dezelfde grondlijn staat. x_shift verschuift de content vanaf die as,
    zodat de leitging van een stoot (schouders voor de heupen) zichtbaar blijft."""
    bb = tight_bbox(rgba, w, h)
    if bb is None:
        return None
    x0, y0, x1, y1 = bb
    bw, bh = x1 - x0 + 1, y1 - y0 + 1
    cw = int(max(TILE, ((bw + abs(int(round(x_shift))) * 2 + TILE - 1) // TILE) * TILE))
    if canvas_h is None:
        ch = int(max(TILE, ((bh + TILE - 1) // TILE) * TILE))
    else:
        ch = int(max(max(TILE, ((bh + TILE - 1) // TILE) * TILE), canvas_h))
    out = bytearray(cw * ch * 4)
    ox = max(0, min(cw - bw, (cw - bw) // 2 + int(round(x_shift))))
    oy = ch - bh
    for y in range(bh):
        for x in range(bw):
            si = ((y0 + y) * w + (x0 + x)) * 4
            di = ((oy + y) * cw + (ox + x)) * 4
            out[di:di + 4] = rgba[si:si + 4]
    return cw, ch, bytes(out)


def components(rgba, w, h, alpha_min=16):
    """4-samengestelde componenten als (grootte, x0, y0, x1, y1, indexlijst)."""
    seen = bytearray(w * h)
    out = []
    for i in range(w * h):
        if seen[i] or rgba[i * 4 + 3] <= alpha_min:
            continue
        stack = [i]
        seen[i] = 1
        pix = []
        xlo = xhi = i % w
        ylo = yhi = i // w
        while stack:
            j = stack.pop()
            pix.append(j)
            x, y = j % w, j // w
            if x < xlo:
                xlo = x
            if x > xhi:
                xhi = x
            if y < ylo:
                ylo = y
            if y > yhi:
                yhi = y
            for n in (j - 1, j + 1, j - w, j + w):
                if n < 0 or n >= w * h or seen[n] or rgba[n * 4 + 3] <= alpha_min:
                    continue
                # geen wrap rond de rand
                if (n == j - 1 and x == 0) or (n == j + 1 and x == w - 1) \
                        or (n == j - w and y == 0) or (n == j + w and y == h - 1):
                    continue
                seen[n] = 1
                stack.append(n)
        out.append((len(pix), xlo, ylo, xhi, yhi, pix))
    return out


def prune_relative(rgba, w, h, share=0.02):
    """Behoud alleen componenten die minstens `share` van de grootste component
    vullen. Raster-resten en zwarte-mat vlekjes in een AI-sheet zijn 100-300 px
    tegen een lichaam van ~190.000 px, dus die verdwijnen; projectielen bij een
    voorwerp-tegel zijn zelf de grootste component en blijven dus zitten."""
    cs = components(rgba, w, h)
    if not cs:
        return rgba, 0
    grootst = max(c[0] for c in cs)
    drempel = max(3, int(grootst * share))
    out = bytearray(w * h * 4)
    removed = 0
    for size, _x0, _y0, _x1, _y1, pix in cs:
        if size < drempel:
            removed += size
            continue
        for j in pix:
            di = j * 4
            out[di:di + 4] = rgba[di:di + 4]
    return bytes(out), removed


def body_bbox(rgba, w, h):
    """Bbox van de grootste component (het lichaam) — de schaalfilter."""
    cs = components(rgba, w, h)
    if not cs:
        return None
    c = max(cs, key=lambda k: k[0])
    return c[1], c[2], c[3], c[4]


def body_stats(rgba, w, h):
    """Grootste component als (x0, y0, x1, y1, oppervlakte).

    De oppervlakte is houdings-onafhankelijk: een liggende kat heeft dezelfde
    masse als een staande, maar een bbox-hoogte van een derde. Normaliseren op
    hoogte maakt van elke knockdown dus een reus."""
    cs = components(rgba, w, h)
    if not cs:
        return None
    c = max(cs, key=lambda k: k[0])
    return c[1], c[2], c[3], c[4], c[0]


def convert(src, dst, team="kat", height=48):
    """Volledige pipeline: AI-sprite -> game-ready PNG."""
    w, h, rgba = read_png(src)
    rgba = bg_remove(rgba, w, h)
    cropped = crop_bbox(rgba, w, h)
    if cropped is None:
        print(f"  FOUT: {src} leeg na bg-remove")
        return False
    cw, ch, rgba = cropped
    tw, th, rgba = scale_tile(rgba, cw, ch, height)
    pal = KAT_PAL if team == "kat" else SHADOW_PAL
    rgba = quantize(rgba, tw, th, pal)
    snapped = snap_to_tile(rgba, tw, th)
    if snapped is None:
        print(f"  FOUT: {src} leeg na quantize")
        return False
    sw, sh, rgba = snapped
    write_png(dst, sw, sh, rgba)
    m = measure(dst)
    print(f"  {os.path.basename(dst)}: {m['size']} | bbox {m['bbox']} | "
          f"{m['colors']} | tile-fit {m['tile_fit']}")
    return True


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return
    if sys.argv[1] == "one":
        if len(sys.argv) < 4:
            print("Gebruik: one <in.png> <out.png> [--team kat|schaduw] [--height N]")
            return
        team, height = "kat", 48
        args = sys.argv[4:]
        for i, a in enumerate(args):
            if a == "--team" and i + 1 < len(args):
                team = args[i + 1]
            if a == "--height" and i + 1 < len(args):
                height = int(args[i + 1])
        convert(sys.argv[2], sys.argv[3], team, height)
    elif sys.argv[1] == "batch":
        team = sys.argv[2] if len(sys.argv) > 2 else "kat"
        height = 48
        if "--height" in sys.argv:
            height = int(sys.argv[sys.argv.index("--height") + 1])
        prefix = "cat_" if team == "kat" else "shadow_"
        outdir = os.path.join(ROOT, "extracted/assets/battle/hk_ready")
        os.makedirs(outdir, exist_ok=True)
        n = 0
        for f in sorted(os.listdir(GEN)):
            if f.startswith(prefix) and f.endswith(".png"):
                if convert(os.path.join(GEN, f),
                           os.path.join(outdir, f.replace(".png", "_ready.png")),
                           team, height):
                    n += 1
        print(f"\n{n} sprites geconverteerd -> {outdir}")
    else:
        print(f"Onbekend: {sys.argv[1]}\n{__doc__}")


if __name__ == "__main__":
    main()
