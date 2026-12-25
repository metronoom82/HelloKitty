#!/usr/bin/env python3
"""sheet_build.py — bouwt sprite-sheets / contact-sheets van game-ready sprites.

Eigen PNG-compositer +5x7 bitmap-font (geen PIL).

CLI:
  ready          alle14 game-ready sprites -> sheets (per team + gecombineerd)
  gen            bron-AI sprites -> contact-sheet (referentie)
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sprite_measure import read_png  # noqa: E402
from sprite_convert import write_png  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
READY = os.path.join(ROOT, "extracted/assets/battle/hk_ready")
GEN = os.path.join(ROOT, "extracted/assets/gen")
OUT = os.path.join(ROOT, "extracted/assets/battle/hk_sheets")

# --- 5x7 bitmap font (A-Z,0-9, - _ . : ) ---
FONT = {
    "A": ["01110","10001","10001","11111","10001","10001","10001"],
    "B": ["11110","10001","10001","11110","10001","10001","11110"],
    "C": ["01110","10001","10000","10000","10000","10001","01110"],
    "D": ["11100","10010","10001","10001","10001","10010","11100"],
    "E": ["11111","10000","10000","11110","10000","10000","11111"],
    "F": ["11111","10000","10000","11110","10000","10000","10000"],
    "G": ["01110","10001","10000","10111","10001","10001","01111"],
    "H": ["10001","10001","10001","11111","10001","10001","10001"],
    "I": ["11111","00100","00100","00100","00100","00100","11111"],
    "J": ["00111","00010","00010","00010","00010","10010","01100"],
    "K": ["10001","10010","10100","11000","10100","10010","10001"],
    "L": ["10000","10000","10000","10000","10000","10000","11111"],
    "M": ["10001","11011","10101","10101","10001","10001","10001"],
    "N": ["10001","11001","10101","10011","10001","10001","10001"],
    "O": ["01110","10001","10001","10001","10001","10001","01110"],
    "P": ["11110","10001","10001","11110","10000","10000","10000"],
    "Q": ["01110","10001","10001","10001","10101","10010","01101"],
    "R": ["11110","10001","10001","11110","10100","10010","10001"],
    "S": ["01111","10000","10000","01110","00001","00001","11110"],
    "T": ["11111","00100","00100","00100","00100","00100","00100"],
    "U": ["10001","10001","10001","10001","10001","10001","01110"],
    "V": ["10001","10001","10001","10001","10001","01010","00100"],
    "W": ["10001","10001","10001","10101","10101","11011","10001"],
    "X": ["10001","10001","01010","00100","01010","10001","10001"],
    "Y": ["10001","10001","01010","00100","00100","00100","00100"],
    "Z": ["11111","00001","00010","00100","01000","10000","11111"],
    "0": ["01110","10001","10011","10101","11001","10001","01110"],
    "1": ["00100","01100","00100","00100","00100","00100","01110"],
    "2": ["01110","10001","00001","00110","01000","10000","11111"],
    "3": ["11110","00001","00001","01110","00001","00001","11110"],
    "4": ["00010","00110","01010","10010","11111","00010","00010"],
    "5": ["11111","10000","11110","00001","00001","10001","01110"],
    "6": ["01110","10000","10000","11110","10001","10001","01110"],
    "7": ["11111","00001","00010","00100","01000","01000","01000"],
    "8": ["01110","10001","10001","01110","10001","10001","01110"],
    "9": ["01110","10001","10001","01111","00001","00001","01110"],
    "-": ["00000","00000","00000","11111","00000","00000","00000"],
    "_": ["00000","00000","00000","00000","00000","00000","11111"],
    ".": ["00000","00000","00000","00000","00000","00110","00110"],
    ":": ["00000","00110","00110","00000","00110","00110","00000"],
    " ": ["00000","00000","00000","00000","00000","00000","00000"],
}

SCALE = 2  # font pixel-scale


def canvas(w, h, rgba=(17, 18, 23, 255)):
    return bytearray(w * h * 4), w, h


def blit(dst, dw, dh, src, sw, sh, x0, y0):
    """Plak src (sw x sh) op dst op (x0,y0)."""
    for y in range(sh):
        dy = y0 + y
        if not (0 <= dy < dh):
            continue
        for x in range(sw):
            dx = x0 + x
            if not (0 <= dx < dw):
                continue
            si = (y * sw + x) * 4
            if src[si + 3] < 16:
                continue
            di = (dy * dw + dx) * 4
            dst[di:di + 4] = src[si:si + 4]


def draw_text(dst, dw, dh, text, x0, y0, color=(255, 255, 255)):
    """Tekent tekst met het5x7 font (geschaald SCALE)."""
    cx = x0
    for ch in text.upper():
        glyph = FONT.get(ch, FONT[" "])
        for gy, row in enumerate(glyph):
            for gx, bit in enumerate(row):
                if bit == "1":
                    for sy in range(SCALE):
                        for sx in range(SCALE):
                            px = cx + gx * SCALE + sx
                            py = y0 + gy * SCALE + sy
                            if 0 <= px < dw and 0 <= py < dh:
                                di = (py * dw + px) * 4
                                dst[di:di + 3] = bytes(color)
                                dst[di + 3] = 255
        cx += 6 * SCALE  #5px glyph +1px spacing


def load(path):
    w, h, rgba = read_png(path)
    return w, h, bytearray(rgba)


CAT_POSES = ["STAND", "WALK", "ATTACK", "BLOCK", "HIT", "KO", "SPECIAL",
             "ATTACK2", "EFFECT", "ATTACKLOOP", "MOVERIGHT", "NEUTRAL", "SPECIAL2"]
CAT_FILES = ["cat_stand_1_ready.png", "cat_walk_3_ready.png",
             "cat_attack_1_ready.png", "cat_block_1_ready.png",
             "cat_hit_1_ready.png", "cat_ko_1_ready.png",
             "cat_special_1_ready.png",
             "cat_attack2_1_ready.png", "cat_effect_1_ready.png",
             "cat_attackloop_1_ready.png", "cat_moveright_1_ready.png",
             "cat_neutral_1_ready.png", "cat_special2_1_ready.png"]
SHADOW_FILES = ["shadow_stand_1_ready.png", "shadow_walk_1_ready.png",
                "shadow_attack_3_ready.png", "shadow_block_1_ready.png",
                "shadow_hit_1_ready.png", "shadow_ko_1_ready.png",
                "shadow_special_1_ready.png",
                "shadow_attack2_1_ready.png", "shadow_effect_1_ready.png",
                "shadow_attackloop_1_ready.png", "shadow_moveright_1_ready.png",
                "shadow_neutral_1_ready.png", "shadow_special2_1_ready.png"]


def build_ready():
    os.makedirs(OUT, exist_ok=True)

    # per team een sheet
    for team, files in (("cat", CAT_FILES), ("shadow", SHADOW_FILES)):
        sprites = []
        for f in files:
            p = os.path.join(READY, f)
            if os.path.exists(p):
                sprites.append((f.replace("_ready.png", ""), load(p)))
        if not sprites:
            continue
        pad = 8
        label_h = 7 * SCALE + 6
        # cell breed genoeg voor sprite OF label
        label_w = max(len(name.split("_")[1] if "_" in name else name)
                      for name, _ in sprites) * 6 * SCALE + 8
        cell_w = max(max(s[1][0] for s in sprites), label_w) + pad * 2
        cell_h = max(s[1][1] for s in sprites) + pad * 2 + label_h
        cols = min(4, len(sprites))
        rows = (len(sprites) + cols - 1) // cols
        W = cols * cell_w
        H = rows * cell_h + 20  # titel
        dst, dw, dh = canvas(W, H)
        draw_text(dst, dw, dh, f"{team} - game-ready", 8, 6,
                  color=(255, 107, 157) if team == "cat" else (154, 106, 255))
        for i, (name, (sw, sh, srgba)) in enumerate(sprites):
            col, row = i % cols, i // cols
            x = col * cell_w + (cell_w - sw) // 2
            y = 20 + row * cell_h + pad
            blit(dst, dw, dh, srgba, sw, sh, x, y)
            label = name.split("_")[1] if "_" in name else name
            lx = col * cell_w + (cell_w - len(label) * 6 * SCALE) // 2
            draw_text(dst, dw, dh, label, lx, y + sh + 4)
        out = os.path.join(OUT, f"{team}_sheet.png")
        write_png(out, dw, dh, bytes(dst))
        print(f"  {out} ({dw}x{dh})")

    # gecombineerde sheet: beide teams onder elkaar
    cat_p = os.path.join(OUT, "cat_sheet.png")
    sh_p = os.path.join(OUT, "shadow_sheet.png")
    if os.path.exists(cat_p) and os.path.exists(sh_p):
        cw, ch, crgba = load(cat_p)
        sw, sh_, srgba = load(sh_p)
        W = max(cw, sw)
        H = ch + sh_ + 8
        dst, dw, dh = canvas(W, H)
        blit(dst, dw, dh, crgba, cw, ch, (W - cw) // 2, 0)
        blit(dst, dw, dh, srgba, sw, sh_, (W - sw) // 2, ch + 8)
        out = os.path.join(OUT, "hk_ready_sheet.png")
        write_png(out, dw, dh, bytes(dst))
        print(f"  {out} ({dw}x{dh})")


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return
    if sys.argv[1] == "ready":
        build_ready()
    else:
        print(f"Onbekend: {sys.argv[1]}\n{__doc__}")


if __name__ == "__main__":
    main()
