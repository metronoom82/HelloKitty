#!/usr/bin/env python3
"""Battle composite v3: own SNES BG renderer from vram.bin+cgram.bin (same moment as frame.png).
- BG arena: tilemap $F800, 32x32, 4bpp, tiles@$0000
- BG hud:   tilemap $C000, 64x64, 4bpp, tiles@$0000  (color0 = transparent)
- OBJ: sprites.json + vram@$8000 + cgram[128+]
Scrolls swept vs frame.png bands.
"""
import os, json, struct, zlib, collections

OUT = "/home/user/HelloKitty/extracted/assets/battle"
D = f"{OUT}/dump"

def write_png(path, w, h, rgb):
    def chunk(t, d):
        c = t + d
        return struct.pack(">I", len(d)) + c + struct.pack(">I", zlib.crc32(c) & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + rgb[y*w*3:(y+1)*w*3] for y in range(h))
    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(raw, 6))
    png += chunk(b"IEND", b"")
    open(path, "wb").write(png)

def read_png(path):
    d = open(path, "rb").read()
    pos = 8; w = h = None; idat = b""; bd = 8; ct = 2
    while pos < len(d):
        ln = struct.unpack(">I", d[pos:pos+4])[0]; typ = d[pos+4:pos+8]
        if typ == b"IHDR":
            w, h = struct.unpack(">II", d[pos+8:pos+16])
            bd, ct = d[pos+16], d[pos+17]
        elif typ == b"IDAT":
            idat += d[pos+8:pos+8+ln]
        pos += 12 + ln
    assert bd == 8 and ct in (2, 6), (bd, ct)
    ch = 4 if ct == 6 else 3
    raw = zlib.decompress(idat)
    stride = w*ch; out = bytearray(w*h*ch); prev = bytearray(stride); i = 0
    for y in range(h):
        f = raw[i]; i += 1
        line = bytearray(raw[i:i+stride]); i += stride
        if f == 1:
            for x in range(ch, stride): line[x] = (line[x] + line[x-ch]) & 255
        elif f == 2:
            for x in range(stride): line[x] = (line[x] + prev[x]) & 255
        elif f == 3:
            for x in range(stride):
                a = line[x-ch] if x >= ch else 0
                line[x] = (line[x] + ((a + prev[x]) >> 1)) & 255
        elif f == 4:
            for x in range(stride):
                a = line[x-ch] if x >= ch else 0
                b = prev[x]; c = prev[x-ch] if x >= ch else 0
                p = a + b - c
                pa, pb, pc = abs(p-a), abs(p-b), abs(p-c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                line[x] = (line[x] + pr) & 255
        out[y*stride:(y+1)*stride] = line
        prev = line
    if ch == 4:
        rgb = bytearray(w*h*3)
        for i in range(w*h):
            rgb[i*3:i*3+3] = out[i*4:i*4+3]
        return w, h, bytes(rgb)
    return w, h, bytes(out)

vram = open(f"{D}/vram.bin", "rb").read()
cgram = open(f"{D}/cgram.bin", "rb").read()

def pal_color(idx):
    v = cgram[idx*2] | (cgram[idx*2+1] << 8)
    r, g, b = v & 31, (v >> 5) & 31, (v >> 10) & 31
    return ((r << 3) | (r >> 2), (g << 3) | (g >> 2), (b << 3) | (b >> 2))

def decode_tile(t):
    """4bpp 8x8 (32B: p0p1 rows0-15, p2p3 rows16-31) -> 64 color-indices."""
    px = []
    base = t*32
    for ty in range(8):
        row = []
        o = base + ty*2
        p0, p1, p2, p3 = vram[o], vram[o+1], vram[o+16], vram[o+17]
        for tx in range(8):
            b = 7 - tx
            row.append(((p0 >> b) & 1) | (((p1 >> b) & 1) << 1) | (((p2 >> b) & 1) << 2) | (((p3 >> b) & 1) << 3))
        px.append(row)
    return px

def render_bg(map_off, mw, mh, transparent0=True):
    """Full map render (mw*mh tiles) -> (w,h,rgb, has_alpha_mask)"""
    W, H = mw*8, mh*8
    buf = bytearray(W*H*3)
    mask = bytearray(W*H)  # 1 = pixel painted (non-transparent)
    for ty in range(mh):
        for tx in range(mw):
            o = map_off + (ty*mw + tx)*2
            v = vram[o] | (vram[o+1] << 8)
            tile = v & 0x3FF
            pal = (v >> 10) & 3
            fh = bool(v & 0x4000)
            fv = bool(v & 0x8000)
            px = decode_tile(tile)
            if fv: px = px[::-1]
            if fh: px = [r[::-1] for r in px]
            for qy, row in enumerate(px):
                Y = ty*8 + qy
                for qx, c in enumerate(row):
                    if c == 0 and transparent0: continue
                    X = tx*8 + qx
                    r, g, b = pal_color(pal*16 + c)
                    i = (Y*W + X)*3
                    buf[i] = r; buf[i+1] = g; buf[i+2] = b
                    mask[Y*W + X] = 1
    return W, H, bytes(buf), bytes(mask)

def render_obj(W=256, H=224):
    buf = bytearray(W*H*3)
    sp = json.load(open(f"{D}/sprites.json"))["sprites"]
    drawn = 0
    for s in sp:
        x, y, tile = s["x"], s["y"], s.get("tile", 0)
        if tile == 0: continue
        if 224 <= y < 240: continue
        if y > 240: y -= 256
        sz = s.get("size", {})
        w = sz.get("w", 16) if isinstance(sz, dict) else 16
        fh, fv = s.get("flipH", False), s.get("flipV", False)
        cbase = 128 + s.get("palette", 0)*16
        # OBJ tiles live at VRAM $8000 -> tile index relative to $8000 = tile*16 + 0x8000
        # decode_tile uses tile*16 from0; OBJ page base = 0x8000 bytes = tile number 0x800
        def obj_px(t, fh, fv):
            px = []
            base = 0x8000 + t*32
            for ty in range(8):
                row = []
                o = base + ty*2
                p0, p1, p2, p3 = vram[o], vram[o+1], vram[o+16], vram[o+17]
                for tx in range(8):
                    b = 7 - tx
                    row.append(((p0 >> b) & 1) | (((p1 >> b) & 1) << 1) | (((p2 >> b) & 1) << 2) | (((p3 >> b) & 1) << 3))
                px.append(row)
            if fv: px = px[::-1]
            if fh: px = [r[::-1] for r in px]
            return px
        if w == 16:
            px = obj_px(tile, fh, fv)
            for qy, row in enumerate(px):
                Y = y + qy
                if Y < 0 or Y >= H: continue
                for qx, c in enumerate(row):
                    if c == 0: continue
                    X = x + qx
                    if X < 0 or X >= W: continue
                    r, g, b = pal_color(cbase + c)
                    i = (Y*W + X)*3
                    buf[i] = r; buf[i+1] = g; buf[i+2] = b
        else:
            subs = [(0, 0), (1, 0), (0, 1), (1, 1)]
            if fh: subs = [(1-dx, dy) for dx, dy in subs]
            if fv: subs = [(dx, 1-dy) for dx, dy in subs]
            for dx, dy in subs:
                px = obj_px(tile + dx + dy*16, fh, fv)
                ox, oy = x + dx*16, y + dy*16
                for qy, row in enumerate(px):
                    Y = oy + qy
                    if Y < 0 or Y >= H: continue
                    for qx, c in enumerate(row):
                        if c == 0: continue
                        X = ox + qx
                        if X < 0 or X >= W: continue
                        r, g, b = pal_color(cbase + c)
                        i = (Y*W + X)*3
                        buf[i] = r; buf[i+1] = g; buf[i+2] = b
        drawn += 1
    return bytes(buf), drawn

def crop_mask(src, mask, sw, sh, x, y, w=256, h=224):
    out = bytearray(w*h*3); m = bytearray(w*h)
    for yy in range(h):
        sy = y + yy
        if sy < 0 or sy >= sh: continue
        sx0, sx1 = max(0, x), min(sw, x + w)
        if sx1 <= sx0: continue
        n = sx1 - sx0
        o0 = (sy*sw + sx0); q0 = (yy*w + (sx0 - x))
        out[q0*3:(q0+n)*3] = src[o0*3:(o0+n)*3]
        m[q0:q0+n] = mask[o0:o0+n]
    return bytes(out), bytes(m)

def crop(src, sw, sh, x, y, w=256, h=224):
    out = bytearray(w*h*3)
    for yy in range(h):
        sy = y + yy
        if sy < 0 or sy >= sh: continue
        sx0, sx1 = max(0, x), min(sw, x + w)
        if sx1 <= sx0: continue
        o0 = (sy*sw + sx0)*3; o1 = (sy*sw + sx1)*3
        q0 = (yy*w + (sx0 - x))*3
        out[q0:q0 + (o1-o0)] = src[o0:o1]
    return bytes(out)

def diff_band(a, b, y0, y1, stride=30):
    tot = n = 0
    for y in range(y0, y1):
        base = y*256*3
        for i in range(base, base + 256*3, stride*3):
            if i+2 >= len(a): break
            tot += abs(a[i]-b[i]) + abs(a[i+1]-b[i+1]) + abs(a[i+2]-b[i+2])
            n += 3
    return tot / max(n, 1)

if __name__ == "__main__":
    _, _, ref = read_png(f"{D}/frame.png")

    # render both BGs (arena: $F800 32x32; hud: $C000 64x64)
    aw, ah, arena, amask = render_bg(0xE000, 64, 64, transparent0=True)
    hw, hh, hud, hmask = render_bg(0xC000, 32, 32, transparent0=True)
    print(f"arena {aw}x{ah} hud {hw}x{hh}")
    write_png(f"{OUT}/bg_arena_full.png", aw, ah, arena)
    write_png(f"{OUT}/bg_hud_full.png", hw, hh, hud)

    def sweep(src, mask, sw, sh, y0, y1, label):
        best = None
        for step in (8, 1):
            if step == 8:
                cands = [(x, y) for x in range(0, sw-256+1, 8) for y in range(0, sh-224+1, 8)]
            else:
                cands = [(x, y) for x in range(max(0, best[0]-8), min(sw-256, best[0]+8)+1)
                         for y in range(max(0, best[1]-8), min(sh-224, best[1]+8)+1)]
            for x, y in cands:
                c, _m = crop_mask(src, mask, sw, sh, x, y)
                sc = diff_band(c, ref, y0, y1)
                if best is None or sc < best[2]:
                    best = (x, y, sc)
        print(f"  {label} best x,y,score =", best)
        return best

    print("sweep ARENA (top 0..165):")
    ax, ay, asc = sweep(arena, amask, aw, ah, 0, 165, "arena")
    print("sweep HUD (165..224):")
    hx, hy, hsc = sweep(hud, hmask, hw, hh, 165, 224, "hud")

    layer_a, _ = crop_mask(arena, amask, aw, ah, ax, ay)
    layer_h, hm = crop_mask(hud, hmask, hw, hh, hx, hy)

    comp = bytearray(layer_a)
    ov = 0
    for i in range(len(hm)):
        if hm[i]:
            comp[i*3:i*3+3] = layer_h[i*3:i*3+3]
            ov += 1
    print("HUD painted px:", ov)

    obj, drawn = render_obj()
    for i in range(0, len(comp), 3):
        if obj[i] or obj[i+1] or obj[i+2]:
            comp[i:i+3] = obj[i:i+3]
    print("obj drawn:", drawn)

    write_png(f"{OUT}/battle_composite_v3.png", 256, 224, bytes(comp))
    tot = diff_band(bytes(comp), ref, 0, 224)
    print("v3 vs frame diff:", round(tot, 3))
    print("arena crop vs frame top:", round(diff_band(layer_a, ref, 0, 165), 3))
    print("hud crop vs frame bottom:", round(diff_band(layer_h, ref, 165, 224), 3))
