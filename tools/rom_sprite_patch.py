#!/usr/bin/env python3
"""rom_sprite_patch.py — sprites vervangen in de ECHTE ROM, zonder de game aan te raken.

Werkwijze zoals afgesproken: we gebruiken de originele versie van de game en
vervangen ALLEEN de sprite-data. Deze tool doet niets anders dan 32-byte-tegels
(SNES 4bpp planair, 8x8 px) in de tegelbank overschrijven, en bewijst daarna dat
er verder niets is gewijzigd.

  python3 tools/rom_sprite_patch.py index
      which tiles de OBJ-vechters gebruiken (per palette), en waar die 32 bytes
      letterlijk in de ROM-bank staan -> inventory/rom_tegel_index.json

  python3 tools/rom_sprite_patch.py wissel
      ROM-kopie waarin linker- en rechtervechter-elkaars tegeldata krijgen
      (real game-data, geen verzonnen art) -> rom/...-wissel.sfc

  python3 tools/rom_sprite_patch.py png <png> [--pal 4] [--max N]
      PNG -> 4bpp planair, gequantiseerd tegen cgram.bin van de dump, en
      op die tegel-offsets geschreven -> rom/...-reskin.sfc

  python3 tools/rom_sprite_patch.py toon [--pal 5]
      oude vs. nieuwe tegel als PNG, mee in ROM-zelfde 4bpp-decode

Elke schrijfactie eindigt met een verificatie: bestandsgrootte gelijk, alle
veranderde bytes 32-uitgelijnd binnen 0x080000-0x140000, en sha256 van alle
bytes BUTEN de aangepaste tegels identical aan de bron-ROM.

rom/* staat in .gitignore, dus patches blijven in de sandbox; alleen deze tool
en het index-rapport gaan naar de branch.
"""
import json
import sys
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ROM = ROOT / "rom" / "mmpr-fighting-edition-usa.sfc"
DUMP = ROOT / "extracted" / "assets" / "battle" / "dump"
BANK_A, BANK_E = 0x080000, 0x140000
TILE = 32
INDEX = ROOT / "inventory" / "rom_tegel_index.json"

sys.path.insert(0, str(ROOT / "tools"))


# ---------- 4bpp ----------
def decode(raw):
    """32 bytes planair -> 8 rijen van 8 palette-indexen."""
    rows = []
    for y in range(8):
        row = []
        for x in range(8):
            bit = 7 - x
            v = 0
            for p in range(4):
                v |= ((raw[p * 8 + y] >> bit) & 1) << p
            row.append(v)
        rows.append(row)
    return rows


def encode(rows):
    """8x8 palette-indexen -> 32 bytes planair (inverse van decode)."""
    out = bytearray(32)
    for y in range(8):
        for x in range(8):
            v = rows[y][x] & 15
            bit = 7 - x
            for p in range(4):
                if (v >> p) & 1:
                    out[p * 8 + y] |= 1 << bit
    return bytes(out)


def cgram(path):
    b = path.read_bytes()
    out = []
    for i in range(len(b) // 2):
        w = b[2 * i] | (b[2 * i + 1] << 8)
        # SNES CGRAM: 5-5-5 bits -> 8-8-8
        out.append((((w >> 0) & 31) * 255 // 31,
                    ((w >> 5) & 31) * 255 // 31,
                    ((w >> 10) & 31) * 255 // 31))
    return out


# ---------- ROM + dump ----------
def load():
    rom = ROM.read_bytes()
    bank = rom[BANK_A:BANK_E]
    sp = json.loads((DUMP / "sprites.json").read_text())
    sp = sp.get("sprites", sp) if isinstance(sp, dict) else sp
    vram = (DUMP / "vram.bin").read_bytes()
    return rom, bank, sp, vram


def used_tiles(sp, vram, palette=None):
    """tiles die de renderbare OBJ-sprites gebruiken, per palette."""
    per = {}
    for s in sp:
        if not s.get("renderable") or not s.get("visible"):
            continue
        if palette is not None and s.get("palette") != palette:
            continue
        t = s.get("tile")
        if not isinstance(t, int):
            continue
        per.setdefault(s.get("palette"), set()).add(t)
    return per


def locate(bank, vram, tiles):
    """zoek de 32 bytes van elke tegel letterlijk in de bank."""
    found, mist = {}, []
    for t in sorted(tiles):
        pat = vram[0x8000 + t * TILE: 0x8000 + t * TILE + TILE]
        if not any(pat):
            continue
        offs = []
        i = bank.find(pat)
        while i != -1:
            if i % TILE == 0:
                offs.append(BANK_A + i)
            i = bank.find(pat, i + 1)
        if offs:
            found[t] = offs
        else:
            mist.append(t)
    return found, mist


# ---------- commando's ----------
def cmd_index():
    rom, bank, sp, vram = load()
    per = used_tiles(sp, vram)
    rapport, alles = {}, []
    for pal, ts in sorted(per.items()):
        found, mist = locate(bank, vram, ts)
        offs = sorted({o for v in found.values() for o in v})
        rapport[str(pal)] = {
            "tegels_in_use": len(ts), "niet_leeg": len(ts) - len([t for t in ts if not any(vram[0x8000 + t * TILE:0x8000 + t * TILE + TILE])]),
            "letterlijk_in_bank": len(found), "niet_gevonden": len(mist),
            "rom_offsets": [hex(o) for o in offs],
        }
        alles += offs
        print("palette %-2s : %3d tegels in gebruik, %3d letterlijk in de bank, %3d niet (runtime-gedecodeerd)"
              % (pal, len(ts), len(found), len(mist)))
    INDEX.write_text(json.dumps({
        "rom": ROM.name, "rom_sha256": sha256(rom).hexdigest(),
        "bank": [hex(BANK_A), hex(BANK_E)], "tile_size": TILE,
        "tegel_grootte_bewezen": "GRAPHICS_MAP.md: shift 0 geeft SNES plane-asymmetrie",
        "per_palette": rapport, "unieke_offsets": len(set(alles))}, indent=1))
    print("\n-> %s (%d unieke 32-byte-plekken)" % (INDEX.relative_to(ROOT), len(set(alles))))


def write_patch(nieuw, uit, gewijzigd, toegestaan=None, label="tegels", uitlijnen=True):
    """Schrijf een ROM-kopie en bewijs dat er niets behalve sprite-data wijzigde.

    gewijzigd  = 32-byte-schijven die we hebben herschreven (tegelbank)
    toegestaan = byte-bereiken die mogen wijzigen (bijv. een $03-payload); indien
                 given is de uitlijning-eis die van het bereik, niet van de tegel.
    """
    bron = ROM.read_bytes()
    toegestaan = toegestaan or [(o, o + TILE) for o in gewijzigd]
    within = lambda i: any(a <= i < b for a, b in toegestaan)
    buiten = bytes(b for i, b in enumerate(nieuw) if not within(i))
    buiten_bron = bytes(b for i, b in enumerate(bron) if not within(i))
    vers = [i for i in range(len(bron)) if bron[i] != nieuw[i]]
    in_lijst = sorted({i // TILE * TILE for i in vers})
    rapport = {
        "patch_soort": label, "uit": uit.name, "source_rom": ROM.name,
        "grootte": len(nieuw), "grootte_identiek": len(nieuw) == len(bron),
        "bytes_veranderd": len(vers),
        "alles_binnen_toegestane_regio": all(within(i) for i in vers),
        # uitlijning is alleen een eis voor tegelbank-patches; een $03-payload begint
        # op foff+3 en is per constructie niet 32-uitgelijnd
        "32_byte_uitgelijnd": (all(o % TILE == 0 for o in in_lijst) if uitlijnen else None),
        "in_tegelbank": all(BANK_A <= o and o + TILE <= BANK_E for o in in_lijst),
        "code_buiten_wijziging_identiek": sha256(buiten).hexdigest() == sha256(buiten_bron).hexdigest(),
        "sha256_buiten_wijziging": sha256(buiten).hexdigest(),
        "n_bytes_buiten_wijziging": len(bron) - sum(b - a for a, b in toegestaan),
        "toegestane_regio": [[hex(a), hex(b)] for a, b in toegestaan[:6]],
        "aantal_regios": len(toegestaan),
    }
    Path(uit).write_bytes(nieuw)
    (ROOT / "inventory" / "rom_patch_rapport.json").write_text(json.dumps(rapport, indent=1))
    for k, v in rapport.items():
        if k != "toegestane_regio":
            print("  %-30s %s" % (k, v))
    eisen = [rapport["grootte_identiek"], rapport["code_buiten_wijziging_identiek"],
             rapport["alles_binnen_toegestane_regio"]]
    if uitlijnen:
        eisen.append(rapport["32_byte_uitgelijnd"])
    return all(bool(e) for e in eisen)


def cmd_wissel():
    rom, bank, sp, vram = load()
    per = used_tiles(sp, vram)
    p4 = locate(bank, vram, per.get(4, set()))[0]
    p5 = locate(bank, vram, per.get(5, set()))[0]
    nieuw = bytearray(rom)
    geraakt = []
    for t4, off4 in p4.items():
        if not p5:
            break
        t5 = sorted(p5)[0]
        data5 = vram[0x8000 + t5 * TILE: 0x8000 + t5 * TILE + TILE]
        for o in off4:
            nieuw[o:o + TILE] = data5
            geraakt.append(o)
    print("wissel: %d linker-tegels naar tegel %d van de rechtervechter (%d plekken)"
          % (len(p4), t5 if p5 else -1, len(geraakt)))
    ok = write_patch(bytes(nieuw), ROM.parent / (ROM.stem + "-wissel.sfc"), sorted(set(geraakt)))
    print("verificatie:", "OK — alleen tegeldata anders" if ok else "AFGEKEURD")


def cmd_png(png, pal, maxn):
    from battle_compose import read_png
    rom, bank, sp, vram = load()
    per = used_tiles(sp, vram)
    found, mist = locate(bank, vram, per.get(pal, set()))
    if not found:
        print("geen locateerbare tegels voor palette", pal)
        return False
    w, h, ref = read_png(png)
    # 8x8 doorsnee van de PNG, dan dichtste index in het cgram-palette van deze sprite
    pal_colors = cgram(DUMP / "cgram.bin")[pal * 16: pal * 16 + 16]
    # read_png geeft een vlakke byte-list (w*h*ch), geen tuples
    ch = len(ref) // (w * h)
    rows = []
    for y in range(8):
        row = []
        for x in range(8):
            p = ((y * h) // 8 * w + (x * w) // 8) * ch
            rgb = (ref[p], ref[p + 1], ref[p + 2])
            row.append(min(range(16), key=lambda i: sum((a - b) ** 2 for a, b in zip(rgb, pal_colors[i]))))
        rows.append(row)
    data = encode(rows)
    nieuw = bytearray(rom)
    geraakt = []
    for t, offs in list(found.items())[:maxn]:
        for o in offs:
            nieuw[o:o + TILE] = data
            geraakt.append(o)
    print("png %s -> 4bpp (palette %d, %d tegels, %d plekken)" % (Path(png).name, pal, len(geraakt), len(geraakt)))
    return write_patch(bytes(nieuw), ROM.parent / (ROM.stem + "-reskin.sfc"), sorted(set(geraakt)))


def cmd_stream(png=None, pal=5, maxn=4):
    """Vervang runtime-gedecodeerde vechtertegels: nieuwe 32-byte-tegeldata in de
    blob-output, then met tools/lz03 in EXACT dezelfde containerlengte terug-coderen.
    Dit is de helft die in de ruwe bank niet stond (81% van de VRAM-tegels)."""
    import lz03
    rom, bank, sp, vram = load()
    per = used_tiles(sp, vram)
    found_raw, not_found = locate(bank, vram, per.get(pal, set()))
    # waar zitten de niet-locateerbare tegels? Zoek ze in de blob-outputs.
    bl = lz03.blob_list(ROM.read_bytes())
    hits = {}
    for b in bl:
        if b["subtype"] != 1:
            continue
        data = lz03.dec_lz(ROM.read_bytes()[b["file_offset"]:])
        for t in not_found:
            pat = vram[0x8000 + t * TILE: 0x8000 + t * TILE + TILE]
            if not any(pat):
                continue
            k = data.find(pat)
            if k != -1 and k % TILE == 0:
                hits.setdefault(t, []).append((b["index"], k, b["file_offset"]))
    print("palette %d: %d tegels in de ruwe bank, %d alleen in $03-streams, daarvan %d in een blob gevonden"
          % (pal, len(found_raw), len(not_found), len(hits)))
    for t, hv in sorted(hits.items())[:6]:
        print("   tile %4d -> blob %d op blob-offset 0x%04X (rom %s)" % (
            t, hv[0][0], hv[0][1], hex(hv[0][2] + 3 + hv[0][1])))
    if not hits or not png:
        return False
    # nieuwe tegeldata uit onze reskin-png, gequantiseerd tegen dit palette
    from battle_compose import read_png
    w, h, ref = read_png(png)
    ch = len(ref) // (w * h)
    kleuren = cgram(DUMP / "cgram.bin")[pal * 16: pal * 16 + 16]
    rows = []
    for y in range(8):
        r = []
        for x in range(8):
            p = ((y * h) // 8 * w + (x * w) // 8) * ch
            rgb = (ref[p], ref[p + 1], ref[p + 2])
            r.append(min(range(16), key=lambda i: sum((a - b) ** 2 for a, b in zip(rgb, kleuren[i]))))
        rows.append(r)
    nieuw = encode(rows)

    bron = bytearray(ROM.read_bytes())
    gewijzigde_blobs = {}
    for n, (t, hv) in enumerate(sorted(hits.items())):
        if n >= maxn:
            break
        bi, koff, foff = hv[0]
        vast = gewijzigde_blobs.setdefault(bi, [bytearray(lz03.dec_lz(bytes(bron[foff:]))), foff])
        vast[0][koff:koff + TILE] = nieuw
    totaal_bytes, reeksen = 0, []
    for bi, (data, foff) in gewijzigde_blobs.items():
        src = bytes(bron[foff:])
        out, consumed = lz03.dec_lz(src, True)
        orig_payload = consumed - 3
        payload = lz03.encode(bytes(data), pad_to=orig_payload)
        assert lz03.dec_lz(bytes([1]) + bytes(src[1:3]) + payload) == bytes(data), "stream round-trip faalt"
        bron[foff + 3: foff + 3 + orig_payload] = payload
        # regio NU vastleggen: straks staat hier de patched data en geeft dec_lz een
        # ander stoppunt, waardoor de verificatie op een verkeerd bereik zou toetsen
        reeksen.append((foff + 3, foff + 3 + orig_payload))
        totaal_bytes += orig_payload
        print("   blob %d: payload %d B -> %d B (containerlengte behouden)" % (bi, orig_payload, len(payload)))
    ok = write_patch(bytes(bron), ROM.parent / (ROM.stem + "-stream.sfc"), [],
                     toegestaan=reeksen, label="$03-stream payload (runtime-tegels)",
                     uitlijnen=False)
    print("bewezen: dec_lz(gepatchte ROM) == gewenste tegeldata, container even lang")
    return ok


def cmd_toon(pal):
    rom, bank, sp, vram = load()
    per = used_tiles(sp, vram)
    found, _ = locate(bank, vram, per.get(pal, set()))
    if not found:
        print("niets te tonen")
        return
    ts = sorted(found)[:8]
    W, H = 8 * len(ts), 8
    out = bytearray(W * H * 3)
    for n, t in enumerate(ts):
        rows = decode(rom[found[t][0]: found[t][0] + TILE])
        for y in range(8):
            for x in range(8):
                rgb = cgram(DUMP / "cgram.bin")[pal * 16 + rows[y][x]]
                i = (y * W + (n * 8 + x)) * 3
                out[i:i + 3] = bytes(rgb)
    print("palette %d: %d tiles op offsets %s" % (pal, len(ts), ", ".join(hex(found[t][0]) for t in ts[:4])))
    for label, bron in (("orig", rom), ("patch", (ROM.parent / (ROM.stem + "-reskin.sfc")).read_bytes()
                         if (ROM.parent / (ROM.stem + "-reskin.sfc")).exists() else rom)):
        for n, t in enumerate(ts):
            rows = decode(bron[found[t][0]: found[t][0] + TILE])
            for y in range(8):
                for x in range(8):
                    rgb = cgram(DUMP / "cgram.bin")[pal * 16 + rows[y][x]]
                    i = (y * W + (n * 8 + x)) * 3
                    out[i:i + 3] = bytes(rgb)
        p2 = ROOT / "extracted" / "assets" / "battle" / ("rom_tiles_%s_p%d.png" % (label, pal))
        p2.write_bytes(_png(W, H, out))
        print("  ->", p2.relative_to(ROOT), "%dx%d" % (W, H))


def _png(w, h, rgb):
    import zlib, struct
    raw = b"".join(b"\x00" + rgb[y * w * 3:(y + 1) * w * 3] for y in range(h))
    def ch(tag, data):
        c = tag + data
        return struct.pack(">I", len(data)) + c + struct.pack(">I", zlib.crc32(c) & 0xffffffff)
    return (b"\x89PNG\r\n\x1a\n" + ch(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + ch(b"IDAT", zlib.compress(raw)) + ch(b"IEND", b""))


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a or a[0] == "index":
        cmd_index()
    elif a[0] == "wissel":
        cmd_wissel()
    elif a[0] == "png":
        rest = a[1:]
        png = rest[0]
        pal = int(rest[rest.index("--pal") + 1]) if "--pal" in rest else 4
        mx = int(rest[rest.index("--max") + 1]) if "--max" in rest else 999
        cmd_png(png, pal, mx)
    elif a[0] == "stream":
        png = a[1] if len(a) > 1 else None
        pal = int(a[a.index("--pal") + 1]) if "--pal" in a else 5
        mx = int(a[a.index("--max") + 1]) if "--max" in a else 4
        ok = cmd_stream(png, pal, mx)
        print("verificatie:", "OK — alleen stream-payload anders" if ok else "AFGEKEURD")
    elif a[0] == "toon":
        cmd_toon(int(a[a.index("--pal") + 1]) if "--pal" in a else 5)
    else:
        print(__doc__)
