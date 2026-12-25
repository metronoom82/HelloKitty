#!/usr/bin/env python3
"""
reskin_map.py — pixel-perfect kleur-mapping reskin.

Neemt de ECHTE game-frames (zelfde raster, zelfde animatie-stappen) en herkleeurt
elke pixel via een rol-gebaseerde mapping:

  palet 4 (links-vechter)  -> wit katje  (goud=lichaam->wit, rood=strik, geel=neus)
  palet 5 (rechts-vechter) -> zwart-paars capuchon-figuur

Pixel-positie, vorm en animatie blijven1-op-1 identiek aan de game.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

from battle_compose import read_png, write_png  # noqa: E402

# ---------- mappings: originele cgram-index -> nieuwe RGB ----------
# Rollen uit kleuranalyse (dump5):
#   kat (palet4): outline=d1/d2, body=goud7+licht4, schaduw=3/6, rood=5/9/10, geel=8
#   schaduw (palet5): outline=1, body=2/3, licht=4/15, paars=11/12/7/10/6/9

KAT_MAP = {
    0:  (0, 0, 0),          # transparant (blijft0)
    1:  (16, 16, 16),       # diepste outline -> zwart
    2:  (16, 16, 16),       # outline -> zwart
    3:  (200, 200, 200),    # middentoon -> licht grijs (schaduw op wit)
    4:  (232, 232, 232),    # lichte body -> heel licht grijs
    5:  (176, 24, 40),      # donker rood -> strik-donker
    6:  (208, 208, 208),    # bruin -> neutraal licht grijs
    7:  (255, 255, 255),    # GROOTSTE deel (goud) -> wit lichaam
    8:  (255, 210, 50),     # licht geel -> neus-geel
    9:  (176, 24, 40),      # donker rood -> strik-donker
    10: (232, 40, 60),      # helder rood -> strik-rood
    11: (232, 232, 232),    # paars -> licht grijs
    12: (232, 232, 232),    # blauw -> licht grijs
    13: (200, 200, 200),    # donker groen -> grijs
    14: (255, 210, 50),     # groen -> geel (zeldzaam)
    15: (255, 255, 255),    # wit -> wit
}

SHADOW_MAP = {
    0:  (0, 0, 0),
    1:  (10, 10, 10),       # outline -> zwart
    2:  (30, 16, 48),       # donker body -> diep paars-zwart
    3:  (58, 36, 80),       # middentoon -> paars-grijs
    4:  (232, 224, 240),    # licht -> pale paars-wit (gezicht)
    5:  (42, 16, 48),       # donker rood -> donker paars
    6:  (106, 42, 176),     # oranje-bruin -> paars
    7:  (138, 58, 208),     # oranje -> licht paars
    8:  (255, 255, 255),    # licht geel -> wit
    9:  (90, 16, 112),      # donker rood -> donker paars
    10: (154, 58, 224),     # helder oranje -> paars
    11: (122, 42, 208),     # paars -> paars (hood)
    12: (154, 74, 255),     # paars-blauw -> licht paars
    13: (58, 36, 80),       # -> paars-grijs
    14: (154, 74, 255),     # groen -> licht paars
    15: (255, 255, 255),    # wit -> wit (gezicht)
}


def build_reskin_cgram(cgram):
    """Kopieer cgram en vervang palet4 (kat) + palet5 (schaduw)."""
    out = bytearray(cgram)
    for idx, rgb in KAT_MAP.items():
        ci = 128 + 4 * 16 + idx          # OBJ palet4 = cgram-index128+64..
        v = (rgb[0] >> 3) | ((rgb[1] >> 3) << 5) | ((rgb[2] >> 3) << 10)
        out[ci * 2] = v & 0xFF
        out[ci * 2 + 1] = v >> 8
    for idx, rgb in SHADOW_MAP.items():
        ci = 128 + 5 * 16 + idx          # OBJ palet5
        v = (rgb[0] >> 3) | ((rgb[1] >> 3) << 5) | ((rgb[2] >> 3) << 10)
        out[ci * 2] = v & 0xFF
        out[ci * 2 + 1] = v >> 8
    return bytes(out)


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


def render_frame(vram, cgram, sprites, ref=None):
    buf = bytearray(256 * 224 * 3)
    for s in sprites:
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
    return bytes(buf)


def main():
    D = ROOT / "extracted/assets/battle/animscan"
    OUT = ROOT / "extracted/assets/battle/reskin"
    OUT.mkdir(parents=True, exist_ok=True)

    # frames uit inventarisatie (unieke poses)
    inv = json.loads((D / "inventory.json").read_text())
    done = set()
    outputs = []
    for tag, md5, na, sig, nt in inv:
        if sig in done:
            continue
        done.add(sig)
        vram = (D / f"{tag}_vram.bin").read_bytes()
        cgram = (D / f"{tag}_cgram.bin").read_bytes()
        sprites = json.loads((D / f"{tag}_sprites.json").read_text())
        if isinstance(sprites, dict):
            sprites = sprites.get("sprites", [])
        # origineel (referentie)
        ref = render_frame(vram, cgram, sprites)
        write_png(str(OUT / f"{tag}_orig.png"), 256, 224, ref)
        # reskinned
        new_cgram = build_reskin_cgram(cgram)
        resk = render_frame(vram, new_cgram, sprites)
        out = OUT / f"{tag}_reskin.png"
        write_png(str(out), 256, 224, resk)
        outputs.append((tag, sig, str(out.name)))
        print(f"{tag}: orig + reskin -> {out.name}", flush=True)

    # kleurenkaart
    cg = build_reskin_cgram(open(D / "f00_cgram.bin", "rb").read())
    kaart = bytearray(16 * 2 * 40 * 3)
    for side, base in (("kat", 128 + 4 * 16), ("schaduw", 128 + 5 * 16)):
        pass
    # simpele kaart:16 blokken x2 rijen (kat boven, schaduw onder), elk32x32
    W, H = 16 * 32, 64
    kaart = bytearray(W * H * 3)
    for row, base in enumerate((128 + 4 * 16, 128 + 5 * 16)):
        for i in range(16):
            r, g, b = pal_color(cg, base + i)
            for yy in range(32):
                for xx in range(32):
                    j = ((row * 32 + yy) * W + (i * 32 + xx)) * 3
                    kaart[j] = r
                    kaart[j + 1] = g
                    kaart[j + 2] = b
    write_png(str(OUT / "paletkaart.png"), W, H, bytes(kaart))
    print("paletkaart.png")
    json.dump(outputs, open(OUT / "outputs.json", "w"), indent=1)
    print(f"{len(outputs)} unieke frames reskinned")


if __name__ == "__main__":
    main()
