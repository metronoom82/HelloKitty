#!/usr/bin/env python3
"""Battle pipeline: navigate to fight, dump everything, compose composite — ONE run.
The emulator free-runs between calls, so minimize time between fight-detection and dumps.
"""
import json, urllib.request, base64, sys, time, hashlib, collections, struct, zlib

HDR = {"Content-Type": "application/json", "x-romdev-session": "title-bolt-research"}
BASE = "http://127.0.0.1:7331/tool"
OUT = "/home/user/HelloKitty/extracted/assets/battle"
D = f"{OUT}/dump"
ROM = "/home/user/HelloKitty/rom/mmpr-fighting-edition-usa.sfc"

def raw(tool, args, timeout=600):
    req = urllib.request.Request(f"{BASE}/{tool}", data=json.dumps(args).encode(), headers=HDR, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, {"err": e.read().decode()[:500]}

def shot_bytes():
    st, res = raw("frame", {"op": "screenshot", "inline": True})
    if st != 200: return None
    return base64.b64decode(res["content"][0]["data"].split(",")[-1])

# ---------- PNG ----------
def write_png(path, w, h, rgb):
    def chunk(t, d):
        c = t + d
        return struct.pack(">I", len(d)) + c + struct.pack(">I", zlib.crc32(c) & 0xFFFFFFFF)
    rawb = b"".join(b"\x00" + rgb[y*w*3:(y+1)*w*3] for y in range(h))
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(rawb, 6)) + chunk(b"IEND", b"")
    open(path, "wb").write(png)

def read_png(path):
    d = open(path, "rb").read()
    pos = 8; w = h = None; idat = b""; bd = 8; ct = 2
    while pos < len(d):
        ln = struct.unpack(">I", d[pos:pos+4])[0]; typ = d[pos+4:pos+8]
        if typ == b"IHDR":
            w, h = struct.unpack(">II", d[pos+8:pos+16]); bd, ct = d[pos+16], d[pos+17]
        elif typ == b"IDAT":
            idat += d[pos+8:pos+8+ln]
        pos += 12 + ln
    ch = 4 if ct == 6 else 3
    rawd = zlib.decompress(idat)
    stride = w*ch; out = bytearray(w*h*ch); prev = bytearray(stride); i = 0
    for y in range(h):
        f = rawd[i]; i += 1
        line = bytearray(rawd[i:i+stride]); i += stride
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
        for i in range(w*h): rgb[i*3:i*3+3] = out[i*4:i*4+3]
        return w, h, bytes(rgb)
    return w, h, bytes(out)

def crop(src, sw, sh, x, y, w=256, h=224):
    out = bytearray(w*h*3)
    for yy in range(h):
        sy = y + yy
        if sy < 0 or sy >= sh: continue
        sx0, sx1 = max(0, x), min(sw, x+w)
        if sx1 <= sx0: continue
        o0 = (sy*sw+sx0)*3; o1 = (sy*sw+sx1)*3
        q0 = (yy*w+(sx0-x))*3
        out[q0:q0+(o1-o0)] = src[o0:o1]
    return bytes(out)

def diff_band(a, b, y0, y1, step=45):
    tot = n = 0
    for y in range(y0, y1):
        base = y*256*3
        for i in range(base, base+256*3, step*3):
            tot += abs(a[i]-b[i]) + abs(a[i+1]-b[i+1]) + abs(a[i+2]-b[i+2]); n += 3
    return tot/max(n, 1)

def looks_like_fight(png_bytes=None):
    """Fight detector: OAM has many nonzero sprites (fighters/HUD), menus have few."""
    st, res = raw("sprites", {"op": "inspect"})
    if st != 200: return False, {"err": res}
    nz = sum(1 for x in res.get("sprites", []) if x.get("tile"))
    return nz >= 20, {"nonzero": nz}

def navigate_to_fight():
    raw("loadMedia", {"platform": "snes", "path": ROM, "mediaKind": "cartridge"})
    raw("frame", {"op": "step", "frames": 900})
    raw("input", {"op": "press", "button": "start", "frames": 3})
    raw("frame", {"op": "step", "frames": 120})
    # menu: navigate A until the 2-item submenu (STORY/FIGHTING) or PS
    for i in range(6):
        raw("input", {"op": "navigate", "steps": [{"button": "a", "holdFrames": 4, "maxWaitFrames": 400, "settleFrames": 60}]})
        raw("frame", {"op": "step", "frames": 120})
        b = shot_bytes()
        if b is None: continue
        is_fight, scores = looks_like_fight()
        probe = hashlib.md5(b).hexdigest()[:8]
        print(f"  probe{i}: fight={is_fight} {scores} md5={probe} size={len(b)}")
        if is_fight:
            return b
    return None

def dump_chain(fight_png):
    """Dump everything immediately after confirming fight."""
    open(f"{D}/frame.png", "wb").write(fight_png)
    print("frame.png written", len(fight_png))
    st, res = raw("background", {"view": "renderState"})
    json.dump(res, open(f"{D}/renderState.json", "w"))
    s = res.get("snes") or {}
    layers = [(L['bg'], L['tilemapBaseByte'], L['tileBaseByte'], L['bpp'], L['mapWidth'], L['mapHeight'], L['enabledMain']) for L in s.get('layers', [])]
    print("layers:", layers, "bright:", s.get('brightness'), "spr:", s.get('onscreenSprites'))
    for reg, f, ln in (("video_ram", "vram.bin", 0x10000), ("snes_cgram", "cgram.bin", 512), ("snes_oam", "oam.bin", 544), ("system_ram", "wram.bin", 0x20000)):
        st, res = raw("memory", {"op": "read", "region": reg, "offset": 0, "length": ln, "outputPath": f"{D}/{f}", "echo": False})
        print(reg, st)
    st, res = raw("sprites", {"op": "inspect"})
    json.dump(res, open(f"{D}/sprites.json", "w"))
    print("sprites nonzero:", sum(1 for x in res.get("sprites", []) if x.get("tile")))
    st, res = raw("background", {"view": "rendered"})
    json.dump(res, open(f"{D}/rendered_ids.json", "w"))
    # romdev BG renders for enabled layers (arena likely the64x64 one)
    for L in layers:
        bg, mapb, tileb, bpp, mw, mh, en = L
        if not en: continue
        st, res = raw("background", {"view": "map", "tilemapBaseByte": mapb, "tileBaseByte": tileb, "bpp": bpp, "mapWidth": mw, "mapHeight": mh, "outputPath": f"{D}/bg{bg}_map.png"})
        print(f"bg{bg}_map:", st, hex(mapb), f"{mw}x{mh}")
    return layers

def compose(layers):
    _, _, ref = read_png(f"{D}/frame.png")
    # find arena layer = largest enabled BG with map>=64 wide or area biggest
    cands = []
    for L in layers:
        bg, mapb, tileb, bpp, mw, mh, en = L
        if en:
            cands.append((bg, mapb, bpp, mw, mh))
    # render each enabled layer's map, sweep, compose: biggest first (back), then others, then OBJ
    rendered = []
    for bg, mapb, bpp, mw, mh in cands:
        p = f"{D}/bg{bg}_map.png"
        try:
            w, h, img = read_png(p)
        except FileNotFoundError:
            continue
        rendered.append((bg, w, h, img))
        print(f"bg{bg}: {w}x{h}")
    if not rendered:
        print("no layers"); return
    # sweep each layer vs its band: arena (largest) vs top, others vs bottom
    rendered.sort(key=lambda t: -t[1]*t[2])
    results = []
    for idx, (bg, w, h, img) in enumerate(rendered):
        y0, y1 = (0, 165) if idx == 0 else (165, 224)
        best = None
        for step in (8, 1):
            if step == 8:
                cands2 = [(x, y) for x in range(0, max(0, w-256)+1, 8) for y in range(0, max(0, h-224)+1, 8)] or [(0, 0)]
            else:
                cands2 = [(x, y) for x in range(max(0, best[0]-8), min(w-256, best[0]+8)+1)
                          for y in range(max(0, best[1]-8), min(h-224, best[1]+8)+1)]
            for x, y in cands2:
                c = crop(img, w, h, x, y)
                sc = diff_band(c, ref, y0, y1)
                if best is None or sc < best[2]:
                    best = (x, y, sc)
        print(f"  bg{bg} sweep band{y0}-{y1}: {best}")
        results.append((bg, img, w, h, best))
    # composite: first layer full, rest overlay non-black pixels, then OBJ
    bg0, img0, w0, h0, (x0, y0_, _) = results[0]
    comp = bytearray(crop(img0, w0, h0, x0, y0_))
    for bg, img, w, h, (x, y, sc) in results[1:]:
        lay = crop(img, w, h, x, y)
        for i in range(0, len(comp), 3):
            if lay[i] or lay[i+1] or lay[i+2]:
                comp[i:i+3] = lay[i:i+3]
    # OBJ
    vram = open(f"{D}/vram.bin", "rb").read()
    cgram = open(f"{D}/cgram.bin", "rb").read()
    def pal_color(idx):
        v = cgram[idx*2] | (cgram[idx*2+1] << 8)
        r, g, b = v & 31, (v >> 5) & 31, (v >> 10) & 31
        return ((r << 3) | (r >> 2), (g << 3) | (g >> 2), (b << 3) | (b >> 2))
    def obj_px(t, fh, fv):
        px = []
        base = 0x8000 + t*32
        for ty in range(8):
            o = base + ty*2
            p0, p1, p2, p3 = vram[o], vram[o+1], vram[o+16], vram[o+17]
            row = []
            for tx in range(8):
                b = 7 - tx
                row.append(((p0 >> b) & 1) | (((p1 >> b) & 1) << 1) | (((p2 >> b) & 1) << 2) | (((p3 >> b) & 1) << 3))
            px.append(row)
        if fv: px = px[::-1]
        if fh: px = [r[::-1] for r in px]
        return px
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
        def blit(px, ox, oy):
            for qy, row in enumerate(px):
                Y = oy + qy
                if Y < 0 or Y >= 224: continue
                for qx, c in enumerate(row):
                    if c == 0: continue
                    X = ox + qx
                    if X < 0 or X >= 256: continue
                    r, g, b = pal_color(cbase + c)
                    i = (Y*256 + X)*3
                    comp[i] = r; comp[i+1] = g; comp[i+2] = b
        if w == 16:
            blit(obj_px(tile, fh, fv), x, y)
        else:
            subs = [(0, 0), (1, 0), (0, 1), (1, 1)]
            if fh: subs = [(1-dx, dy) for dx, dy in subs]
            if fv: subs = [(dx, 1-dy) for dx, dy in subs]
            for dx, dy in subs:
                blit(obj_px(tile + dx + dy*16, fh, fv), x + dx*16, y + dy*16)
        drawn += 1
    print("obj drawn:", drawn)
    write_png(f"{OUT}/battle_composite.png", 256, 224, bytes(comp))
    print("composite vs frame diff:", round(diff_band(bytes(comp), ref, 0, 224), 3))
    write_png(f"{OUT}/battle_composite_check.png", 256, 224, bytes(ref))

if __name__ == "__main__":
    print("== navigate ==")
    png = navigate_to_fight()
    if png is None:
        print("FIGHT NOT REACHED"); sys.exit(1)
    print("== fight reached, dumping ==")
    layers = dump_chain(png)
    print("== composing ==")
    compose(layers)
    print("DONE")
