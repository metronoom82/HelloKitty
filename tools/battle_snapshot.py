#!/usr/bin/env python3
"""battle_snapshot.py — vastleggen wat /battle.html tekent, zonder browser.

Leest de constanten uit battle.html (SPRITE_SCALE, PROJ_SCALE, FLOOR, STAGE_SRC)
en bouwde dezelfde frame in python na: podium + twee vechters + projectiel + HUD.
Doel: proporities en leesbaarheid controleren voordat een mens ernaar kijkt.

  python3 tools/battle_snapshot.py [uit.png]
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sprite_measure import read_png                      # noqa: E402
from sheet_build import canvas, blit, draw_text, write_png  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HTML = os.path.join(ROOT, "battle.html")
src = open(HTML).read()

SPR = float(re.search(r"SPRITE_SCALE = ([\d.]+)", src).group(1))
PRJ = float(re.search(r"PROJ_SCALE = ([\d.]+)", src).group(1))
FLOOR = int(re.search(r"FLOOR = (\d+)", src).group(1))
CW = int(re.search(r"const CW = (\d+)", src).group(1))
CH = int(re.search(r"CH = (\d+)", src).group(1))
EMBED = json.loads(re.search(r"const EMBED = (\{.*?\});", src, re.S).group(1))
print("constanten uit battle.html: CWxCH=%dx%d FLOOR=%d sprite=%.1f proj=%.1f"
      % (CW, CH, FLOOR, SPR, PRJ))


def scale_rgba(rgba, w, h, k, flip=False):
    nw, nh = int(w * k), int(h * k)
    out = bytearray(nw * nh * 4)
    for y in range(nh):
        sy = min(h - 1, int(y / k))
        for x in range(nw):
            sx = min(w - 1, int(x / k))
            if flip:
                sx = w - 1 - sx
            di = (y * nw + x) * 4
            si = (sy * w + sx) * 4
            out[di:di + 4] = rgba[si:si + 4]
    return nw, nh, bytes(out)


def place(dst, dw, dh, sid, cx, ground, face=1, k=SPR, lift=0):
    """Zelfde anker als de engine: canvas-onderkant op FLOOR - lift."""
    path = os.path.join(ROOT, EMBED[sid])
    w, h, rgba = read_png(path)
    nw, nh, data = scale_rgba(rgba, w, h, k, flip=(face < 0))
    blit(dst, dw, dh, data, nw, nh, int(cx - nw / 2), int(ground - lift - nh))
    return nw, nh


def schaduw(dst, dw, dh, cx, strength, rx, ry):
    """Zachte zwarte ellipse, als de ctx.ellipse + globalAlpha van de engine."""
    for y in range(int(FLOOR + 6 - ry), int(FLOOR + 6 + ry) + 1):
        for x in range(int(cx - rx), int(cx + rx) + 1):
            dx = (x - cx) / rx
            dy = (y - (FLOOR + 6)) / ry
            if dx * dx + dy * dy > 1:
                continue
            i = (y * dw + x) * 4
            a = strength * (1 - (dx * dx + dy * dy))
            dst[i] = int(dst[i] * (1 - a))
            dst[i + 1] = int(dst[i + 1] * (1 - a))
            dst[i + 2] = int(dst[i + 2] * (1 - a))


# ---------- podium (cover-crop + dezelfde donkere stroken) ----------
sp = os.path.join(ROOT, re.search(r"STAGE_SRC = '([^']+)'", src).group(1))
sw, sh, sbg = read_png(sp)
sc = max(CW / sw, CH / sh)
bw, bh = int(sw * sc), int(sh * sc)
bg = bytearray(bw * bh * 4)
for y in range(bh):
    sy = min(sh - 1, int(y / sc))
    for x in range(bw):
        sx = min(sw - 1, int(x / sc))
        di = (y * bw + x) * 4
        si = (sy * sw + sx) * 4
        bg[di:di + 4] = sbg[si:si + 4]

dst, dw, dh = canvas(CW, CH, rgba=(0, 0, 0, 255))
blit(dst, dw, dh, bytes(bg), bw, bh, (CW - bw) // 2, (CH - bh) // 2)

def darken_band(y0, y1, a0, a1):
    """Regen van x0->x1 helderheid met lineair alpha-verloop."""
    n = max(1, y1 - y0)
    for y in range(max(0, y0), min(dh, y1)):
        m = 1.0 - (a0 + (a1 - a0) * (y - y0) / n)
        for x in range(dw):
            i = (y * dw + x) * 4
            dst[i] = int(dst[i] * m)
            dst[i + 1] = int(dst[i + 1] * m)
            dst[i + 2] = int(dst[i + 2] * m)


darken_band(FLOOR - 30, CH, 0.05, 0.62)   # vloer: sprites moeten lezen
darken_band(0, 92, 0.60, 0.0)             # HUD-balk boven


# ---------- vechters + projectiel (zelfde posities als de demo) ----------
# sprong-in: kat in de lucht (lift 96 van de 120 px piek), schaduw blokt met schild
LIFT = 96
schaduw(dst, dw, dh, 398, 0.5 * (1 - LIFT / 250), int(42 - LIFT * .14), int(9 - LIFT * .028))
schaduw(dst, dw, dh, 774, 0.5, 42, 9)
wA, hA = place(dst, dw, dh, "BG-CAT-AIR-AIR-KICK", 398, FLOOR, face=1, lift=LIFT)
wB, hB = place(dst, dw, dh, "BG-SHADOW-GUARD-CLOAK-SHIELD", 774, FLOOR, face=-1)
place(dst, dw, dh, "BG-CAT-EFFECT-FX-PIE", 585, FLOOR - 74, face=1, k=PRJ)
print("getekend: kat %dx%d op x=398 lift=%d, schaduw %dx%d op x=774 met schild, taart %.1fx"
      % (wA, hA, LIFT, wB, hB, PRJ))

# ---------- HUD ----------
def rect(x, y, w, h, c):
    for yy in range(max(0, y), min(dh, y + h)):
        for xx in range(max(0, x), min(dw, x + w)):
            i = (yy * dw + xx) * 4
            dst[i:i + 4] = bytes(c)

rect(24, 22, 400, 16, (18, 20, 28, 255)); rect(26, 24, 296, 12, (255, 107, 157, 255))
rect(600, 22, 400, 16, (18, 20, 28, 255)); rect(702, 24, 296, 12, (154, 106, 255, 255))
rect(24, 42, 400, 6, (14, 16, 22, 255)); rect(25, 43, 220, 4, (75, 81, 112, 255))
rect(600, 42, 400, 6, (14, 16, 22, 255)); rect(953, 43, 46, 4, (255, 210, 50, 255))
draw_text(dst, dw, dh, "KITTEN 74", 30, 56, color=(255, 255, 255))
draw_text(dst, dw, dh, "74 HOOD", 900, 56, color=(255, 255, 255))
draw_text(dst, dw, dh, "RONDE 2  57", 440, 60, color=(255, 210, 50))
draw_text(dst, dw, dh, "JUMP-IN: LUCHTSCHOP - SCHILD BLOCK", 300, 392, color=(255, 255, 255))

out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "extracted/assets/battle/hk_sheets/demo_snapshot.png")
write_png(out, dw, dh, bytes(dst))
print("snapshot:", out)
