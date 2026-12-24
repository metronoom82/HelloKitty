#!/usr/bin/env python3
"""Generic screen pipeline (allbg): navigate -> stepAndShot -> dumps -> compose -> gallery.

Usage:
  python3 tools/screen_pipeline.py mode-select
  python3 tools/screen_pipeline.py player-select
  python3 tools/screen_pipeline.py vs
  python3 tools/screen_pipeline.py fight
  python3 tools/screen_pipeline.py compose <dumpdir> <name>   # recompose only

The emulator free-runs between calls: ALWAYS use frame{op:stepAndShot} (renders fresh)
never frame{op:screenshot} (stale framebuffer). Dump maps directly after the shot.
"""
import json, urllib.request, base64, sys, time, hashlib, os, struct, zlib, collections

HDR = {"Content-Type": "application/json", "x-romdev-session": "title-bolt-research"}
BASE = "http://127.0.0.1:7331/tool"
ROOT = "/home/user/HelloKitty"
ROM = f"{ROOT}/rom/mmpr-fighting-edition-usa.sfc"
sys.path.insert(0, f"{ROOT}/tools")

def raw(tool, args, timeout=600):
    req = urllib.request.Request(f"{BASE}/{tool}", data=json.dumps(args).encode(), headers=HDR, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, {"err": e.read().decode()[:500]}

def step(n):
    raw("frame", {"op": "step", "frames": n})

def shot():
    """Fresh rendered frame (PNG bytes)."""
    st, res = raw("frame", {"op": "stepAndShot", "frames": 3, "inline": True})
    if st != 200:
        st, res = raw("frame", {"op": "stepAndShot", "inline": True})
    return base64.b64decode(res["content"][0]["data"].split(",")[-1])



def green_score(png):
    """Fraction of green-dominant pixels (menu screens have green bg)."""
    w, h, rgb = 0, 0, None
    # minimal decode via read_png on temp bytes
    import tempfile
    t = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
    t.write(png); t.close()
    w, h, rgb = read_png(t.name)
    os.unlink(t.name)
    n = g = 0
    for i in range(0, len(rgb), 3*7):  # sample every 7th px
        r, gg, b = rgb[i], rgb[i+1], rgb[i+2]
        n += 1
        if gg > 60 and gg > r*13//10 and gg > b*13//10: g += 1
    return g / max(n, 1)

def shot_stable(max_tries=6):
    """Shot that renders fresh AND is stable (same md5 twice in a row).
    No extra stepping between tries: stepAndShot already advances frames."""
    prev = None
    png = None
    for _ in range(max_tries):
        png = shot()
        cur = hashlib.md5(png).hexdigest()
        if cur == prev:
            return png
        prev = cur
    return png

def press(btn, frames=3):
    raw("input", {"op": "press", "button": btn, "frames": frames})

def navigate(btn, hold=4, wait=400, settle=60):
    raw("input", {"op": "navigate", "steps": [{"button": btn, "holdFrames": hold,
                                                "maxWaitFrames": wait, "settleFrames": settle}]})

# ---------- PNG (RGB writer + reader) ----------
def write_png(path, w, h, rgb):
    def chunk(t, d):
        c = t + d
        return struct.pack(">I", len(d)) + c + struct.pack(">I", zlib.crc32(c) & 0xFFFFFFFF)
    rawb = b"".join(b"\x00" + rgb[y*w*3:(y+1)*w*3] for y in range(h))
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(rawb, 6)) + chunk(b"IEND", b"")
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
    assert bd == 8 and ct in (2, 6), (bd, ct)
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
                pr = pa if (pa <= pb and pa <= pc) else (pb if pb <= pc else pc)
                line[x] = (line[x] + pr) & 255
        out[y*stride:(y+1)*stride] = line
        prev = line
    if ch == 4:
        rgb = bytearray(w*h*3)
        for i in range(w*h): rgb[i*3:i*3+3] = out[i*4:i*4+3]
        out = rgb
    return w, h, bytes(out)

# ---------- dumps ----------
def dump_chain(D, frame_md5=None):
    """Dump everything immediately after a confirmed shot. Returns layers.
    Saves state at the shot moment and reloads it before EVERY read so the
    emulator's free-run can't drift the dumps to another screen."""
    os.makedirs(D, exist_ok=True)
    raw("state", {"op": "save"})
    def rl(tool, args):
        raw("state", {"op": "load"})
        return raw(tool, args)
    st, res = rl("background", {"view": "renderState"})
    json.dump(res, open(f"{D}/renderState.json", "w"))
    s = res.get("snes") or {}
    layers = [(L["bg"], L["tilemapBaseByte"], L["tileBaseByte"], L["bpp"],
               L["mapWidth"], L["mapHeight"], L["enabledMain"])
              for L in s.get("layers", [])]
    print("layers:", layers, "bright:", s.get("brightness"), "spr:", s.get("onscreenSprites"))
    for reg, f, ln in (("video_ram", "vram.bin", 0x10000), ("snes_cgram", "cgram.bin", 512),
                       ("snes_oam", "oam.bin", 544), ("system_ram", "wram.bin", 0x20000)):
        rl("memory", {"op": "read", "region": reg, "offset": 0, "length": ln,
                      "outputPath": f"{D}/{f}", "echo": False})
    st, res = rl("sprites", {"op": "inspect"})
    json.dump(res, open(f"{D}/sprites.json", "w"))
    print("sprites nonzero:", sum(1 for x in res.get("sprites", []) if x.get("tile")))
    for L in layers:
        bg, mapb, tileb, bpp, mw, mh, en = L
        if not en: continue
        st, _ = rl("background", {"view": "map", "tilemapBaseByte": mapb, "tileBaseByte": tileb,
                                   "bpp": bpp, "mapWidth": mw, "mapHeight": mh,
                                   "outputPath": f"{D}/bg{bg}_map.png"})
        print(f"bg{bg}_map:", st, hex(mapb), f"{mw}x{mh}")
    # cgram-stabiliteit als state-identiteit (frame-md5 faalt op animaties)
    import tempfile
    t1 = tempfile.NamedTemporaryFile(suffix=".bin", delete=False); t1.close()
    rl("memory", {"op": "read", "region": "snes_cgram", "offset": 0, "length": 512,
                  "outputPath": t1.name, "echo": False})
    m1 = hashlib.md5(open(t1.name, "rb").read()).hexdigest()[:8]
    os.unlink(t1.name)
    t2 = tempfile.NamedTemporaryFile(suffix=".bin", delete=False); t2.close()
    rl("memory", {"op": "read", "region": "snes_cgram", "offset": 0, "length": 512,
                  "outputPath": t2.name, "echo": False})
    m2 = hashlib.md5(open(t2.name, "rb").read()).hexdigest()[:8]
    os.unlink(t2.name)
    if m1 != m2:
        print(f"  WARNING: cgram unstable during dumps ({m1} -> {m2}); retrying after state load")
        raw("state", {"op": "load"})
        return None
    print(f"  cgram stable: {m1}")
    return layers

# ---------- compose ----------
def pal_color(cgram, i):
    v = cgram[i*2] | (cgram[i*2+1] << 8)
    r, g, b = v & 31, (v >> 5) & 31, (v >> 10) & 31
    return ((r << 3) | (r >> 2), (g << 3) | (g >> 2), (b << 3) | (b >> 2))

def decode_tile(vram, t):
    base = t * 32
    rows = []
    for r in range(8):
        p0 = vram[base + r*2]; p1 = vram[base + r*2 + 1]
        p2 = vram[base + r*2 + 16]; p3 = vram[base + r*2 + 17]
        row = []
        for tx in range(8):
            bit = 7 - tx
            c = ((p0 >> bit) & 1) | (((p1 >> bit) & 1) << 1) | \
                (((p2 >> bit) & 1) << 2) | (((p3 >> bit) & 1) << 3)
            row.append(c)
        rows.append(row)
    return rows

def crop(buf, w, h, x, y):
    out = bytearray(256*224*3)
    for yy in range(224):
        Y = y + yy
        if Y < 0 or Y >= h: continue
        src = (Y*w + x)*3
        if x < 0:
            out[yy*256*3:(yy+1)*256*3] = bytes(max(0, 256-(-x))*3)
            continue
        n = min(256, w-x)*3
        out[yy*256*3:yy*256*3+n] = buf[src:src+n]
    return bytes(out)

def diff_mean(a, b, y0=0, y1=224, step=45):
    tot = n = 0
    for y in range(y0, y1):
        base = y*256*3
        for i in range(base, base+256*3, step*3):
            tot += abs(a[i]-b[i]) + abs(a[i+1]-b[i+1]) + abs(a[i+2]-b[i+2]); n += 3
    return tot / max(n, 1)

def sweep(src, sw, sh, ref, y0=0, y1=224):
    best = None
    for step_ in (8, 1):
        if step_ == 8:
            cands = [(x, y) for x in range(0, max(1, sw-256)+1, 8)
                     for y in range(0, max(1, sh-224)+1, 8)] or [(0, 0)]
        else:
            cands = [(x, y) for x in range(max(0, best[0]-8), min(sw-256, best[0]+8)+1)
                     for y in range(max(0, best[1]-8), min(sh-224, best[1]+8)+1)]
        for x, y in cands:
            c = crop(src, sw, sh, x, y)
            sc = diff_mean(c, ref, y0, y1)
            if best is None or sc < best[2]:
                best = (x, y, sc)
    return best

def mask_color0(buf, cgram):
    """BG color0 (idx p*16) is transparent on real PPU -> black."""
    z0 = set(pal_color(cgram, p*16) for p in range(8))
    n = 0
    for i in range(0, len(buf), 3):
        if (buf[i], buf[i+1], buf[i+2]) in z0:
            buf[i] = buf[i+1] = buf[i+2] = 0; n += 1
    return n

def render_obj(D, cgram, vram):
    spj = json.load(open(f"{D}/sprites.json"))
    out = bytearray(256*224*3)
    drawn = 0
    for s in spj.get("sprites", []):
        x, y, tile = s.get("x"), s.get("y"), s.get("tile", 0)
        if not tile: continue
        if y is None or x is None: continue
        if y > 240: y -= 256
        if y >= 224 or y < -16: continue
        pal = s.get("palette", 4) % 8
        sz = s.get("size", {})
        w = sz.get("w", 8) if isinstance(sz, dict) else 8
        h = sz.get("h", 8) if isinstance(sz, dict) else 8
        ntx, nty = w // 8, h // 8
        for ty in range(nty):
            for tx in range(ntx):
                t = tile + ty*16 + tx
                rows = decode_tile(vram, t)
                for qy, row in enumerate(rows):
                    Y = y + ty*8 + qy
                    if Y < 0 or Y >= 224: continue
                    for qx, c in enumerate(row):
                        if c == 0: continue
                        X = x + tx*8 + qx
                        if X < 0 or X >= 256: continue
                        r, g, b = pal_color(cgram, 128 + pal*16 + c)
                        i = (Y*256 + X)*3
                        out[i] = r; out[i+1] = g; out[i+2] = b
                drawn += 1
    return bytes(out), drawn

def render_bg_3bit(vram, cgram, mapb, mw, mh):
    """Own BG render: 3-bit paletten (mode1), color0 = transparent."""
    W, H = mw*8, mh*8
    buf = bytearray(W*H*3)
    for ty in range(mh):
        for tx in range(mw):
            o = mapb + (ty*mw+tx)*2
            v = vram[o] | (vram[o+1] << 8)
            tile = v & 0x3FF
            pal = (v >> 10) & 7
            fh = bool(v & 0x4000); fv = bool(v & 0x8000)
            px = decode_tile(vram, tile)
            if fv: px = px[::-1]
            if fh: px = [r[::-1] for r in px]
            for qy, row in enumerate(px):
                Y = ty*8+qy
                for qx, c in enumerate(row):
                    if c == 0: continue
                    X = tx*8+qx
                    if X >= W or Y >= H: continue
                    r, g, b = pal_color(cgram, pal*16+c)
                    i = (Y*W+X)*3
                    buf[i] = r; buf[i+1] = g; buf[i+2] = b
    return bytes(buf)

def compose(D, name, outdir, with_obj=False):
    """backdrop-basis + 3-bit per-layer sweep + (optioneel) OBJ -> PNG + diff.
    Lesson: menu/titel-schermen vragen 3-bit paletten + zichtbare backdrop
    (cgram idx0); OBJ's van menu-states renderen onjuist -> standaard uit."""
    _, _, ref = read_png(f"{D}/frame.png")
    vram = open(f"{D}/vram.bin", "rb").read()
    cgram = open(f"{D}/cgram.bin", "rb").read()
    st = json.load(open(f"{D}/renderState.json"))
    s = st.get("snes") or {}
    layers = [L for L in s.get("layers", []) if L.get("enabledMain")]
    layers.sort(key=lambda L: L["mapWidth"] * L["mapHeight"], reverse=True)
    backdrop = pal_color(cgram, 0)
    comp = bytearray(256*224*3)
    for i in range(0, len(comp), 3):
        comp[i], comp[i+1], comp[i+2] = backdrop
    report = []
    for L in layers:
        bg = L["bg"]
        mapb = L["tilemapBaseByte"]
        mw, mh = L["mapWidth"], L["mapHeight"]
        rgb = render_bg_3bit(vram, cgram, mapb, mw, mh)
        best = sweep(rgb, mw*8, mh*8, ref)
        c = crop(rgb, mw*8, mh*8, best[0], best[1])
        n = 0
        for i in range(0, 256*224*3, 3):
            if c[i] or c[i+1] or c[i+2]:
                comp[i:i+3] = c[i:i+3]; n += 1
        report.append((f"bg{bg}", hex(mapb), f"{mw}x{mh}", best, n))
    d1 = diff_mean(bytes(comp), ref)
    d2 = d1
    if with_obj:
        obj, drawn = render_obj(D, cgram, vram)
        for i in range(0, len(comp), 3):
            if obj[i] or obj[i+1] or obj[i+2]:
                comp[i:i+3] = obj[i:i+3]
        d2 = diff_mean(bytes(comp), ref)
        print(f"  obj({drawn}) overlay")
    for r in report: print("  layer:", r)
    print(f"  composite diff {d2:.2f} (bg-only {d1:.2f})")
    os.makedirs(outdir, exist_ok=True)
    out = f"{outdir}/{name}.png"
    write_png(out, 256, 224, bytes(comp))
    write_png(f"{outdir}/{name}_check.png", 256, 224, ref)
    print("  saved", out)
    return d2

# ---------- routes ----------
def route_mode_select():
    raw("loadMedia", {"platform": "snes", "path": ROM, "mediaKind": "cartridge"})
    step(400)
    press("start")
    # wacht tot het groene FIGHTING MODE-menu stabiel in beeld staat
    best = None
    for i in range(25):
        png = shot()
        gs = green_score(png)
        if gs > 0.12:
            if best is None or gs > best[1]:
                best = (png, gs)
            if i > 0 and gs > 0.25:
                return png
        step(60)
    if best:
        return best[0]
    return None

def route_player_select():
    route_mode_select()
    navigate("a")   # FIGHTING MODE kiezen -> PLAYER SELECT
    step(120)

def route_vs():
    route_player_select()
    # pick two characters + confirm (A, A, start-ish cadence from battle route)
    press("a"); step(60)
    press("a"); step(60)
    raw("input", {"op": "press", "button": "a", "frames": 8})
    step(60)  # VS flash is short

def route_fight():
    route_player_select()
    raw("input", {"op": "press", "button": "a", "frames": 8}); step(300)
    raw("input", {"op": "press", "button": "a", "frames": 8}); step(300)
    raw("input", {"op": "press", "button": "start", "frames": 8}); step(2500)

ROUTES = {
    "mode-select": route_mode_select,
    "player-select": route_player_select,
    "vs": route_vs,
    "fight": route_fight,
}

def main():
    if len(sys.argv) >= 3 and sys.argv[1] == "compose":
        D, name = sys.argv[2], sys.argv[3]
        compose(D, name, f"{ROOT}/extracted/assets/screens")
        return
    name = sys.argv[1] if len(sys.argv) > 1 else "player-select"
    if name not in ROUTES:
        print("routes:", list(ROUTES)); sys.exit(1)
    D = f"{ROOT}/extracted/assets/screens/{name}/dump"
    os.makedirs(D, exist_ok=True)
    print(f"== route {name} ==")
    ret = ROUTES[name]()
    png = ret if isinstance(ret, (bytes, bytearray)) else shot_stable()
    open(f"{D}/frame.png", "wb").write(png)
    md5 = hashlib.md5(png).hexdigest()[:8]
    print("frame:", md5, len(png))
    layers = None
    for attempt in range(3):
        layers = dump_chain(D, frame_md5=md5)
        if layers is not None:
            break
        # after load: state restored to save point; redo dumps quickly
    if layers is None:
        print("dump chain failed to stabilize"); sys.exit(1)
    compose(D, name, f"{ROOT}/extracted/assets/screens")

if __name__ == "__main__":
    main()
