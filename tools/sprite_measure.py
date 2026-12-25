#!/usr/bin/env python3
"""sprite_measure.py — meet/raster-tool voor pixel-perfect sprite-verfijning.

Meet Hello Kitty-sprites tegen het origineel (animscan) zodat elke move
evenveel poses krijgt als de game, met tile-raster en palet-controle.

CLI:
  scan                       groepeert originele poses per move (referentie)
  measure <png>              meet sprite: bbox, tile-raster, kleuren, transparantie
  diff <png> <sig>           vergelijkt sprite met originele pose (signatures)
  plan                       productieplan: ontbrekende poses + referentie-frames
"""
import json
import os
import struct
import sys
import zlib
from collections import Counter


def read_png(path):
    """Lees PNG -> (w, h, rgba-bytes). Eigen decoder, geen PIL nodig."""
    d = open(path, "rb").read()
    pos = 8
    w = h = None
    idat = b""
    bd = ct = None
    while pos < len(d):
        ln = struct.unpack(">I", d[pos:pos + 4])[0]
        typ = d[pos + 4:pos + 8]
        if typ == b"IHDR":
            w, h = struct.unpack(">II", d[pos + 8:pos + 16])
            bd, ct = d[pos + 16], d[pos + 17]
        elif typ == b"IDAT":
            idat += d[pos + 8:pos + 8 + ln]
        pos += 12 + ln
    assert bd == 8 and ct in (0, 2, 3, 4, 6), (bd, ct)
    ch = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[ct]
    raw = zlib.decompress(idat)
    stride = w * ch
    out = bytearray(w * h * ch)
    prev = bytearray(stride)
    i = 0
    for y in range(h):
        f = raw[i]
        i += 1
        line = bytearray(raw[i:i + stride])
        i += stride
        if f == 1:
            for x in range(ch, stride):
                line[x] = (line[x] + line[x - ch]) & 255
        elif f == 2:
            for x in range(stride):
                line[x] = (line[x] + prev[x]) & 255
        elif f == 3:
            for x in range(stride):
                a = line[x - ch] if x >= ch else 0
                line[x] = (line[x] + ((a + prev[x]) >> 1)) & 255
        elif f == 4:
            for x in range(stride):
                a = line[x - ch] if x >= ch else 0
                b = prev[x]
                c = prev[x - ch] if x >= ch else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                line[x] = (line[x] + pr) & 255
        out[y * stride:(y + 1) * stride] = line
        prev = line
    # naar RGBA
    rgba = bytearray(w * h * 4)
    if ct == 6:
        rgba = out
    elif ct == 2:
        for i in range(w * h):
            rgba[i * 4:i * 4 + 3] = out[i * 3:i * 3 + 3]
            rgba[i * 4 + 3] = 255
    elif ct == 0:
        for i in range(w * h):
            g = out[i]
            rgba[i * 4] = rgba[i * 4 + 1] = rgba[i * 4 + 2] = g
            rgba[i * 4 + 3] = 255
    elif ct == 4:
        for i in range(w * h):
            g, a = out[i * 2], out[i * 2 + 1]
            rgba[i * 4] = rgba[i * 4 + 1] = rgba[i * 4 + 2] = g
            rgba[i * 4 + 3] = a
    else:  # ct==3 palet — niet gebruikt in deze repo, maar vang af
        for i in range(w * h):
            rgba[i * 4 + 3] = 255
    return w, h, bytes(rgba)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ANIM = os.path.join(ROOT, "extracted/assets/battle/animscan")
GEN = os.path.join(ROOT, "extracted/assets/gen")
TILE = 8

# Move-mapping: pose-signature -> move-label (uit docs/anim_frames.md)
MOVES = {
    "0389566d": "STAND",
    "683ee334": "ATTACK",
    "b7863c9c": "EFFECT",
    "216d5821": "MOVE_RIGHT",
    "2c04c36d": "NEUTRAL",
    "eefd693e": "MOVE_LEFT",
    "675a5d78": "ATTACK_LOOP",
    "a195f76b": "ATTACK2",
    "e4c66c82": "SPECIAL",
    "0f5114c3": "SPECIAL_2",
    "b923923d": "DEFEND",
}

# Hello Kitty-set: bestandsnaam -> move (welke poses we al hebben)
HK_POSES = {
    "cat_stand_1.png": "STAND",
    "cat_walk_3.png": "MOVE_LEFT",  # lopen (beide richtingen via flip)
    "cat_attack_1.png": "ATTACK",
    "cat_block_1.png": "DEFEND",
    "cat_hit_1.png": "HIT",          # niet in scan maar wel in spel
    "cat_ko_1.png": "KO",            # niet in scan maar wel in spel
    "cat_special_1.png": "SPECIAL",
    "shadow_stand_1.png": "STAND",
    "shadow_walk_1.png": "MOVE_LEFT",
    "shadow_attack_3.png": "ATTACK",
    "shadow_block_1.png": "DEFEND",
    "shadow_hit_1.png": "HIT",
    "shadow_ko_1.png": "KO",
    "shadow_special_1.png": "SPECIAL",
}


def load_poses():
    with open(os.path.join(ANIM, "poses.json")) as f:
        return json.load(f)


def load_inventory():
    with open(os.path.join(ANIM, "inventory.json")) as f:
        return json.load(f)


def frame_sig(frame):
    for row in load_inventory():
        if row[0] == frame:
            return row[3]
    return None


def measure(path):
    """Meet een sprite-PNG: bbox, tile-raster, kleuren, transparantie."""
    w, h, rgba = read_png(path)

    # bounding box (niet-transparant)
    minx, miny, maxx, maxy = w, h, -1, -1
    opaque = 0
    colors = Counter()
    for y in range(h):
        for x in range(w):
            i = (y * w + x) * 4
            r, g, b, a = rgba[i], rgba[i + 1], rgba[i + 2], rgba[i + 3]
            if a > 16:
                opaque += 1
                colors[(r, g, b)] += 1
                minx = min(minx, x); maxx = max(maxx, x)
                miny = min(miny, y); maxy = max(maxy, y)

    if maxx < 0:
        return {"error": "lege sprite (geen pixels)"}

    bw, bh = maxx - minx + 1, maxy - miny + 1

    # tile-raster: welke 8x8-cells zijn bezet?
    tiles = set()
    for y in range(miny, maxy + 1):
        for x in range(minx, maxx + 1):
            if rgba[(y * w + x) * 4 + 3] > 16:
                tiles.add((x // TILE, y // TILE))
    tx0 = min(t[0] for t in tiles); tx1 = max(t[0] for t in tiles)
    ty0 = min(t[1] for t in tiles); ty1 = max(t[1] for t in tiles)
    grid_w, grid_h = tx1 - tx0 + 1, ty1 - ty0 + 1

    # raster-fit: canvas tile-aligned? (telt voor game-integratie)
    fit_canvas = (w % TILE == 0) and (h % TILE == 0)
    # content-fit: bbox op tile-grenzen? (strenger)
    fit_x = (minx % TILE == 0) and ((maxx + 1) % TILE == 0)
    fit_y = (miny % TILE == 0) and ((maxy + 1) % TILE == 0)

    # transparantie
    total = w * h
    alpha_ratio = opaque / total if total else 0

    # kleuren: hoeveel uniek, en vallen ze in SNES-palet (4-bit = 16 stappen)?
    n_colors = len(colors)
    snes_ok = all(
        all(c % 17 == 0 for c in rgb)  # 0,17,34,...,255 = 16 niveaus
        for rgb in colors
    )

    return {
        "file": os.path.basename(path),
        "size": f"{w}x{h}",
        "bbox": f"{bw}x{bh} @ ({minx},{miny})",
        "tiles": f"{len(tiles)} bezet ({grid_w}x{grid_h} grid)",
        "tile_fit": ("ja (canvas)" if fit_canvas else "NEE — canvas niet tile-aligned")
                    + ("" if (fit_x and fit_y) else " | content-bbox niet op grenzen"),
        "colors": f"{n_colors} uniek | snes-4bit: {'ja' if snes_ok else 'NEE'}",
        "transparant": f"{100 - alpha_ratio * 100:.0f}% leeg",
        "top_colors": colors.most_common(6),
    }


def scan():
    """Groepeert originele poses per move — de referentie voor 'evenveel moves'."""
    poses = load_poses()
    inv = load_inventory()

    by_move = {}
    for sig, v in poses.items():
        move = MOVES.get(sig, "?")
        by_move.setdefault(move, []).append({
            "sig": sig,
            "frames": v["frames"],
            "links_tiles": len(v["links"]),
            "rechts_tiles": len(v["rechts"]),
        })

    print("=== ORIGINEEL: poses per move (animscan) ===\n")
    total_poses = 0
    for move in sorted(by_move, key=lambda m: -len(by_move[m])):
        entries = by_move[move]
        total_poses += len(entries)
        frames = sum(len(e["frames"]) for e in entries)
        print(f"  {move:14s} {len(entries)} pose(s), {frames} frame(s)")
        for e in entries:
            print(f"      {e['sig']}  frames={e['frames']}  "
                  f"links={e['links_tiles']}tiles rechts={e['rechts_tiles']}tiles")
    print(f"\n  TOTAAL: {total_poses} unieke poses "
          f"({len(inv)} dumps, {len(poses)} signatures)")
    return by_move


def diff(png, sig):
    """Vergelijkt een Hello Kitty-sprite met een originele pose."""
    poses = load_poses()
    if sig not in poses:
        print(f"Onbekende signature {sig}. Beschikbaar:")
        for s in poses:
            print(f"  {s} -> {MOVES.get(s,'?')} ({poses[s]['frames']})")
        return

    move = MOVES.get(sig, "?")
    frames = poses[sig]["frames"]
    print(f"=== DIFF: {os.path.basename(png)} vs {sig} ({move}) ===\n")

    # meet de Hello Kitty-sprite
    m = measure(png)
    if "error" in m:
        print("  Fout:", m["error"])
        return
    print(f"  HK-sprite: {m['size']} | bbox {m['bbox']} | "
          f"{m['tiles']} tiles | {m['colors']}")
    print(f"  tile-fit:  {m['tile_fit']}")

    # meet het originele frame (eerste frame van de pose)
    frame = frames[0]
    frame_png = os.path.join(ANIM, f"frame_{frame}.png")
    if os.path.exists(frame_png):
        mo = measure(frame_png)
        print(f"\n  Origineel ({frame}): {mo['size']} | bbox {mo['bbox']} | "
              f"{mo['tiles']} tiles")

        # bbox-vergelijking
        def parse_bbox(s):
            parts = s.split(" @ ")
            dims = parts[0].split("x")
            return int(dims[0]), int(dims[1])
        bw_hk, bh_hk = parse_bbox(m["bbox"])
        bw_o, bh_o = parse_bbox(mo["bbox"])
        print(f"\n  Bbox: HK {bw_hk}x{bh_hk} vs orig {bw_o}x{bh_o}  "
              f"({bw_hk - bw_o:+d} x {bh_hk - bh_o:+d})")
        if abs(bw_hk - bw_o) > 8 or abs(bh_hk - bh_o) > 8:
            print("  ⚠ Afmetingen wijken >8px af — overweeg schalen/bijsnijden")

    # OAM-tiles van het origineel
    sprites_path = os.path.join(ANIM, f"{frame}_sprites.json")
    if os.path.exists(sprites_path):
        with open(sprites_path) as f:
            oam = json.load(f)
        print(f"\n  OAM: {len(oam)} sprites in origineel frame")


def plan():
    """Productieplan: welke poses ontbreken, met referentie-frame."""
    poses = load_poses()
    by_move = {}
    for sig, v in poses.items():
        by_move.setdefault(MOVES.get(sig, "?"), []).append((sig, v))

    # welke moves heeft de HK-set al?
    hk_by_move = {}
    for fname, move in HK_POSES.items():
        if os.path.exists(os.path.join(GEN, fname)):
            hk_by_move.setdefault(move, []).append(fname)

    print("=== PRODUCTIEPLAN: Hello Kitty-set vs origineel ===\n")
    missing_total = 0
    for move in sorted(by_move):
        orig_poses = by_move[move]
        have = hk_by_move.get(move, [])
        need = len(orig_poses) - len(have)
        status = "OK" if need <= 0 else f"-{need} poses"
        if need > 0:
            missing_total += need
        print(f"  {move:14s} origineel={len(orig_poses)}  HK={len(have)}  [{status}]")
        if have:
            for f in have:
                print(f"      ✔ {f}")
        if need > 0:
            for sig, v in orig_poses:
                ref = v["frames"][0]
                ref_png = os.path.join(ANIM, f"frame_{ref}.png")
                print(f"      ✘ {sig} — referentie: frame_{ref}.png"
                      + ("" if os.path.exists(ref_png) else " (ONTBREEKT)"))

    # moves die de HK heeft maar niet in de scan staan (HIT, KO)
    print("\n  HK-only (niet in scan, wel in spel):")
    for move in sorted(set(hk_by_move) - set(by_move)):
        print(f"      {move}: {hk_by_move[move]}")

    print(f"\n  TE MAKEN: {missing_total} poses")
    print("\n  Prompt-recept (per pose, zonder namen):")
    print('    images: [referentie staand-sprite, frame_XX.png]')
    print('    prompt: "EXACT SAME character, only the pose differs"')


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return
    cmd = sys.argv[1]
    if cmd == "scan":
        scan()
    elif cmd == "measure":
        if len(sys.argv) < 3:
            print("Gebruik: measure <png>")
            return
        for k, v in measure(sys.argv[2]).items():
            if k != "top_colors":
                print(f"  {k}: {v}")
        print("  top-kleuren:")
        for rgb, n in measure(sys.argv[2])["top_colors"]:
            print(f"    {rgb} x{n}")
    elif cmd == "diff":
        if len(sys.argv) < 4:
            print("Gebruik: diff <png> <signature>")
            return
        diff(sys.argv[2], sys.argv[3])
    elif cmd == "plan":
        plan()
    else:
        print(f"Onbekend commando: {cmd}\n{__doc__}")


if __name__ == "__main__":
    main()
