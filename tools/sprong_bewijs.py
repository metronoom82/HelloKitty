#!/usr/bin/env python3
"""sprong_bewijs.py — montaget de gevangen drawImg-frames van tools/sprong_bewijs.js
tot een bewijsbeeld: bovenste rij = wat de demo NU tekent (y = VLOER - lift),
onderste rij = wat hij VÓÓR de fix tekende (y altijd = VLOER, want `bob` was dode code).

De sprites, x-posities en lift-hoogtes komen uit /tmp/sprong.json, dat door de
engine zelf is geschreven — deze script nbootst dus niets na.
  python3 tools/sprong_bewijs.py
"""
import json, os, re
from PIL import Image, ImageDraw

W = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
data = json.load(open("/tmp/sprong.json"))
FLOOR = data["FLOOR"]
frames = [f for f in data["frames"] if f]

# sprite-paden uit de EMBED-tabel van de demo zelf (id -> bestand)
html = open(os.path.join(W, "battle.html"), encoding="utf-8").read()
emb = json.loads(re.search(r"const EMBED = (\{.*?\});", html, re.S).group(1))
# EMBED: sprite-id -> relatief pad; de engine noemt alleen paden, dus de
# lookup-sleutel is de bestandsnaam zonder .png (niet de sprite-id).
pad = {v.split("/")[-1].replace(".png", ""): v for v in emb.values()}

K = 1.5                      # montage-schaal (engine tekent met SPRITE_SCALE = 3.0)
CEL_H, CEL_W, TOP, GAP = 200, 132, 44, 34
n = min(10, len(frames))
idx = [round(i * (len(frames) - 1) / (n - 1)) for i in range(n)] if n > 1 else [0]

H = TOP + CEL_H + GAP + CEL_H + 26
canvas = Image.new("RGB", (CEL_W * n + 8, H), (16, 18, 26))
dr = ImageDraw.Draw(canvas)
# kop-regels buiten de cel-regio's, anders loopt de tekst over de sprites heen
dr.text((8, 4), "SPRONG-BEWIJS | wat drawImg() werkelijk aanrukt (engine: FLOOR=%d, SPRITE_SCALE=3.0)" % FLOOR, fill=(255, 210, 50))
dr.text((8, 22), "NU: y = FLOOR - lift | %d lucht-frames vastgelegd | lift %d -> %d px (plateau = hitstop)" % (
    len(frames), min(f["lift"] for f in frames), max(f["lift"] for f in frames)), fill=(99, 230, 165))
dr.text((8, TOP + CEL_H + 6), "VOOR DE FIX: y = FLOOR | code `bob = f.anim ? 0 : 0` gemeten identiek in 815687f, 6e6d516, 8f35c6d", fill=(255, 120, 120))

def cel(k, f, row, gety):
    x0 = 4 + k * CEL_W + CEL_W // 2
    vloer = TOP + row * (CEL_H + GAP) + CEL_H - 26
    dr.line([(4 + k * CEL_W + 3, vloer), (4 + (k + 1) * CEL_W - 3, vloer)], fill=(70, 76, 96), width=2)
    p = os.path.join(W, pad.get(f["bron"], ""))
    if os.path.exists(p):
        im = Image.open(p).convert("RGBA")
        tw, th = int(im.width * K), int(im.height * K)
        im = im.resize((tw, th), Image.LANCZOS)
        y = gety(f, vloer)
        canvas.paste(im, (int(x0 - tw / 2), int(y - th)), im)
    # schaduw: engine-schaal meekrompend
    if row == 0:
        verhoud = max(0.35, 1 - (vloer - gety(f, vloer)) / 300)
    else:
        verhoud = 1.0
    dr.ellipse([x0 - 26 * verhoud, vloer - 3, x0 + 26 * verhoud, vloer + 5], fill=(0, 0, 0))
    dr.text((4 + k * CEL_W + 6, vloer + 8), "lift %d" % f["lift"], fill=(190, 200, 230))

for k, i in enumerate(idx):
    f = frames[i]
    cel(k, f, 0, lambda fr, vy: vy - fr["lift"] * (K / 3.0))   # zelfde factor als de sprite-schaal
    cel(k, f, 1, lambda fr, vy: vy)

out = os.path.join(W, "extracted", "assets", "battle", "hk_sheets", "sprong_bewijs.png")
canvas.save(out)
print("geschreven:", out, canvas.size, "| cellen:", n, "| max lift:", max(f['lift'] for f in frames))
