#!/usr/bin/env python3
"""
extract_sprites.py — Sprite-graphics extraheren volgens het byte-geverifieerde
laadmechanisme van MMPR: The Fighting Edition (USA).

Twee paden (zie docs/SPRITE_MAP.md):
  A) Directe DMA via descriptor-modules in banken $88-$8B (expanded).
     $00:A750 leest per module een recordlijst; elk record = 16 tiles
     (4 chunks x 128B) uit banken $90-$A7 naar VRAM-slots via $00:A800/$00:8A39.
  B) Blob-tab in expanded $AF:8000 (3-byte entries [off16, bank8]).
     $00:$95F8 dispatcht op subtypebyte: 0=ruw, 1=LZ77-achtig ($963F),
     2=woord-RLE ($977B). Bestemming WRAM $7F:0000 (via $00:$99C1).

Output (gitignored, onder extracted/):
  extracted/sprites/modules.json   manifest van alle gevalideerde modules
  extracted/sprites/modules/*.png  preview per module (records als tile-strips)
  extracted/blobs.json             manifest van de 264 blobs
  extracted/blobs/blob-NNN.bin     gedecodeerde blob-outputs
  extracted/blobs/blob-NNN.png     previews voor subtype-1 (LZ) blobs

Alleen stdlib. Gebruik:
  python3 tools/extract_sprites.py rom/mmpr-fighting-edition-usa.sfc
"""
import argparse
import collections
import hashlib
import json
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from extract_tiles import decode_tile, write_png  # noqa: E402


# ---------------------------------------------------------------- ROM helpers
def lorom_off(bank_expanded: int, addr: int) -> int:
    """Expanded LoROM bank ($80-$AF) + CPU-adres ($8000-$FFFF) -> file-offset."""
    return (bank_expanded - 0x80) * 0x8000 + (addr - 0x8000)


class Rom:
    def __init__(self, data: bytes):
        self.d = data

    def w16(self, bank: int, addr: int) -> int:
        return struct.unpack_from("<H", self.d, lorom_off(bank, addr))[0]

    def bytes_at(self, bank: int, addr: int, n: int) -> bytes:
        o = lorom_off(bank, addr)
        return self.d[o:o + n]


# ------------------------------------------------------- pad A: modules $A750
def parse_module(rom: Rom, bank: int, mid: int):
    """Parse één module-recordlijst. Geeft (ptr, records, terminator) of None.

    records: lijst van (tileWord, srcOff, srcMirrorBank).
    Strikte validatie op basis van de byte-geverifieerde parser $00:A750-A7B7.
    """
    ptr = rom.w16(bank, 0x8002 + mid)
    if ptr < 0x8000:
        return None
    base = lorom_off(bank, ptr)
    recs = []
    for i in range(1024):
        if base + 4 * i + 4 > len(rom.d):
            return None
        w0, w1 = struct.unpack_from("<HH", rom.d, base + 4 * i)
        if w0 & 0x8000:
            return ptr, recs, w0
        if w0 > 0x3E or (w0 & 1):
            return None
        sb = w1 & 0x3F
        so = w1 & 0xFFC0
        if not (0x10 <= sb <= 0x27) or so < 0x8000:
            return None
        recs.append((w0, so, sb))
    return None


def enumerate_modules(rom: Rom):
    """Valideer modules via 'packing': de echte lijsten liggen aaneengesloten
    in het bankgezgeugen; elke lijst eindigt met een 2-byte $FFFF-terminator.
    Een module is geverifieerd als hij in zo'n packing-keten zit."""
    banks = {}
    for bank in (0x88, 0x89, 0x8A, 0x8B):
        valid = []
        for mid in range(0, 0x1000, 2):
            r = parse_module(rom, bank, mid)
            if r and r[2] == 0xFFFF and r[1]:
                valid.append((mid, r[0], r[1]))
        byptr = sorted(valid, key=lambda x: x[1])
        chained = set()
        for (m1, p1, r1), (m2, p2, r2) in zip(byptr, byptr[1:]):
            if p2 == p1 + 4 * len(r1) + 2:
                chained.add(m1)
                chained.add(m2)
        banks[bank] = {mid: (ptr, recs) for mid, ptr, recs in valid if mid in chained}
    return banks


# bekende statische verwijzingen naar modules (uit getraceerde code):
# bank15 ($8F) leest ($063E & $0E) als index in tabellen $9F5B/$9FB0,
# zet $E0=$18 en JSLt $00:A750. Word <<2 -> (mirrorbank-bits, id & $FFF).
KNOWN_TABLES = [(0x8F, 0x9F5B, "bank15 $9F5B-tabel via WRAM $063E, E0=$18"),
                (0x8F, 0x9FB0, "bank15 $9FB0-tabel via WRAM $063E, E0=$18")]


def known_refs(rom: Rom):
    refs = collections.defaultdict(list)
    for tbank, taddr, label in KNOWN_TABLES:
        for k in range(8):
            w = rom.w16(tbank, taddr + 2 * k)
            v = (w << 2) & 0xFFFF
            mirror = {0x0000: 0x08, 0x4000: 0x09, 0x8000: 0x0A, 0xC000: 0x0B}[v & 0xC000]
            exp = mirror + 0x80
            refs[(exp, v & 0xFFF)].append(f"{label} k={k}")
    return refs


A7B8_TABLE = None  # wordt ingevuld in main (VRAM-slot tabel $00:A7B8)


def render_tiles_png(tiles, outpath: Path, cols: int, scale: int = 2):
    """tiles: lijst van 32-byte 4bpp tiles. Grijswaarden-preview."""
    if not tiles:
        return
    rows = (len(tiles) + cols - 1) // cols
    W, H = cols * 8 * scale, rows * 8 * scale
    img = [bytearray(W) for _ in range(H)]
    for ti, data in enumerate(tiles):
        pix = decode_tile(data, 4)
        ox, oy = (ti % cols) * 8 * scale, (ti // cols) * 8 * scale
        for y in range(8):
            for x in range(8):
                g = pix[y][x] * 17
                for dy in range(scale):
                    row = img[oy + y * scale + dy]
                    base = ox + x * scale
                    for dx in range(scale):
                        row[base + dx] = g
    outpath.parent.mkdir(parents=True, exist_ok=True)
    write_png(outpath, W, H, [bytes(r) for r in img])


def record_tile_bytes(rom: Rom, rec) -> bytes:
    """16 tiles (512B) van één record: 4 chunks x 128B, $200 uiteen in ROM."""
    _w0, so, sb = rec
    out = bytearray()
    for k in range(4):
        o = lorom_off(sb + 0x80, so + k * 0x200)
        out += rom.d[o:o + 128]
    return bytes(out)


# --------------------------------------------------------- pad B: blobs $95F8
def dec_lz(src: bytes) -> bytes:
    """Subtype 1 ($963F): [77 01][outSize:u16][LZ-stroom].
    Vlagwoord u16, bits LSB-first; 0=literal, 1=backref [off:11|len-3:5];
    vlagwoord 0 = 16 literal bytes. Byte-equivalent aan de word-copy asm."""
    size = struct.unpack_from("<H", src, 1)[0]
    p = 3
    out = bytearray()

    def rb(pos):
        return out[pos] if 0 <= pos < len(out) else 0

    while len(out) < size:
        flags = struct.unpack_from("<H", src, p)[0]
        p += 2
        if flags == 0:
            if size - len(out) >= 16:
                out += src[p:p + 16]
                p += 16
            else:
                for _ in range(size - len(out)):
                    out.append(src[p]); p += 1
            continue
        for bit in range(16):
            if len(out) >= size:
                break
            if (flags >> bit) & 1:
                tok = struct.unpack_from("<H", src, p)[0]
                p += 2
                off = tok & 0x7FF
                ln = ((tok >> 11) & 0x1F) + 3
                pos = len(out) - (off + 1)
                for _ in range(ln):
                    out.append(rb(pos) if 0 <= pos < len(out) else 0)
                    pos += 1
            else:
                out.append(src[p]); p += 1
    return bytes(out[:size])


def dec_rle(src: bytes) -> bytes:
    """Subtype 2 ($977B): [77 02][outBytes:u16][oneven-byte?][tokens].
    Controlbyte: bits7-6 modus, bits5-0 n.
      %00: n+1 literale woorden; %01: woord x(n+2);
      %10: oplopende reeks x(n+2); %11: aflopende reeks x(n+2)."""
    size = struct.unpack_from("<H", src, 1)[0]
    p = 3
    odd = None
    if size & 1:
        odd = src[p]; p += 1
    words = size // 2
    out = bytearray()
    while len(out) < words * 2:
        c = src[p]; p += 1
        mode, n = c & 0xC0, c & 0x3F
        if mode == 0x00:
            out += src[p:p + 2 * (n + 1)]; p += 2 * (n + 1)
        elif mode == 0x40:
            w = src[p:p + 2]; p += 2
            out += w * (n + 2)
        elif mode == 0x80:
            w = struct.unpack_from("<H", src, p)[0]; p += 2
            for i in range(n + 2):
                out += struct.pack("<H", (w + i) & 0xFFFF)
        else:
            w = struct.unpack_from("<H", src, p)[0]; p += 2
            for i in range(n + 2):
                out += struct.pack("<H", (w - i) & 0xFFFF)
    out = bytearray(out[:words * 2])
    if odd is not None:
        out.append(odd)
    return bytes(out)


def dec_raw(src: bytes) -> bytes:
    """Subtype 0 ($960F): [77 00][count:u16][count bytes]."""
    cnt = struct.unpack_from("<H", src, 1)[0]
    return src[3:3 + cnt]


DECODERS = {0: dec_raw, 1: dec_lz, 2: dec_rle}


def enumerate_blobs(rom: Rom):
    base = lorom_off(0xAF, 0x8000)
    blobs = []
    for i in range(600):
        off, bank = struct.unpack_from("<HB", rom.d, base + 3 * i)
        if off == 0 and bank == 0:
            break
        if bank > 0x2F or off < 0x8000:
            break
        exp = bank + 0x80
        foff = lorom_off(exp, off)
        subtype = rom.d[foff]
        if subtype not in DECODERS:
            break
        raw = rom.d[foff:]
        try:
            out = DECODERS[subtype](raw)
        except Exception:
            break
        hdr_size = struct.unpack_from("<H", raw, 1)[0]
        if len(out) != hdr_size:
            break
        blobs.append({
            "index": i,
            "src_bank_expanded": f"${exp:02X}",
            "src_addr": f"${off:04X}",
            "src_file_offset": foff,
            "subtype": subtype,
            "size": hdr_size,
            "sha256": hashlib.sha256(out).hexdigest(),
            "bin": f"blobs/blob-{i:03d}.bin",
            "preview_png": f"blobs/blob-{i:03d}.png" if subtype == 1 else None,
        })
        if subtype == 1:
            tiles = [out[j:j + 32] for j in range(0, len(out) - 31, 32)]
            render_tiles_png(tiles, Path("extracted") / "blobs" / f"blob-{i:03d}.png", cols=16)
        (Path("extracted") / "blobs").mkdir(parents=True, exist_ok=True)
        (Path("extracted") / "blobs" / f"blob-{i:03d}.bin").write_bytes(out)
    return blobs


# ---------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    ap.add_argument("rom")
    ap.add_argument("--no-png", action="store_true", help="sla PNG-previews over")
    args = ap.parse_args()

    rom = Rom(Path(args.rom).read_bytes())
    out_root = Path("extracted")
    (out_root / "sprites" / "modules").mkdir(parents=True, exist_ok=True)

    # VRAM-slot tabel $00:A7B8 (32 woorden) — voor het manifest
    a7b8 = [rom.w16(0x80, 0xA7B8 + 2 * i) for i in range(32)]

    refs = known_refs(rom)
    modules = enumerate_modules(rom)

    manifest = {"a7b8_vram_slot_table": [f"${v:04X}" for v in a7b8],
                "banks": {}, "modules": []}
    chunk_refs = collections.Counter()
    total_records = 0
    for bank in (0x88, 0x89, 0x8A, 0x8B):
        mods = modules[bank]
        manifest["banks"][f"${bank:02X}"] = {"modules": len(mods)}
        for mid in sorted(mods):
            ptr, recs = mods[mid]
            total_records += len(recs)
            rec_entries = []
            all_tiles = []
            for (w0, so, sb) in recs:
                exp = sb + 0x80
                chunks = []
                for k in range(4):
                    coff = so + k * 0x200
                    chunks.append({
                        "bank_expanded": f"${exp:02X}",
                        "addr": f"${coff:04X}",
                        "file_offset": lorom_off(exp, coff),
                        "vram_word_base_plus": f"+${k * 0x100:04X}",
                    })
                    chunk_refs[(exp, coff)] += 1
                rec_entries.append({"tileWord": w0, "srcOff": f"${so:04X}",
                                    "srcBankMirror": f"${sb:02X}", "chunks": chunks})
                if not args.no_png:
                    data = record_tile_bytes(rom, (w0, so, sb))
                    all_tiles += [data[j:j + 32] for j in range(0, 512, 32)]
            entry = {
                "id": f"MOD-${bank:02X}-${mid:03X}",
                "bank_expanded": f"${bank:02X}",
                "module_id": f"${mid:03X}",
                "list_ptr": f"${ptr:04X}",
                "list_file_offset": lorom_off(bank, ptr),
                "records": rec_entries,
                "known_refs": refs.get((bank, mid), []),
                "preview_png": f"sprites/modules/MOD-{bank:02X}-{mid:03X}.png",
            }
            manifest["modules"].append(entry)
            if not args.no_png:
                render_tiles_png(all_tiles, out_root / entry["preview_png"], cols=16)

    # dekking $90-$A7 (128B-eenheden)
    covered_units = collections.Counter()
    for (exp, coff) in chunk_refs:
        covered_units[(exp, (coff - 0x8000) // 0x80)] += 1
    unref = []
    for b in range(0x90, 0xA8):
        for u in range(256):
            if (b, u) not in covered_units:
                unref.append(f"${b:02X} unit {u} (CPU ${0x8000 + u * 0x80:04X})")

    blobs = enumerate_blobs(rom)

    manifest["stats"] = {
        "modules": len(manifest["modules"]),
        "records": total_records,
        "distinct_chunks_128B_starts": len(chunk_refs),
        "chunk_ref_histogram": {str(k): v for k, v in
                                sorted(collections.Counter(chunk_refs.values()).items())},
        "unreferenced_128B_units": unref,
        "blobs": len(blobs),
        "blob_subtypes": dict(collections.Counter(b["subtype"] for b in blobs)),
    }
    manifest["blobs"] = blobs

    (out_root / "sprites" / "modules.json").write_text(json.dumps(manifest, indent=1))
    (out_root / "blobs.json").write_text(json.dumps(manifest["stats"], indent=1))
    print(f"modules: {manifest['stats']['modules']}  records: {total_records}")
    print(f"distinct chunks: {len(chunk_refs)}  unreferenced 128B-units: {len(unref)}")
    print(f"blobs gedecodeerd: {len(blobs)}  subtypes: {manifest['stats']['blob_subtypes']}")
    print(f"manifest: {out_root / 'sprites' / 'modules.json'}")


if __name__ == "__main__":
    main()
