#!/usr/bin/env python3
"""
battle_swap.py — swap-mechanisme voor battle-OBJ sprites.

Bewijst de keten: nieuwe tile-data invoeden -> opnieuw renderen -> nieuwe composite.

Kernfuncties:
  set_tile_data(vram, tile, data32)   vervang de 32 bytes van een tegel
  remap_tile(sprites, old, new)       omleiden van tile-index (geheugen-swap)
  render(dump)                        OBJ-render (index+pixel flip, 4x4-grid)

PoC:
  python3 tools/battle_swap.py poc <dump> <out.png>
    - variant "identity": rechter-vechter-romp (tile196) krijgt de data van
      de linker-vechter-romp (tile4) -> Tigerzord-deel wordt Megazord-deel
    - variant "tint": tile-data licht gemoduleerd (bit-invertie op plane3)
      -> zichtbare materiaalwijziging zonder positie te raken
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

from battle_compose import read_png, write_png  # noqa: E402


# ---------- bron ----------
def load_dump(d):
    d = Path(d)
    vram = (d / "vram.bin").read_bytes()
    cgram = (d / "cgram.bin").read_bytes()
    sp = json.loads((d / "sprites.json").read_text())
    if isinstance(sp, dict):
        sp = sp.get("sprites", [])
    _, _, ref = read_png(str(d / "frame.png"))
    return {"vram": bytearray(vram), "cgram": cgram, "sprites": sp, "ref": ref}


# ---------- swap-primitieven ----------
def set_tile_data(vram, tile, data32):
    """Vervang de 32 bytes van `tile` (base $8000 + tile*32)."""
    if len(data32) != 32:
        raise ValueError("tegeldata moet 32 bytes zijn")
    off = 0x8000 + tile * 32
    if off + 32 > len(vram):
        raise ValueError(f"tile {tile} out of range")
    vram[off:off + 32] = data32


def get_tile_data(vram, tile):
    off = 0x8000 + tile * 32
    return bytes(vram[off:off + 32])


def remap_tile(sprites, old, new, slots=None):
    """Omleiden tile-index `old` -> `new` in de sprite-lijst (index-swap)."""
    n = 0
    for s in sprites:
        if slots is not None and s.get("slot") not in slots:
            continue
        # vergroot grid: 16x16 -> t,t+1,t+16,t+17 ; 32x32 -> +tx+ty*16
        w = (s.get("size") or {}).get("w", 0)
        if not w:
            continue
        nx = ny = w // 8
        base = s.get("tile", 0)
        for ty in range(ny):
            for tx in range(nx):
                if base + tx + ty * 16 == old:
                    s["tile"] = new - tx - ty * 16
                    n += 1
                    break
            else:
                continue
            break
    return n


# ---------- render (bewezen decodering) ----------
def pal_color(cgram, i):
    v = cgram[i * 2] | (cgram[i * 2 + 1] << 8)
    r, g, b = v & 31, (v >> 5) & 31, (v >> 10) & 31
    return ((r << 3) | (r >> 2), (g << 3) | (g >> 2), (b << 3) | (b >> 2))


def obj_px(vram, t, fh, fv):
    base = 0x8000 + t * 32
    px = []
    for ty in range(8):
        o = base + ty * 2
        p0, p1, p2, p3 = vram[o], vram[o + 1], vram[o + 16], vram[o + 17]
        px.append([
            ((p0 >> (7 - tx)) & 1)
            | (((p1 >> (7 - tx)) & 1) << 1)
            | (((p2 >> (7 - tx)) & 1) << 2)
            | (((p3 >> (7 - tx)) & 1) << 3)
            for tx in range(8)
        ])
    if fv:
        px = px[::-1]
    if fh:
        px = [r[::-1] for r in px]
    return px


def render(dump, sprites=None):
    vram = dump["vram"]
    cgram = dump["cgram"]
    sp = sprites if sprites is not None else dump["sprites"]
    buf = bytearray(256 * 224 * 3)
    drawn = 0
    for s in sp:
        if not s.get("tile") or not (s.get("size") or {}).get("w"):
            continue
        if not s.get("renderable", True):
            continue
        x, y, tile = s["x"], s["y"], s["tile"]
        if y > 240:
            y -= 256
        w = s["size"]["w"]
        fh, fv = bool(s.get("flipH")), bool(s.get("flipV"))
        cbase = 128 + (s.get("palette") or 0) * 16
        drawn += 1
        nx = ny = w // 8
        grid = [(tx, ty, tile + tx + ty * 16) for ty in range(ny) for tx in range(nx)]
        if fh:
            grid = [(nx - 1 - tx, ty, t) for tx, ty, t in grid]
        if fv:
            grid = [(tx, ny - 1 - ty, t) for tx, ty, t in grid]
        for tx, ty, t in grid:
            px = obj_px(vram, t, fh, fv)
            ox, oy = x + tx * 8, y + ty * 8
            for qy, row in enumerate(px):
                Y = oy + qy
                if Y < 0 or Y >= 224:
                    continue
                for qx, c in enumerate(row):
                    if c == 0:
                        continue
                    X = ox + qx
                    if X < 0 or X >= 256:
                        continue
                    r, g, b = pal_color(cgram, cbase + c)
                    j = (Y * 256 + X) * 3
                    buf[j] = r
                    buf[j + 1] = g
                    buf[j + 2] = b
    return bytes(buf), drawn


def match_score(buf, ref):
    hits = tot = 0
    for p in range(0, 256 * 224 * 3, 3):
        if buf[p] or buf[p + 1] or buf[p + 2]:
            tot += 1
            d = (abs(buf[p] - ref[p])
                 + abs(buf[p + 1] - ref[p + 1])
                 + abs(buf[p + 2] - ref[p + 2]))
            if d <= 48:
                hits += 1
    return hits, tot


# ---------- PoC ----------
def poc(dump_dir, out):
    dump = load_dump(dump_dir)

    # baseline
    base, n = render(dump)
    h, t = match_score(base, dump["ref"])
    print(f"baseline: sprites={n} match={100 * h / max(t, 1):.1f}% ({h}/{t})")
    write_png(str(out).replace(".png", "_base.png"), 256, 224, base)

    # --- variant A: identity-swap ---
    # rechter-vechter-romp slot102 tile196 krijgt de data van tile4 (linker-vechter)
    # tile4 is 32x32-grid base; slot102 is 32x32 grid base tile196
    # We kopiëren de volledige 4x4-grid van tile4.. naar tile196..
    dumpA = load_dump(dump_dir)
    src_tiles = [4 + tx + ty * 16 for ty in range(4) for tx in range(4)]
    dst_tiles = [196 + tx + ty * 16 for ty in range(4) for tx in range(4)]
    for st, dt in zip(src_tiles, dst_tiles):
        set_tile_data(dumpA["vram"], dt, get_tile_data(dumpA["vram"], st))
    bufA, _ = render(dumpA)
    write_png(str(out).replace(".png", "_identity.png"), 256, 224, bufA)
    print(f"identity-swap: tile196..213 <- tile4..19 data -> {out}".replace(".png", "_identity.png"))

    # --- variant B: data-mod (tint) ---
    # plane3 van tegel196..211 inverteren -> materiaal verandert zichtbaar
    dumpB = load_dump(dump_dir)
    for t in dst_tiles[:16]:
        data = bytearray(get_tile_data(dumpB["vram"], t))
        for i in range(16, 32):  # plane2/3 helft
            data[i] ^= 0xFF
        set_tile_data(dumpB["vram"], t, bytes(data))
    bufB, _ = render(dumpB)
    hB, tB = match_score(bufB, dump["ref"])
    write_png(str(out).replace(".png", "_tint.png"), 256, 224, bufB)
    print(f"tint-swap: plane3 geinverteerd match {100 * hB / max(tB, 1):.1f}% (verwacht lager)")

    return out


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return
    cmd = sys.argv[1]
    if cmd == "poc":
        dump_dir = sys.argv[2] if len(sys.argv) > 2 else "extracted/assets/battle/dump5"
        out = sys.argv[3] if len(sys.argv) > 3 else "extracted/assets/battle/battle_swap_poc.png"
        poc(dump_dir, out)
    elif cmd == "render":
        dump_dir = sys.argv[2]
        out = sys.argv[3]
        dump = load_dump(dump_dir)
        buf, n = render(dump)
        h, t = match_score(buf, dump["ref"])
        write_png(out, 256, 224, buf)
        print(f"render {out}: sprites={n} match={100 * h / max(t, 1):.1f}%")
    else:
        print("onbekend commando:", cmd)


if __name__ == "__main__":
    main()
