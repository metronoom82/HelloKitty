#!/usr/bin/env python3
"""emulator_verifieer.py — de afname-test voor een echte emulatorrun.

Aanname: "we vervangen ALLEEN sprites, de rest van het karakter en van het spel
blijft gelijk". Een byte-hash bewijst dat de ROM gelijk blijft, niet wat het BLD
doet. Dit hulpmiddel vergelijkt twee screenshots (dezelfde frame-telling, bron-ROM
vs patched-ROM) met de voorspelling uit tools/rom_ppu_snapshot.py:

    elk pixel dat in de emulator verandert, MOET binnen de bbox van de aangepaste
    tegels vallen. Pixels erbuiten = ongewenst bij-effect.

Het hulpmiddel vergelijkt geen kleuren (dat kan niet: een emulatorframe bevat BG,
HUD en semi-transparante laagjes, mijn render maar de OBJ-laag) maar alleen de
VERANDERING. Daarmee is het onafhankelijk van kleur- of schalingsverschillen en
werkt het met elke emulator die een PNG-screenshot op een bekend frame kan maken.

  python3 tools/emulator_verifieer.py verwacht                 # voorspelde bbox'en tonen
  python3 tools/emulator_verifieer.py scherm base.png patch.png
  python3 tools/emulator_verifieer.py zelftest                 # bewijst dat de toets werkt
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

SNAP = ROOT / "inventory" / "rom_ppu_snapshot.json"
UIT = ROOT / "extracted" / "assets" / "battle"


def lees_png(pad):
    """eigen PNG-decoder (geen Pillow nodig op de doel-machine) -> (w, h, rgb)"""
    import struct, zlib
    b = Path(pad).read_bytes()
    assert b[:8] == b"\x89PNG\r\n\x1a\n", "geen PNG"
    p, w, h, bits, kleur, interlace, idat = 8, 0, 0, 0, 0, 0, b""
    chan = 3
    while p < len(b):
        ln = struct.unpack_from(">I", b, p)[0]
        tag = b[p + 4:p + 8]
        data = b[p + 8:p + 8 + ln]
        if tag == b"IHDR":
            w, h, bits, kleur, _, _, interlace = struct.unpack(">IIBBBBB", data)
            chan = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[kleur]
            assert bits == 8 and interlace == 0, "alleen 8-bit non-interlaced PNG"
        elif tag == b"IDAT":
            idat += data
        elif tag == b"IEND":
            break
        p += 12 + ln
    raw = zlib.decompress(idat)
    stride = w * chan
    out = bytearray(w * h * 3)
    prev = bytearray(stride)
    q = 0

    def paeth(a, bb, c):
        pp = a + bb - c
        da, db, dc = abs(pp - a), abs(pp - bb), abs(pp - c)
        return a if da <= db and da <= dc else (bb if db <= dc else c)
    for y in range(h):
        ft = raw[q]; q += 1
        line = bytearray(raw[q:q + stride]); q += stride
        if ft == 1:
            for i in range(stride):
                line[i] = (line[i] + (line[i - chan] if i >= chan else 0)) & 255
        elif ft == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 255
        elif ft == 3:
            for i in range(stride):
                a = line[i - chan] if i >= chan else 0
                line[i] = (line[i] + ((a + prev[i]) >> 1)) & 255
        elif ft == 4:
            for i in range(stride):
                a = line[i - chan] if i >= chan else 0
                c = prev[i - chan] if i >= chan else 0
                line[i] = (line[i] + paeth(a, prev[i], c)) & 255
        for x in range(w):
            j = (y * w + x) * 3
            k = x * chan
            if chan == 1:
                out[j:j + 3] = bytes([line[k]] * 3)
            elif chan == 2:
                out[j:j + 3] = bytes([line[k]] * 3)
            else:
                out[j:j + 3] = line[k:k + 3]
        prev = line
    return w, h, bytes(out)


def schaal_naar_256x224(w, h, rgb):
    """integer-downscale naar het SNES-scherm van 256x224 (modes, 2x en 4x zijn het vaakst)"""
    if (w, h) == (256, 224):
        return rgb
    f = w // 256
    assert f >= 1 and w == 256 * f and h in (224 * f, 239 * f, 240 * f), \
        "verwachte 256x224, 512x448, 1024x896 (of .x239/.x240); gekregen %dx%d" % (w, h)
    if h != 224 * f:      # NTSC-lijnverschil: dichtst bij 224 regels uitmidden
        over = h - 224 * f
        rgb = rgb[(over // 2) * w * 3: (over // 2 + 224 * f) * w * 3]
    out = bytearray(256 * 224 * 3)
    for y in range(224):
        for x in range(256):
            som = [0, 0, 0]
            for dy in range(f):
                for dx in range(f):
                    i = (((y * f + dy) * (256 * f)) + x * f + dx) * 3
                    for c in range(3):
                        som[c] += rgb[i + c]
            j = (y * 256 + x) * 3
            for c in range(3):
                out[j + c] = som[c] // (f * f)
    return bytes(out)


def verschil(A, B, W=256, H=224, drempel=0):
    posities = []
    for y in range(H):
        for x in range(W):
            i = (y * W + x) * 3
            d = abs(A[i] - B[i]) + abs(A[i + 1] - B[i + 1]) + abs(A[i + 2] - B[i + 2])
            if d > drempel:
                posities.append((x, y))
    return posities


def in_bbox(p, bboxes, rand=0):
    return any(b[0] - rand <= p[0] <= b[2] + rand and b[1] - rand <= p[1] <= b[3] + rand
               for b in bboxes)


def voorspellingen():
    """Rechthoeken die de patch mag veranderen. Verkies de OBJ-slot-vakken (strikt)
    boven één omhullende bbox, want één box is een te zwakke eis."""
    rows = json.loads(SNAP.read_text())
    out = []
    for r in rows:
        v = r.get("obj_vakken")
        bb = r.get("bbox_van_de_verandering")
        out.append((r["rom"], v if v else ([bb] if bb else [])))
    return out


def cmd_verwacht():
    print("voorspelde verandering per patch (bron: inventory/rom_ppu_snapshot.json):")
    for naam, vs in voorspellingen():
        print("   %-38s %d vak(en): %s" % (naam, len(vs), vs[:4]))
    print("\nMaak op dezelfden frame-telling een PNG-screenshot van de bron-ROM en van")
    print("de patched ROM (elke emulator kan dat; let op dat het gevecht in dezelfde")
    print("pose staat — bv. op een vast input-patroon of vanuit een savestate), en draai:")
    print("   python3 tools/emulator_verifieer.py scherm base.png patch.png")


def cmd_scherm(base, patch, rand=2, drempel=8):
    wb, hb, rb = lees_png(base)
    wp, hp, rp = lees_png(patch)
    A = schaal_naar_256x224(wb, hb, rb)
    B = schaal_naar_256x224(wp, hp, rp)
    pos = verschil(A, B, drempel=drempel)
    bboxes = [v for _, vs in voorspellingen() for v in vs]
    binnen = [p for p in pos if in_bbox(p, bboxes, rand)]
    buiten = [p for p in pos if not in_bbox(p, bboxes, rand)]
    # cluster de buitenste pixels op 8x8-tegelraster, dat is wat er toe doet
    rast = sorted({"tegel %d,%d" % (p[0] // 8, p[1] // 8) for p in buiten})
    print("=== emulatorScreenshot-vergelijking ===")
    print("  bron / patched          : %dx%d vs %dx%d" % (wb, hb, wp, hp))
    print("  voorspelde vakken       : %d %s" % (len(bboxes), bboxes[:4]))
    print("  pixels veranderd        : %d (drempel %d, rand %d px)" % (len(pos), drempel, rand))
    print("  binnen de voorspelling  : %d" % len(binnen))
    print("  BUITEEN de voorspelling : %d" % len(buiten))
    print("  8x8-vakjes erbuiten     : %d %s" % (len(rast), rast[:8]))
    if buiten:
        ys = [p[1] for p in buiten]
        xs = [p[0] for p in buiten]
        print("  bbox van het onverwachte: [%d, %d, %d, %d]" % (min(xs), min(ys), max(xs), max(ys)))
        Path(UIT / "emulator_onverwacht.png").write_bytes(_markeer(A, B, buiten))
        print("  -> gemarkeerd in extracted/assets/battle/emulator_onverwacht.png")
    ok = not buiten
    print("  oordeel                 :", "OK — elke verandering blijft binnen de aangepaste sprite-tegels"
          if ok else "AFGEKEURD — veranderingen buiten de voorspelde tegels")
    return ok


def _markeer(A, B, pos):
    import struct, zlib
    buf = bytearray(A)
    for (x, y) in pos:
        i = (y * 256 + x) * 3
        buf[i], buf[i + 1], buf[i + 2] = 255, 40, 40
    raw = b"".join(b"\x00" + bytes(buf[y * 768:(y + 1) * 768]) for y in range(224))

    def ch(tag, data):
        c = tag + data
        return struct.pack(">I", len(data)) + c + struct.pack(">I", zlib.crc32(c) & 0xffffffff)
    return (b"\x89PNG\r\n\x1a\n" + ch(b"IHDR", struct.pack(">IIBBBBB", 256, 224, 8, 2, 0, 0, 0))
            + ch(b"IDAT", zlib.compress(raw)) + ch(b"IEND", b""))


def cmd_zelftest():
    """bewijst dat de toets zelf werkt — géén stub: gelijke invoer moet 0 outside geven,
    een ingebrachte wijziging erbuiten moet de toets die laten zien."""
    from battle_swap import load_dump, render
    from rom_sprite_patch import DUMP
    d = load_dump(DUMP)
    A, _ = render(d)
    B = bytearray(A)
    # voorspelde verandering: nagels in de bbox van de stream-patch
    rij = [r for r in json.loads(SNAP.read_text()) if "stream" in r["rom"]][0]
    bb = (rij.get("obj_vakken") or [rij["bbox_van_de_verandering"]])[0]
    for y in range(bb[1], bb[3] + 1):
        for x in range(bb[0], bb[2] + 1):
            i = (y * 256 + x) * 3
            B[i] = (B[i] + 60) & 255
    # en een ingebrachte fout erbuiten (te hoog, op x=200 y=40)
    i = (40 * 256 + 200) * 3
    B[i + 1] = 255
    Path("/tmp/ev_a.png").write_bytes(_schrijf(A))
    Path("/tmp/ev_b.png").write_bytes(_schrijf(bytes(B)))
    print("--- zelftest van de vergelijker (verwacht: 1 buiten, bbox van het onverwachte = [200,40,200,40]) ---")
    ok = cmd_scherm("/tmp/ev_a.png", "/tmp/ev_b.png")
    print("--- zelftest 2: identieke frames (verwacht: 0 pixels veranderd) ---")
    Path("/tmp/ev_c.png").write_bytes(_schrijf(A))
    ok2 = cmd_scherm("/tmp/ev_a.png", "/tmp/ev_c.png")
    print("\nzelftest:", "OK" if (not ok and ok2) else "FAAL — de vergelijker detecteert de ingebrachte fout niet")
    return not ok and ok2


def _schrijf(rgb):
    import struct, zlib
    raw = b"".join(b"\x00" + rgb[y * 768:(y + 1) * 768] for y in range(224))

    def ch(tag, data):
        c = tag + data
        return struct.pack(">I", len(data)) + c + struct.pack(">I", zlib.crc32(c) & 0xffffffff)
    return (b"\x89PNG\r\n\x1a\n" + ch(b"IHDR", struct.pack(">IIBBBBB", 256, 224, 8, 2, 0, 0, 0))
            + ch(b"IDAT", zlib.compress(raw)) + ch(b"IEND", b""))


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a or a[0] == "verwacht":
        cmd_verwacht()
    elif a[0] == "scherm":
        cmd_scherm(a[1], a[2], int(a[a.index("--rand") + 1]) if "--rand" in a else 2,
                   int(a[a.index("--drempel") + 1]) if "--drempel" in a else 8)
    elif a[0] == "zelftest":
        sys.exit(0 if cmd_zelftest() else 1)
    else:
        print(__doc__)
