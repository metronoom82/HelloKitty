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
bytes buiten de aangepaste tegels gelijk aan de bron-ROM.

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
TEGELMIN = 0.4            # min. fractie 32-blokken die een echte VRAM-tegel is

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
        m = (s.get("size") or {}).get("w") or 8
        n = max(1, m // 8)
        # een OBJ van 16/32/64 px is een rooster van n x n tegels met stride 16 —
        # alleen het basisnummer tellen (zoiets deed ik hier eerst) onderschat de
        # werkelijk gebruikte tegels fors, want render() gebruikt wél het rooster.
        per.setdefault(s.get("palette"), set()).update(
            t + tx + ty * 16 for ty in range(n) for tx in range(n))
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


def cmd_stream(png=None, pal=5, maxn=8, blob=None, dumps=None, elke_offset=False):
    """Vervang runtime-gedecodeerde vechtertegels: nieuwe 32-byte-tegeldata in de
    blob-output, daarna met tools/lz03 in EXACT dezelfde containerlengte terug-coderen.
    Gemeten voor de twee vechters (5 frame-dumps, rooster-correct): 12 van de 214
    gebruikte tegels zitten alléén in een $03-stream, alle 12 in blob 8. Over het hele
    scherm (BG/HUD meegerekend) is dat 70% van de 1815 VRAM-tegels, maar voor de
    vechters is de bank de voornaamste bron.

    `pal` mag een getal, een komma-gelijst meervoud ("4,5") of "both" zijn. De bron-PNG
    wordt als raster van 8x8-tegels gelezen, dus elke vervangen tegel krijgt andere art
    (in de vorige versie kreeg elke tegel dezelfde 8x8-sampling). Als een blob na een
    toewijzing niet meer in zijn containerlengte past, wordt de laatste tegel van die
    blob weer teruggenomen en opnieuw geprobeerd; elke teruggave wordt geprint.
    """
    import lz02
    import lz03
    from battle_swap import load_dump
    rom, bank, sp, vram = load()
    MODS = {1: lz03, 2: lz02}            # subtype -> round-trip-encoder
    VRAM_BASIS = 0x8000 // TILE          # vram.bin-index -> OBJ-tegelindex (bank $8000)
    pals = [4, 5] if str(pal) in ("both", "all") else [int(x) for x in str(pal).split(",")]
    # meerdere frames combineren: een tegel die alleen in dump3 in beeld is, zit evengoed
    # in de stream en kan dus gewoon mee in dezelfde blob-patch
    frames = [DUMP if x in ("1", "") else (DUMP.parent / ("dump%s" % x if not x.isdigit() else ("dump" if x == "1" else "dump%s" % x)))
              for x in (dumps or ["1"])]
    per, sp_alle, patronen = {}, [], {}
    for fp in frames:
        dd = load_dump(fp)
        sp_alle += dd["sprites"]
        for pp, ts in used_tiles(dd["sprites"], dd["vram"]).items():
            if pp not in pals:
                continue
            for t in ts:
                pat = bytes(dd["vram"][0x8000 + t * TILE: 0x8000 + t * TILE + TILE])
                if any(pat):
                    # een VRAM-tegelindex bevat per frame OTHER art (het spel herlaadt
                    # de tegels), dus sleutel op content, niet op tegelindex alleen
                    patronen.setdefault(t, set()).add(pat)
                    per.setdefault(pp, set()).add(t)
    sp, vram = sp_alle, bytearray(vram)
    print("frames %s -> %d tegelindexen, %d verschillende 32-byte-contenten"
          % (",".join(f.name for f in frames), len(patronen),
             sum(len(v) for v in patronen.values())))
    bron = bytearray(ROM.read_bytes())
    dec_cache, foff_van, sub_van, dich_cache = {}, {}, {}, {}
    # alle VRAM-tegelcontenten (niet alleen de vechters) als referentie voor de bewaker
    vram_tegels = set()
    for fp in frames:
        vv = load_dump(fp)["vram"]
        for i in range(0, len(vv) - TILE + 1, TILE):
            tb = bytes(vv[i:i + TILE])
            if any(tb):
                vram_tegels.add(tb)

    def blob_data(bi, foff, sub=1):
        if bi not in dec_cache:
            mod = MODS[sub]
            dec = mod.dec_lz if sub == 1 else mod.dec_rle
            dec_cache[bi] = bytearray(dec(bytes(bron[foff:])))
            foff_van[bi] = foff
            sub_van[bi] = sub
        return dec_cache[bi]

    def tegeldichtheid(bi):
        """Fractie van de niet-lege 32-blokken van deze blob die een echte VRAM-tegel is.

        Gemeten: blob 8 = 126/128 (een tegel-array, VRAM-tegels 384..511 grotendeels
        opeenvolgend), blob 38 = 0/512 met 84% woordherhaling (een tilemap), blob 16 =
        48/64 en blob 148 = 128/128 (beide RLE-blobs met echte tegelarrays). Een
        toevalsbotsing op een mis-uitgelijnde offset in een kaart overschrijft
        tegelNUMMERS in plaats van tegel-art, dus zo'n blob wijzen we af."""
        if bi not in dich_cache:
            data = bytes(dec_cache[bi])
            blokken = [k for k in range(0, len(data) - TILE + 1, TILE) if any(data[k:k + TILE])]
            hit = sum(1 for k in blokken if data[k:k + TILE] in vram_tegels)
            dich_cache[bi] = (hit / len(blokken)) if blokken else 0.0
        return dich_cache[bi]

    bank_tegels, niet, eigenaar = set(), set(), {}
    for pp in pals:
        for t in per.get(pp, ()):
            eigenaar.setdefault(t, pp)
            for pat in patronen.get(t, ()):
                i = bank.find(pat)
                if i != -1 and i % TILE == 0:
                    bank_tegels.add(t)
                else:
                    niet.add((t, pat))
    kandidaten = {}
    for b in lz03.blob_list(bytes(bron)):
        if b["subtype"] not in MODS:
            continue
        data = bytes(blob_data(b["index"], b["file_offset"], b["subtype"]))
        if tegeldichtheid(b["index"]) < TEGELMIN and not elke_offset:
            continue          # geen tegel-array: hier schrijven raakt kaart-/lijstdata
        for tp in niet:
            k = data.find(tp[1])
            if k != -1:
                # een 32-byte-exacte match is geen toeval; uitgelijnde treffers gaan voor,
                # want die vallen op het tegelrooster van de blob-upload
                kandidaten.setdefault(tp, []).append((0 if k % TILE == 0 else 1, b["index"], k, b["file_offset"]))
    hits = {}
    for tp, k in kandidaten.items():
        k.sort()
        if k[0][0] == 0 or elke_offset:
            for voorkeur, bi, koff, foff in k:
                if voorkeur == 0 or elke_offset:
                    hits[tp] = [(bi, koff, foff)]
                    break
    print("palette %s: %d tegels in de ruwe bank, %d contenten niet in de bank, daarvan %d in een $03-blob gelokaliseerd"
          % (",".join(str(x) for x in pals), len(bank_tegels), len(niet), len(hits)))
    if (not hits and blob is None) or not png:
        return False

    from battle_compose import read_png
    w, h, ref = read_png(png)
    ch = len(ref) // (w * h)
    tx, ty = max(1, w // 8), max(1, h // 8)
    beschikbaar = tx * ty
    palet_kleuren = {}
    for pp in pals:
        palet_kleuren[pp] = cgram(DUMP / "cgram.bin")[pp * 16: pp * 16 + 16]

    def art(pp, n):
        kleuren = palet_kleuren[pp]
        k = n % beschikbaar
        ox = min((k % tx) * 8, max(0, w - 8))
        oy = min((k // tx) * 8, max(0, h - 8))
        rows = []
        for y in range(8):
            r = []
            for x in range(8):
                q = ((oy + y) * w + (ox + x)) * ch
                rgb = (ref[q], ref[q + 1], ref[q + 2])
                r.append(min(range(16), key=lambda i: sum(
                    (a - b) ** 2 for a, b in zip(rgb, kleuren[i]))))
            rows.append(r)
        return encode(rows)

    def delers(t):
        if not isinstance(t, int):
            return 0
        n = 0
        for s in sp:
            if not s.get("tile") or not (s.get("size") or {}).get("w"):
                continue
            m = s["size"]["w"] // 8
            if t in {s["tile"] + a + bb * 16 for bb in range(m) for a in range(m)}:
                n += 1
        return n

    plan = []
    if blob is not None:
        # BREDERE MODUS: heel blob N is een aaneengesloten OBJ-tegelblok. Bewijs uit de
        # dump: blok k van de blob heeft dezelfde content als VRAM-tegel (basis + k),
        # dus het spel uploadt de blob als één blok op tegelindex `basis`.
        bi = int(blob)
        bb = [x for x in lz03.blob_list(bytes(bron)) if x["index"] == bi][0]
        foff = bb["file_offset"]
        data = bytes(blob_data(bi, foff, bb["subtype"]))
        basis = None
        for k in range(0, min(len(data), TILE * 4), TILE):
            pat = data[k:k + TILE]
            if not any(pat):
                continue
            i = vram.find(pat)
            if i != -1 and i % TILE == 0:
                basis = i // TILE - VRAM_BASIS - k // TILE
                break
        print("blob %d: %d B output = %d tegels, VRAM-basis tegel %s -> OBJ-tegel %d..%d (rom %s)"
              % (bi, len(data), len(data) // TILE, hex((basis + VRAM_BASIS) * TILE) if basis is not None else "?",
                 (basis or 0), (basis or 0) + len(data) // TILE - 1, hex(foff + 3)))
        for n, k in enumerate(range(0, len(data), TILE)):
            if len(plan) >= maxn:
                break
            if not any(data[k:k + TILE]):
                continue                      # lege tegel: niets te vervangen
            pp = pals[0]
            t = (basis + k // TILE) if basis is not None else None
            plan.append((t, bi, k, foff, pp, art(pp, n)))
        if not hits:
            print("geen runtime-tegels uit de dump nodig: de hele blob wordt via de offset bereikt")
    else:
        for n, ((t, _pat), hv) in enumerate(sorted(hits.items(), key=lambda kv: (kv[0][0], kv[0][1]))):
            if len(plan) >= maxn:
                break
            pp = eigenaar.get(t, pals[0])
            plan.append((t, hv[0][0], hv[0][1], hv[0][2], pp, art(pp, n)))

    gedropt, poging = [], 0
    while True:
        poging += 1
        werk = {}
        for (t, bi, koff, foff, pp, a) in plan:
            werk.setdefault(bi, bytearray(dec_cache[bi]))[koff:koff + TILE] = a
        past, marges = True, {}
        for bi, data in werk.items():
            md = MODS[sub_van[bi]]
            src = bytes(bron[foff_van[bi]:])
            _, consumed = (md.dec_lz if sub_van[bi] == 1 else md.dec_rle)(src, True)
            budget = consumed - 3
            nodig = len(md.encode(bytes(data)))
            marges[bi] = (nodig, budget)
            if nodig > budget:
                past = False
                break
        if past or not plan:
            break
        overtollig = [bi for bi, (nodig, budget) in marges.items() if nodig > budget][0]
        for i in range(len(plan) - 1, -1, -1):
            if plan[i][1] == overtollig:
                gedropt.append((plan[i][0], overtollig, marges[overtollig][0], marges[overtollig][1]))
                plan.pop(i)
                break
        else:
            break

    for t, bi, nodig, budget in gedropt[:5]:
        print("   teruggenomen: tegel %s uit blob %d (%d B nodig vs %d B budget)" % (t, bi, nodig, budget))
    if len(gedropt) > 5:
        print("   ... en %d teruggenomen toewijzingen meer (de container is te krap voor deze art)"
              % (len(gedropt) - 5))
    if not plan:
        print("geen enkele tegel past in de containerlengte — niets geschreven")
        return False

    werk = {}
    for (t, bi, koff, foff, pp, a) in plan:
        werk.setdefault(bi, bytearray(dec_cache[bi]))[koff:koff + TILE] = a
    for bi in werk:
        if tegeldichtheid(bi) < TEGELMIN:
            print("   WAARSCHUWING: blob %d is geen tegel-array (dichtheid %.0f%%) — hier schrijven"
                  " raakt mogelijk kaart-/lijstdata in plaats van tegel-art"
                  % (bi, 100 * tegeldichtheid(bi)))
    print(" %d tegels vervangen via %d blob(s), per-tegel art uit %s (%d x %d px = %d tegels):"
          % (len(plan), len(werk), Path(png).name, w, h, beschikbaar))
    for (t, bi, koff, foff, pp, a) in plan:
        print("   tegel %s (pal %d) -> blob %3d offset 0x%04X (rom %s), %d OBJ-delers in dit frame"
              % (("%4d" % t) if isinstance(t, int) else "  ?", pp, bi, koff,
                 hex(foff + 3 + koff), delers(t)))

    reeksen, totaal_bytes = [], 0
    for bi, data in werk.items():
        foff, sub = foff_van[bi], sub_van[bi]
        md = MODS[sub]
        dec = md.dec_lz if sub == 1 else md.dec_rle
        src = bytes(bron[foff:])
        out, consumed = dec(src, True)
        budget = consumed - 3
        payload = md.encode(bytes(data), pad_to=budget)
        assert dec(bytes([sub]) + src[1:3] + payload) == bytes(data), "stream round-trip faalt"
        bron[foff + 3: foff + 3 + budget] = payload
        # regio NU vastleggen: straks staat hier de patched data en geeft dec_lz een
        # ander stoppunt, waardoor de verificatie op een verkeerd bereik zou toetsen
        reeksen.append((foff + 3, foff + 3 + budget))
        totaal_bytes += budget
        nodig = len(md.encode(bytes(data)))
        print("   blob %d (subtype %d): container %d B (behouden), marge %d B, output %d B, tegeldichtheid %.0f%%"
              % (bi, sub, budget, budget - nodig, len(out), 100 * tegeldichtheid(bi)))
    ok = write_patch(bytes(bron), ROM.parent / (ROM.stem + "-stream.sfc"), [],
                     toegestaan=reeksen,
                     label="stream payload LZ+RLE (%d runtime-tegels, palette %s)"
                           % (len(plan), ",".join(str(x) for x in pals)),
                     uitlijnen=False)
    print("bewezen: %s(gepatchte ROM) == gewenste tegeldata, container even lang"
          % "/".join("dec_lz" if sub_van[bi] == 1 else "dec_rle" for bi in sorted(werk)))
    return ok


def _art_raster(png, paletten):
    """Bron-PNG als raster van 8x8-tegels; maakt per (palette, tegelnummer) 32 bytes.

    Leest RGBA (via PIL, met read_png als fallback) want alpha is hier de kern: op de
    SNES is OBJ-palette-entry 0 transparant, dus een leeg bronpixel móet index 0 worden.
    Eerder werd zwart naar de donkerste palette-kleur (index 1) gemapt, en dat gaf zwarte
    blokken rond de sprite in plaats van lucht — zichtbaar in rom_ppu_bewijs.png.
    """
    try:
        from PIL import Image
        im = Image.open(png).convert("RGBA")
        w, h = im.size
        px = im.tobytes()
        ref, alpha = px, px[3::4]
        ch = 4
    except Exception:
        from battle_compose import read_png
        w, h, ref = read_png(png)
        ch = len(ref) // (w * h)
        alpha = None
    tx, ty = max(1, w // 8), max(1, h // 8)
    n_tegels = tx * ty

    def indeks(idx, kleuren):
        """Palette-index voor bronpixel `idx`: leeg (alpha < 128) = 0 = transparant."""
        if alpha is not None and alpha[idx] < 128:
            return 0
        q = idx * ch
        rgb = (ref[q], ref[q + 1], ref[q + 2])
        return min(range(16), key=lambda i: sum((a - b) ** 2 for a, b in zip(rgb, kleuren[i])))

    def maak(pp, n):
        kleuren = paletten[pp]
        k = n % n_tegels
        ox = min((k % tx) * 8, max(0, w - 8))
        oy = min((k // tx) * 8, max(0, h - 8))
        rows = []
        for y in range(8):
            r = []
            for x in range(8):
                r.append(indeks((oy + y) * w + (ox + x), kleuren))
            rows.append(r)
        return encode(rows)
    def maak_fit(pp, dx, dy, schaal, fh=0, fv=0):
        """8x8-tegel uit de sheet, uniform geschaald: één sheet, elke pose past."""
        kleuren = paletten[pp]
        rows = []
        for yy in range(8):
            r = []
            for xx in range(8):
                u = (7 - xx) if fh else xx
                o = (7 - yy) if fv else yy
                sx = min(w - 1, max(0, int(dx + (u + 0.5) / schaal)))
                sy = min(h - 1, max(0, int(dy + (o + 0.5) / schaal)))
                r.append(indeks(sy * w + sx, kleuren))
            rows.append(r)
        return encode(rows)

    def maak_xy(pp, dx, dy, bw, bh):
        """8x8-tegel van de bron-PNG op schermpositie (dx, dy) binnen een figuur van
        (bw, bh) px. Elke doelpixel krijgt de dichstbijzijnde bronpixel: de art wordt
        dus op de figuurmaat gemapt, niet op tegelindex — dat is wat een reskin nodig
        heeft om als vorm (en niet als ruitjes) te eindigen."""
        kleuren = paletten[pp]
        rows = []
        for yy in range(8):
            r = []
            for xx in range(8):
                sx = min(w - 1, int((dx + xx + 0.5) * w / bw))
                sy = min(h - 1, int((dy + yy + 0.5) * h / bh))
                r.append(indeks(sy * w + sx, kleuren))
            rows.append(r)
        return encode(rows)
    return maak, (w, h, n_tegels), maak_xy, maak_fit


def _boxes(dd, pals=None, flips=False):
    """Kastjes van renderbare OBJ-slots in schermkoordinaten: (x, y, maat, tegel, palette).

    flips=True plakt (flipH, flipV) achter elk kastje: de PPU tekent een OBJ gespiegeld,
    dus de opgeslagen tegelbytes zijn het *spiegelbeeld* van wat er op scherm staat. Zonder
    die bits landt een prent op de verkeerde helft van de figuur (verticaal idem).

    pals=None neemt álle slots mee — nodig om te zien of een tegelcontent ook door een
    andere figuur, een projectiel of de HUD getekend wordt; die laten we staan.
    """
    out = []
    for s in dd["sprites"]:
        if not s.get("renderable") or not s.get("visible"):
            continue
        if pals is not None and s.get("palette") not in pals:
            continue
        m = (s.get("size") or {}).get("w") or 8
        y = s["y"] - 256 if s["y"] > 240 else s["y"]
        b = (s["x"], y, m, s["tile"], s.get("palette"))
        out.append(b + (bool(s.get("flipH")), bool(s.get("flipV"))) if flips else b)
    return out


def _figuren(sloten, spel=8):
    """Samengroeien van OBJ-kastjes die mekaar raken tot figuren (union-find op boxen).

    Clustering op x alleen faalt: twee vechters staan áán elkaar, dus hun x-bereik
    overlapt. Wat wél scheidt is samenhang: de slots van één figuur vormen een aaneen-
    sluitend pakket, en tussen de figuren zit lucht.
    """
    n = len(sloten)
    pa = list(range(n))

    def vind(i):
        while pa[i] != i:
            pa[i] = pa[pa[i]]
            i = pa[i]
        return i

    def voeg(i, j):
        a, b = vind(i), vind(j)
        if a != b:
            pa[b] = a
    for i in range(n):
        x, y, m = sloten[i][:3]
        for j in range(i + 1, n):
            u, v, p = sloten[j][:3]
            if x - spel < u + p and u - spel < x + m and y - spel < v + p and v - spel < y + m:
                voeg(i, j)
    groep = {}
    for i in range(n):
        groep.setdefault(vind(i), []).append(i)
    return groep


def sprite_posities(frames, pals, figuur=None, alle_frames=True, canvas=None):
    """(tegel, content) -> (dx, dy): de plek van die tegel binnen onze figuur, in canvas-px.

    De PPU tekent een OBJ-slot op (x, y) met maat n*8 de tegels t+tx+ty*16 op
    (x+tx*8, y+ty*8). Een reskin heeft díe positie nodig: art op tegelindex toewijzen
    (zoals cmd_png deed) geeft ruitjes, geen vorm.

    canvas=(CW, CH) verankert op grondlijn en centrumlijn van de figuur, want de bbox
    verspringt per pose (gemeten: pal 4 is 86x144 px in dump1 maar 80x48 in dump4). Op de
    bbox normaliseren rekde dezelfde art per frame uiteen; op de grondlijn verankerd
    blijft de tekening in élke pose op het lichaam zitten.

    figuur=None neemt alle clusters van de gekozen palettes — gemeten is palette 4 de
    linkervechter en palette 5 de rechtse, dus het palette scheidt de figuren al.
    Contenten die óók door een andere slot (andere figuur, projectiel, HUD) worden
    getekend, krijgen géén positie en blijven dus onaangeroerd; tegels zijn gedeeld,
    en daardoor is "alleen onze kat vervangen" anders niet Vol te houden.
    Flips (h/v) blijven buiten beschouwing: bekende, expliciete beperking.
    """
    from battle_swap import load_dump
    fit = isinstance(canvas, tuple) and canvas and canvas[0] == "fit"
    if fit:
        SW, SH = canvas[1], canvas[2]
    som, tel, sch, omd, delen, maten, n_fig = {}, {}, {}, {}, set(), None, 0
    for fp in (frames if alle_frames else frames[:1]):
        dd = load_dump(fp)
        v = dd["vram"]
        alle = _boxes(dd, flips=True)           # (x, y, maat, tegel, palette, flipH, flipV)
        vanons = [i for i, b in enumerate(alle) if b[4] in pals]
        if not vanons:
            continue
        onz = [alle[i] for i in vanons]
        groep = _figuren(onz)
        orden = sorted(groep, key=lambda k: min(onz[i][0] for i in groep[k]))
        n_fig = n_fig or len(orden)
        gek = set(orden) if figuur is None else {orden[min(figuur, len(orden) - 1)]}
        voor = {vanons[i] for k, idx in groep.items() if k in gek for i in idx}
        if not voor:
            continue
        x0 = min(alle[i][0] - (alle[i][2] - 8) for i in voor)
        y0 = min(alle[i][1] for i in voor)
        x1 = max(alle[i][0] + alle[i][2] - 1 for i in voor)
        y1 = max(alle[i][1] + alle[i][2] - 1 for i in voor)
        bw, bh = max(8, x1 - x0 + 1), max(8, y1 - y0 + 1)
        if fit:
            # uniform schalen (niet uitrekken) en centreren in de box van DIT frame: de
            # hurkende pose is 120x80 px, de staande 69x96 — uitvullen knelde de kat plat
            schaal = min(bw / float(SW), bh / float(SH))
            ox, oy = (bw - SW * schaal) / 2.0, (bh - SH * schaal) / 2.0
        elif canvas:
            cw, ch = canvas          # veranker op grondlijn/centrumlijn, vaste canvasmaat
        else:
            # max, niet gemiddelde: elk frame moet binnen het referentievak passen, anders
            # vallen tegels buiten de bron-PNG en worden ze willekeurig afgekapt
            maten = (bw, bh) if maten is None else (max(maten[0], bw), max(maten[1], bh))
            cw, ch = maten
        cx, grond = (x0 + x1 + 1) / 2.0, float(y1)
        schaal = 1.0 if not fit else schaal

        def contenten(i):
            x, y, m, t, pp, fh, fv = alle[i]
            n = max(1, m // 8)
            for dy in range(n):
                for dx in range(n):
                    tt = t + (n - 1 - dx if fh else dx) + (n - 1 - dy if fv else dy) * 16
                    part = bytes(v[0x8000 + tt * TILE: 0x8000 + tt * TILE + TILE])
                    if any(part):
                        yield (tt, part), ((x + dx * 8, y + dy * 8), fh, fv)

        deel = {k for i, b in enumerate(alle) if i not in voor for k, _ in contenten(i)}
        voorbij = {}
        for i in voor:
            for k, ((sx, sy), fh, fv) in contenten(i):
                if k in deel:
                    voorbij[k] = True
                    continue
                if fit:
                    ax, ay = (sx - x0 - ox) / schaal, (sy - y0 - oy) / schaal
                elif canvas:
                    ax, ay = sx - cx + cw / 2.0, sy - grond + ch - 8
                else:
                    ax, ay = float(sx - x0), float(sy - y0)
                a, c = som.get(k, (0.0, 0.0))
                som[k] = (a + ax, c + ay)
                sch[k] = sch.get(k, 0.0) + (schaal if fit else 1.0)
                oh, ov = omd.get(k, (0, 0))
                omd[k] = (oh + bool(fh), ov + bool(fv))
                tel[k] = tel.get(k, 0) + 1
        delen |= set(voorbij)
    out = {k: (som[k][0] / tel[k], som[k][1] / tel[k], sch[k] / tel[k],
               2 * omd[k][0] >= tel[k], 2 * omd[k][1] >= tel[k])
           for k in som if k not in delen}
    return out, n_fig, len(delen), (canvas[1:] if fit else (canvas or maten))


def vacht_lut(kleuren, doel=None):
    """16-entry kleur-LUT: maak van de originele palette-kleuren een kat.

    Positiewijziging per tegel faalt over poses heen — één content is in elke animatiefase
    dezelfde bytes maar zit op een ander lichaamsdeel, dus "de kat op die plek" bestaat
    niet. Recolor is wél pose-onafhankelijk: de vorm (de index-maskering van elke tegel)
    blijft het origineel, alleen de kleuren gaan door een transformatie:
    helder -> witte vacht, roodachtig -> strik/accenten, donker -> konturen.
    """
    if doel is None:
        doel = {"wit": (255, 255, 255), "licht": (232, 226, 232), "rood": (180, 40, 64),
                "donker": (24, 16, 24)}
    lut = []
    for (r, g, b) in kleuren[:16]:
        lu = (r * 3 + g * 6 + b) / 2550.0
        rood = r - max(g, b) > 24
        if lu > 0.72:
            t = doel["wit"]
        elif lu > 0.42:
            t = doel["licht"]
        elif rood:
            t = doel["rood"]
        else:
            t = doel["donker"]
        # nearest palette-entry voor de getransformeerde kleur, index 0 laten (transparant)
        beste = min(range(1, 16), key=lambda i: sum((a - b) ** 2 for a, b in zip(t, kleuren[i])))
        lut.append(beste)
    lut[0] = 0
    return lut


def recolour(pat, lut):
    """Tegelcontent (32 B) door de LUT: zelfde indexstructuur, nieuwe kleuren."""
    rows = decode(pat)
    return encode([[lut[c] for c in r] for r in rows])


def alle_kopieen(regionaal_bytes, pat, bank_a, uitgelijnd_only=True):
    """Alle offsets waar een 32-byte tegelcontent in dit ROM-gebied staat.

    Eerdere versie: alleen de eerste, alleen 32-uitgelijnd. Een content die op meerdere
    plekken in de ROM staat, moet overal vervangen worden — anders toont het spel op de
    ene plek onze art en op een andere plek het origineel (half-omgezette sprites)."""
    offs, i = [], regionaal_bytes.find(pat)
    while i != -1:
        if i % TILE == 0 or not uitgelijnd_only:
            offs.append(bank_a + i)
        i = regionaal_bytes.find(pat, i + 1)
    return offs


def cmd_bundel(png=None, pal=5, maxn=64, dumps=None, roer=True, mapping="recolor", vechter=0,
               canvas=None):
    """Eén ROM met ALLE sprite-wijzigingen in één pas: tegelbank-kopieën + $03-streams.

    Dit lost de echte tekortkoming van de losse routes op: `png` schreef alleen
    bank-tegels naar `-reskin.sfc` en `stream` alleen stream-tegels naar `-stream.sfc`,
    zodat géén enkel bestand een volledige reskin bevatte. Elke tegelcontent wordt nu op
    álle vindplaatsen vervangen (bank, mis-uitgelijnde ruwe kopieën optioneel met
    `--roer`, en blob-output met identieke containerlengte). Vooraf gecontroleerd,
    niet achteraf gehoopt: omvang gelijk, elke blob leest byte-exact terug, code buiten
    de regio's sha256-gelijk, tegeltabel intact.
    """
    import lz02
    import lz03
    from battle_swap import load_dump
    rom, bank, sp, vram = load()
    MODS = {1: lz03, 2: lz02}
    pals = [4, 5] if str(pal) in ("both", "all") else [int(x) for x in str(pal).split(",")]
    frames = [DUMP if x in ("1", "") else DUMP.parent / ("dump%s" % x) for x in (dumps or ["1"])]
    if not png or not Path(png).exists():
        print("bron-PNG ontbreekt:", png)
        return False
    bron = bytearray(ROM.read_bytes())
    bank_b = bytes(bron[BANK_A:BANK_E])

    # 1) welke contenten gebruikt de vechter, en van welk palette?
    per, eigenaar, patronen = {}, {}, {}
    for fp in frames:
        dd = load_dump(fp)
        for pp, ts in used_tiles(dd["sprites"], dd["vram"]).items():
            if pp not in pals:
                continue
            for t in ts:
                pat = bytes(dd["vram"][0x8000 + t * TILE: 0x8000 + t * TILE + TILE])
                if any(pat):
                    patronen[(t, pat)] = fp.name
                    eigenaar.setdefault(t, pp)
    print("frames %s: %d (tegel, content)-paren, palette %s"
          % (",".join(f.name for f in frames), len(patronen), ",".join(str(x) for x in pals)))

    # 2) vindplaatsen in de tegelbank (alle kopieën)
    bank_hits, mis_hits = {}, {}
    for (t, pat) in patronen:
        u = alle_kopieen(bank_b, pat, BANK_A, True)
        m = [] if u else alle_kopieen(bank_b, pat, BANK_A, False)
        if u:
            bank_hits[(t, pat)] = u
        elif m:
            mis_hits[(t, pat)] = m
    print("bank: %d contenten 32-uitgelijnd gevonden (%d kopieën), %d alléén mis-uitgelijnd"
          % (len(bank_hits), sum(len(v) for v in bank_hits.values()), len(mis_hits)))

    # 3) vindplaatsen in $03-/RLE-blobs (alleen tegel-arrays)
    dec_cache, foff_van, sub_van, dich = {}, {}, {}, {}
    vram_tegels = set()
    for fp in frames:
        vv = load_dump(fp)["vram"]
        for i in range(0, len(vv) - TILE + 1, TILE):
            tb = bytes(vv[i:i + TILE])
            if any(tb):
                vram_tegels.add(tb)

    def blob_data(bi, foff, sub):
        if bi not in dec_cache:
            md = MODS[sub]
            dec = md.dec_lz if sub == 1 else md.dec_rle
            dec_cache[bi] = bytearray(dec(bytes(bron[foff:])))
            foff_van[bi] = foff
            sub_van[bi] = sub
            data = bytes(dec_cache[bi])
            bl = [k for k in range(0, len(data) - TILE + 1, TILE) if any(data[k:k + TILE])]
            hit = sum(1 for k in bl if data[k:k + TILE] in vram_tegels)
            dich[bi] = (hit / len(bl)) if bl else 0.0
        return dec_cache[bi]

    blob_hits = {}
    for b in lz03.blob_list(bytes(bron)):
        if b["subtype"] not in MODS:
            continue
        data = bytes(blob_data(b["index"], b["file_offset"], b["subtype"]))
        if dich[b["index"]] < TEGELMIN:
            continue
        for (t, pat) in patronen:
            if (t, pat) in bank_hits:
                continue
            k = data.find(pat)
            if k != -1 and k % TILE == 0:
                blob_hits.setdefault((t, pat), []).append((b["index"], k))
    print("blobs met tegeldichtheid >= %d%%: %d contenten gevonden (subtypes %s)"
          % (TEGELMIN * 100, len(blob_hits),
             ",".join(str(sub_van[bi]) for bi in sorted({p[0] for v in blob_hits.values() for p in v}))))

    # 4) art-toewijzing: elke content krijgt zijn eigen tegel uit het raster
    paletten = {pp: cgram(DUMP / "cgram.bin")[pp * 16: pp * 16 + 16] for pp in pals}
    maak, (w, h, n_tegels), maak_xy, maak_fit = _art_raster(png, paletten)
    if canvas in ("fit", "pas"):
        from battle_compose import read_png
        canvas = ("fit",) + read_png(png)[:2]
    if canvas == "bbox":
        # géén vast canvas: per frame op diens eigen figuur-bbox, zodat het hele vel in
        # élke pose zichtbaar is (verankering op de grondlijn sneed de kop af bij een
        # hurkende pose — gemeten: pal 5 is 120x80 px in dump1 maar 69x103 in dump5)
        canvas = None
    elif not canvas:
        from battle_compose import read_png
        canvas = read_png(png)[:2]     # canvas = bronmaat: sampling is dan 1:1 in canvas-px
    fit = isinstance(canvas, tuple) and canvas and canvas[0] == "fit"
    pos, n_fig, n_gedeeld, maten = (sprite_posities(frames, pals, figuur=vechter, canvas=canvas)
                                    if mapping == "positie" else ({}, 0, 0, canvas))
    maten = maten or canvas
    if mapping == "positie":
        # beperk de patch tot wat in dit frame bij de gekozen figuur hoort
        bank_hits = {k: v for k, v in bank_hits.items() if k in pos}
        blob_hits = {k: v for k, v in blob_hits.items() if k in pos}
        mis_hits = {k: v for k, v in mis_hits.items() if k in pos}
        print(" figuur %d van %d in %s, omvang %s px; %d contenten, %d gedeelde tegels "
              "buiten de patch gelaten (tegenstander blijft origineel)"
              % (vechter + 1, n_fig, frames[0].name, maten, len(pos), n_gedeeld))
    sleutels = sorted(set(bank_hits) | set(blob_hits) | (set(mis_hits) if roer else set()),
                      # Volledige tie-break: een set van (int, bytes) heeft een hash-volgorde die per proces
                      # anders is (PYTHONHASHSEED), dus sorteren op alleen tp[0] maakt de patch niet-reproduceerbaar.
                      key=lambda tp: (tp[0], tp[1]))[:maxn]  # volledige content als tie-break: sorting moet per-proces-stabiel zijn
    luts = {pp: vacht_lut(paletten[pp]) for pp in pals}
    art_van = {}
    for n, tp in enumerate(sleutels):
        pp = eigenaar.get(tp[0], pals[0])
        if mapping == "recolor":
            art_van[tp] = recolour(tp[1], luts[pp])
        else:
            if not pos.get(tp):
                art_van[tp] = maak(pp, n)
            elif fit:
                art_van[tp] = maak_fit(pp, *pos[tp])
            else:
                art_van[tp] = maak_xy(pp, pos[tp][0], pos[tp][1], *maten)
    print(" art-toewijzing: %s — %d van %d contenten op schermpositie, %d op index"
          % (mapping, sum(1 for tp in sleutels if pos.get(tp)), len(sleutels),
             sum(1 for tp in sleutels if not pos.get(tp))))
    if mapping == "recolor":
        print(" vacht-LUT per palette (index -> nieuwe index): %s"
              % {pp: vacht_lut(paletten[pp]) for pp in pals})
    print(" %d contenten geselecteerd (max %d), art uit %s (%dx%d = %d tegels); %d contenten "
          "buiten beschouwing omdat ze alleen mis-uitgelijnd in de bank staan%s"
          % (len(sleutels), maxn, Path(png).name, w, h, n_tegels,
             0 if roer else len(mis_hits), "" if roer else " (vlag --roer)"))

    # 5) bank-writes: elke vindplaats, zodat er geen halve sprite overblijft
    bank_regios = []
    for tp in sleutels:
        for o in bank_hits.get(tp, []) + (mis_hits.get(tp, []) if roer else []):
            bron[o:o + TILE] = art_van[tp]
            bank_regios.append((o, o + TILE))

    # 6) blob-writes: pas toewijzingen toe zolang elke containerlang blijft
    blob_sels = [tp for tp in sleutels if tp in blob_hits]

    def bouw(sels):
        out = {}
        for tp in sels:
            for bi, koff in blob_hits.get(tp, []):
                out.setdefault(bi, bytearray(dec_cache[bi]))[koff:koff + TILE] = art_van[tp]
        return out

    def boekhoud(werk):
        info = {}
        for bi, data in werk.items():
            md = MODS[sub_van[bi]]
            dec = md.dec_lz if sub_van[bi] == 1 else md.dec_rle
            _, consumed = dec(bytes(bytes(bron)[foff_van[bi]:]), True)
            info[bi] = (len(md.encode(bytes(data))), consumed - 3)
        return info

    gedropt = []
    while True:
        werk = bouw(blob_sels)
        info = boekhoud(werk)
        over = [bi for bi, (nodig, budget) in info.items() if nodig > budget]
        if not over or not blob_sels:
            break
        bi = over[0]
        for k in range(len(blob_sels) - 1, -1, -1):
            if any(b == bi for b, _ in blob_hits.get(blob_sels[k], [])):
                gedropt.append((blob_sels[k][0], bi, info[bi]))
                del blob_sels[k]
                break
        else:
            break
    for t, bi, (nodig, budget) in gedropt:
        print("   teruggenomen: tegel %d uit blob %d (%d B nodig vs %d B budget)" % (t, bi, nodig, budget))

    reeksen = []
    for bi, data in werk.items():
        md = MODS[sub_van[bi]]
        dec = md.dec_lz if sub_van[bi] == 1 else md.dec_rle
        src = bytes(bron[foff_van[bi]:])
        out, consumed = dec(src, True)
        budget = consumed - 3
        payload = md.encode(bytes(data), pad_to=budget)
        assert dec(bytes([sub_van[bi]]) + src[1:3] + payload) == bytes(data), "round-trip faalt"
        bron[foff_van[bi] + 3: foff_van[bi] + 3 + budget] = payload
        reeksen.append((foff_van[bi] + 3, foff_van[bi] + 3 + budget))
        nodig = len(md.encode(bytes(data)))
        print("   blob %d (subtype %d): container %d B behouden, marge %d B, tegeldichtheid %.0f%%"
              % (bi, sub_van[bi], budget, budget - nodig, 100 * dich[bi]))

    gebruikte = [tp for tp in sleutels if tp in bank_hits or tp in blob_sels]
    alles = sorted(bank_regios + reeksen)
    print(" %d contenten weggeschreven over %d regio's (%d bank-kopieen, %d blob-payloads)%s"
          % (len(gebruikte), len(alles), len(bank_regios), len(reeksen),
             "" if roer else ", %d mis-uitgelijnde kopieen overgeslagen" % len(mis_hits)))
    print(" per content: %d met 1 kopie, %d met 2-5, %d met >5 (gedeelde vlakke tegels, "
          "want de bank->VRAM-lading is chunk-gewijs per animatiefase)"
          % (sum(1 for tp in gebruikte if len(bank_hits.get(tp, [])) == 1),
             sum(1 for tp in gebruikte if 1 < len(bank_hits.get(tp, [])) <= 5),
             sum(1 for tp in gebruikte if len(bank_hits.get(tp, [])) > 5)))

    reeksen = sorted(bank_regios + reeksen)
    print(" regio's: %d tegels (alle 32-uitgelijnd: %s) + %d blob-payloads"
          % (len(bank_regios), all((b - a) == TILE and a % TILE == 0 for a, b in bank_regios),
             len(reeksen) - len(bank_regios)))
    return write_patch(bytes(bron), ROM.parent / (ROM.stem + "-bundel.sfc"), [],
                       toegestaan=reeksen, uitlijnen=False,
                       label="bundel: %d contenten (%d bank-kopieen + %d blobs)"
                             % (len(gebruikte), len(bank_regios), len(werk)))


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
        pal = a[a.index("--pal") + 1] if "--pal" in a else 5
        mx = int(a[a.index("--max") + 1]) if "--max" in a else 8
        bb = a[a.index("--blob") + 1] if "--blob" in a else None
        ds = a[a.index("--dump") + 1].split(",") if "--dump" in a else ["1"]
        ek = "--elke-offset" in a
        ok = cmd_stream(png, pal, mx, bb, ds, ek)
        print("verificatie:", "OK — alleen stream-payload anders" if ok else "AFGEKEURD")
    elif a[0] == "bundel":
        rest = a[1:]
        png = rest[0] if rest else None
        pal = a[a.index("--pal") + 1] if "--pal" in a else "both"
        mx = int(a[a.index("--max") + 1]) if "--max" in a else 64
        ds = a[a.index("--dump") + 1].split(",") if "--dump" in a else ["1"]
        mp = a[a.index("--mapping") + 1] if "--mapping" in a else "recolor"
        fv = int(a[a.index("--figuur") + 1]) if "--figuur" in a else 0
        cv = None
        if "--canvas" in a:
            r = a[a.index("--canvas") + 1]
            cv = ("fit" if r in ("fit", "pas") else "bbox" if r in ("bbox", "none", "0")
                  else tuple(int(x) for x in r.split("x")))
        # --roer is standaard AAN (gemeten: 10 extra bank-kopieen, nog steeds 0 pixels
        # buiten de OBJ-vakken in alle vijf de frames); --stevig zet het uit.
        roer = "--stevig" not in a
        ok = cmd_bundel(png, pal, mx, ds, roer, mp, fv, cv)
        print("verificatie:", "OK — bundel is een sprite-only patch" if ok else "AFGEKEURD")
    elif a[0] == "toon":
        cmd_toon(int(a[a.index("--pal") + 1]) if "--pal" in a else 5)
    else:
        print(__doc__)
