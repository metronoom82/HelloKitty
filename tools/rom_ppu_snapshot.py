#!/usr/bin/env python3
"""rom_ppu_snapshot.py — headless verificatie van een gepatchte ROM via de eigen
data-route van de game: ROM -> $03-decode / tegelbank -> VRAM -> OBJ-composiet.

WAT HET WEL bewijst: de bytes die we in de ROM schrijven, komen door de
dezelfde decodeer- en uploadstap die tools/extract_sprites.py en
tools/battle_swap.py al gebruiken, in hetzelfde VRAM-adres terecht, en de
OBJ-laag van het gevechtsbeeld verandert daardoor op precies de verwachte
plekken — en nergens anders.

WAT HET NIET is: een emulator-snapshot. De CPU (die beslist WANNEER een module
geladen wordt) en de PPU-timing draaien hier niet; in deze sandbox is geen SNES-
core beschikbaar (geen binaire, en de npm-`emulators`-paketten streamen hun cores
vanuit een CDN dat hier niet bereikbaar is). Zie tools/rom_controlelijst.py voor
de checksummanifest die een echte emulatorrun vergelijkbaar maakt.

  python3 tools/rom_ppu_snapshot.py              # -stream en -reskin tegen de bron
  python3 tools/rom_ppu_snapshot.py <rom.sfc>    # één specifiek ROM-bestand
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import lz03                                          # noqa: E402
from battle_swap import load_dump, render  # noqa: E402
from battle_compose import write_png  # noqa: E402
from rom_sprite_patch import (BANK_A, BANK_E, DUMP, TILE, cgram, locate,  # noqa: E402
                              used_tiles, ROM)

UIT = ROOT / "extracted" / "assets" / "battle"


def vram_uit_rom(rom_bytes, tiles, bank_map, stream_map):
    """Herbouw de VRAM-tegels zoals het spel ze zou krijgen uit DEZE ROM."""
    out = {}
    for t in tiles:
        if t in bank_map:
            o = bank_map[t][0]
            out[t] = rom_bytes[o:o + TILE]
        elif t in stream_map:
            foff, koff = stream_map[t]
            data = lz03.dec_lz(rom_bytes[foff:])
            out[t] = data[koff:koff + TILE]
        else:
            out[t] = None
    return out


def stream_index(rom_bytes, needed, vram):
    """Waar zit een niet-bank-tegel in de $03-blobs? -> {tile: (blob-fileoffset-range, koff)}"""
    hits = {}
    for b in lz03.blob_list(rom_bytes):
        if b["subtype"] != 1:
            continue
        foff = b["file_offset"]
        data = lz03.dec_lz(rom_bytes[foff:])
        for t in needed:
            pat = vram[0x8000 + t * TILE: 0x8000 + t * TILE + TILE]
            if not any(pat):
                continue
            k = data.find(pat)
            if k != -1 and k % TILE == 0 and t not in hits:
                hits[t] = (foff, k)
    return hits


def delers(sp, vram, tiles):
    """Welke OBJ-sprites refereren deze tegels? -> blast radius van de patch."""
    out = []
    for t in tiles:
        for s in sp:
            if not s.get("tile") or not (s.get("size") or {}).get("w"):
                continue
            n = s["size"]["w"] // 8
            ref = {s["tile"] + tx + ty * 16 for ty in range(n) for tx in range(n)}
            if t in ref:
                out.append({"tile": "0x%04X" % t, "x": s["x"], "y": s["y"],
                            "pal": s.get("palette"), "grootte": s["size"]["w"]})
    return out


def obj_vakken(sp, gewijzigde_tiles):
    """Rechthoeken van alle OBJ-slots die een gewijzigde tegel referencieren.
    Eén grote bbox is een te zwakke eis: twee ruggen aan weerszijden van het scherm
    vallen dan in één box. De unie van de slot-rechthoeken is wat er wél mag wijzigen."""
    vak = []
    for s in sp:
        if not s.get("tile") or not (s.get("size") or {}).get("w"):
            continue
        m = max(1, s["size"]["w"] // 8)
        ref = {s["tile"] + tx + ty * 16 for ty in range(m) for tx in range(m)}
        if ref & set(gewijzigde_tiles):
            y = s["y"] - 256 if s["y"] > 240 else s["y"]
            n = s["size"]["w"]
            vak.append([s["x"], y, s["x"] + n - 1, y + n - 1])
    # voeg overlappende boxen samen tot een minimale lijst
    vak.sort()
    for k in range(len(vak) - 1, 0, -1):
        a, b = vak[k - 1], vak[k]
        if a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]:
            vak[k - 1] = [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]
            del vak[k]
    return vak


def vergelijk(label, rom_bytes, dump, basis):
    """`basis` = de ONAANGERADE ROM (bepaalt de locaties), `rom_bytes` = de patch.
    De locaties mogen niet uit de patch zelf komen: een tegel die we vervangen hebben,
    is in de patch immers juist niet meer te vinden — dan meet je 0 verschil."""
    sp, vram = dump["sprites"], bytearray(dump["vram"])
    per = used_tiles(sp, vram)
    tiles = sorted(per.get(4, set()) | per.get(5, set()))
    bank_b = basis[BANK_A:BANK_E]
    bank_map, onzicht = {}, []
    for t in tiles:
        pat = vram[0x8000 + t * TILE: 0x8000 + t * TILE + TILE]
        if not any(pat):
            continue
        i = bank_b.find(pat)
        if i != -1 and i % TILE == 0:
            bank_map[t] = [BANK_A + i]
        else:
            onzicht.append(t)
    smap = dict(stream_index(basis, set(onzicht), vram))

    # wat het spel vandaag uit de ROM haalt, vs. wat DEZE patch oplevert
    orig = vram_uit_rom(basis, sorted(set(bank_map) | set(smap)), bank_map, smap)
    nieuw = vram_uit_rom(rom_bytes, sorted(orig), bank_map, smap)

    gelijk, gewijzigd, onbekend = [], [], []
    for t in sorted(orig):
        if nieuw[t] is None:
            onbekend.append(t)
        elif nieuw[t] == orig[t]:
            gelijk.append(t)
        else:
            gewijzigd.append(t)

    v_nieuw = bytearray(vram)
    for t in gewijzigd:
        v_nieuw[0x8000 + t * TILE:0x8000 + t * TILE + TILE] = nieuw[t]
    d2 = dict(dump)
    d2["vram"] = v_nieuw
    a, n_a = render(dump)
    b, n_b = render(d2)
    write_png(str(UIT / ("snapshot_%s_orig.png" % label)), 256, 224, a)
    write_png(str(UIT / ("snapshot_%s_patch.png" % label)), 256, 224, b)
    px = _verschil(a, b, obj_vakken(sp, gewijzigd))
    rapport = {
        "rom": label,
        "vechter_tiles_in_use": len(tiles),
        "via_tegelbank": len(bank_map), "via_$03_stream": len(smap),
        "tiles_wijzigden": len(gewijzigd),
        "tiles_pixel_identiek": len(gelijk),
        "obj_pixels_veranderd": px["verschil"],
        "bbox_van_de_verandering": px["bbox"],
        "buiten_de_voorspelde_obj_vakken": px["buiten"],
        "aantal_voorspelde_obj_vakken": len(px["vakken"]),
        "obj_vakken": px["vakken"],
        "voorbeeld_onvoorspelde_pixels": px["onvoorspelde_pixels"],
        "OBJ-sprites_getekend": "%d -> %d" % (n_a, n_b),
        "delers_van_de_gewijzigde_tiles": delers(sp, vram, gewijzigd),
    }
    print("=== %s ===" % label)
    for k, v in rapport.items():
        if k != "delers_van_de_gewijzigde_tiles":
            print("  %-28s %s" % (k, v))
    print("  %-28s %d OBJ-slots delen de gewijzigde tiles:" % ("delers", len(rapport["delers_van_de_gewijzigde_tiles"])))
    for d in rapport["delers_van_de_gewijzigde_tiles"]:
        print("      tegel %s in sprite x=%d y=%d pal=%s (%d px)" % (
            d["tile"], d["x"], d["y"], d["pal"], d["grootte"]))
    return rapport


def _verschil(A, B, vakken=()):
    """Aantel veranderde pixels, plus hoeveel davon OUTSIDE de voorspelde
    OBJ-slot-rechthoeken vallen. De rechthoekentoets is sterker dan één bbox:
    twee ruggen aan weerszijden van het scherm zitten in één bbox, maar niet in
    dezelfde voorspelde vakken."""
    W, H = 256, 224
    n = buiten = 0
    x0, y0, x1, y1 = W, H, -1, -1
    voor = []
    for y in range(H):
        for x in range(W):
            i = (y * W + x) * 3
            if A[i:i + 3] == B[i:i + 3]:
                continue
            n += 1
            x0, y0 = min(x0, x), min(y0, y)
            x1, y1 = max(x1, x), max(y1, y)
            in_vak = any(v[0] <= x <= v[2] and v[1] <= y <= v[3] for v in vakken)
            if not in_vak:
                buiten += 1
                voor.append((x, y))
    return {"verschil": n, "bbox": [x0, y0, x1, y1] if n else None, "buiten": buiten,
            "vakken": list(vakken), "onvoorspelde_pixels": voor[:40]}


def bewijs(rows):
    """bewijsbeeld: origineel vs gepatcht per ROM, bbox geel omkaderd. Requires PIL;
    zonder PIL wordt het overgeslagen (de PNG's per ROM zijn er dan alsnog)."""
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        print("PIL niet beschikbaar — samengevoegd bewijsbeeld overgeslagen")
        return
    cellen = []
    for r in rows:
        st = r["rom"]
        try:
            a = Image.open(str(UIT / ("snapshot_%s_orig.png" % st))).convert("RGB")
            b = Image.open(str(UIT / ("snapshot_%s_patch.png" % st))).convert("RGB")
        except OSError:
            continue
        F = 3
        a, b = a.resize((a.width * F, a.height * F), Image.NEAREST), b.resize((b.width * F, b.height * F), Image.NEAREST)
        strip = Image.new("RGB", (a.width * 2 + 12, a.height + 38), (18, 18, 24))
        strip.paste(a, (0, 30)); strip.paste(b, (a.width + 12, 30))
        d = ImageDraw.Draw(strip)
        bb = r.get("bbox_van_de_verandering")
        if bb:
            for x0 in (0, a.width + 12):
                d.rectangle([x0 + bb[0] * F, 30 + bb[1] * F, x0 + bb[2] * F, 30 + bb[3] * F],
                            outline=(255, 210, 50), width=2)
        # groen = de echte voorspelling: de rechthoeken van de OBJ-slots zelf
        for v in r.get("obj_vakken", []):
            for x0 in (0, a.width + 12):
                d.rectangle([x0 + v[0] * F, 30 + v[1] * F, x0 + v[2] * F, 30 + v[3] * F],
                            outline=(99, 230, 165), width=1)
        d.text((4, 6), "%-40s %d tegels | %d OBJ-pixels | buiten de %d voorspelde OBJ-vakken: %d"
               % (st, r["tiles_wijzigden"], r["obj_pixels_veranderd"],
                  r.get("aantal_voorspelde_obj_vakken", 0),
                  r.get("buiten_de_voorspelde_obj_vakken", -1)), fill=(255, 255, 255))
        d.text((4, a.height + 18), "originele ROM", fill=(255, 140, 140))
        d.text((a.width + 16, a.height + 18), "gepatchte ROM", fill=(99, 230, 165))
        cellen.append(strip)
    if not cellen:
        return
    B = max(c.width for c in cellen), sum(c.height + 12 for c in cellen)
    out = Image.new("RGB", B, (10, 10, 14)); y = 0
    for c in cellen:
        out.paste(c, (0, y)); y += c.height + 12
    out.save(str(UIT / "rom_ppu_bewijs.png"))
    print("-> extracted/assets/battle/rom_ppu_bewijs.png  (%dx%d)" % B)


if __name__ == "__main__":
    # argumenten: --rom <bestand...> en --dump <dumpdir...>; zonder args de bekende patches.
    # Meerdere framedumps zijn geen luxe: het PPU-regime wisselt per animatiefase, dus één
    # frame kan een patch "netjes" laten lijken terwijl een ander frame buiten de sprite verandert.
    A = sys.argv[1:]

    def vlag(naam):
        """Alle waarden na elke herhaling van <naam>, tot de volgende vlag; ook 'a,b' gesplitst."""
        out, actief = [], False
        for x in A:
            if x.startswith("--"):
                actief = (x == naam)
                continue
            if actief:
                out += [y for y in x.split(",") if y]
        return out
    dirs = vlag("--dump") or [DUMP.name]
    frames = []
    for d in dirs:
        q = Path(d)
        if not q.is_absolute():
            q = ROOT / "extracted" / "assets" / "battle" / q
        frames.append(q)
    doelen = vlag("--rom") or [str(ROM.parent / (ROM.stem + s + ".sfc"))
                                for s in ("-stream", "-reskin", "-bundel")
                                if (ROM.parent / (ROM.stem + s + ".sfc")).exists()]
    basis = ROM.read_bytes()
    rows = []
    for fp in frames:
        dump = load_dump(fp)
        for d in doelen:
            q = Path(d)
            if not q.exists():
                print("overgeslagen (bestaat niet): %s" % q)
                continue
            rows.append(vergelijk("%s@%s" % (q.stem, fp.name), q.read_bytes(), dump, basis))
    if not rows:
        sys.exit("geen enkele ROM/dump-found — rapport NIET overschreven "
                 "(gebruik --rom rom/<bestand> en --dump dump3)")
    invent = ROOT / "inventory"
    invent.mkdir(parents=True, exist_ok=True)
    (invent / "rom_ppu_snapshot.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False) + "\n")
    print("\n-> inventory/rom_ppu_snapshot.json  (%d metingen over %d frames)" % (len(rows), len(frames)))
    bewijs(rows)
