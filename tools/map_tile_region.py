#!/usr/bin/env python3
"""
map_tile_region.py — systematische kartering van de SNES-graphicsregio.

Standaard: file-offset 0x080000-0x140000 (24 LoROM-banken $90-$A7),
waarvan eerder al bleek dat er directe 4bpp-planar tiles staan.

Dit script doet (alleen stdlib, ROM wordt alleen gelezen):
  1. Alignment-test: toont dat tile-grenzen op file-offset % 32 == 0 liggen
     (SNES 4bpp: hoge bitplanes 2/3 in bytes 16-31 zijn vaker 0x00).
  2. Per-bank statistieken: entropie, zero%, lege/lege-bijna tiles,
     unieke tiles, gemiddelde niet-nul bytes per tile.
  3. Contact-sheets: per bank één PNG (1024 tiles, 32 kolommen) in
     extracted/bank_sheets/ — visueel classificeren van bank-inhoud.
  4. DMA-site scan in de code-regio (0x000000-0x080000): clusters van
     stores naar DMA/PPU-registers ($4300-$4305, $420B, $2115/$2116,
     $2118/$2119, $2121/$2122) met echte store-opcodes (8D/8E/8C/9C).
     Dit zijn de kandidaten voor de graphics-uploadroutines.
  5. Strikt gevalideerde 24-bit pointer-tabellen (stride 3, >= 6 entries
     achter elkaar, doelen tile-aligned in de graphicsregio).

Uitvoer: extracted/graphics_map.json + samenvatting op stdout.
Gebruik:
    python3 tools/map_tile_region.py
    python3 tools/map_tile_region.py --gfx-start 0x80000 --gfx-end 0x140000
"""
import argparse
import collections
import hashlib
import json
import math
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from extract_tiles import decode_tile, write_png  # noqa: E402


def entropy(block: bytes) -> float:
    if not block:
        return 0.0
    counts = collections.Counter(block)
    n = len(block)
    return -sum((c / n) * math.log2(c / n) for c in counts.values())


def file_to_cpu(off: int) -> str:
    """LoROM long address bij file-offset: bank $80+(off>>15), adres $8000+..."""
    return f"${0x80 + (off >> 15):02X}:{0x8000 + (off & 0x7FFF):04X}"


def alignment_test(gfx: bytes, sample: int = 0x20000) -> list[dict]:
    out = []
    sample = gfx[:sample]
    for shift in (0, 8, 16, 24):
        pos = [0] * 32
        tot = [0] * 32
        s = sample[shift:]
        for i in range(0, len(s) - 31, 32):
            t = s[i:i + 32]
            for j, b in enumerate(t):
                tot[j] += 1
                pos[j] += (b == 0)
        first = sum(p / t for p, t in zip(pos[:16], tot[:16])) / 16 * 100
        last = sum(p / t for p, t in zip(pos[16:], tot[16:])) / 16 * 100
        out.append({"shift": shift, "zero_pct_bytes0_15": round(first, 1),
                    "zero_pct_bytes16_31": round(last, 1)})
    return out


def bank_stats(data: bytes, start: int, end: int) -> list[dict]:
    rows = []
    for off in range(start, end, 0x8000):
        bank = data[off:off + 0x8000]
        tiles = [bank[i:i + 32] for i in range(0, 0x8000, 32)]
        empty = sum(1 for t in tiles if t == bytes(32))
        near = sum(1 for t in tiles if sum(1 for b in t if b) <= 2)
        rows.append({
            "file_offset": off,
            "cpu": file_to_cpu(off),
            "entropy": round(entropy(bank), 3),
            "zero_pct": round(bank.count(0) * 100 / len(bank), 1),
            "empty_tiles": empty,
            "empty_pct": round(empty / len(tiles) * 100, 1),
            "near_empty_tiles": near,
            "unique_tiles": len(set(tiles)),
            "avg_nonzero_bytes_per_tile": round(
                sum(sum(1 for b in t if b) for t in tiles) / len(tiles), 1),
        })
    return rows


def bank_sheet(data: bytes, off: int, out_path: Path) -> None:
    bank = data[off:off + 0x8000]
    cols = 32
    rows = (1024 + cols - 1) // cols
    img = [bytearray(cols * 8) for _ in range(rows * 8)]
    for t in range(1024):
        tile = decode_tile(bank[t * 32:(t + 1) * 32], 4)
        tx, ty = (t % cols) * 8, (t // cols) * 8
        for y in range(8):
            for x in range(8):
                v = tile[y][x]
                img[ty + y][tx + x] = 0 if v == 0 else int(40 + 215 * v / 15)
    write_png(out_path, cols * 8, rows * 8, [bytes(r) for r in img])


STORE_OPS = {0x8D: "STA abs", 0x8E: "STX abs", 0x8C: "STY abs",
             0x9C: "STZ abs", 0x8F: "STA long"}
DMA_REGS = {0x4300, 0x4301, 0x4302, 0x4304, 0x4305, 0x420B,
            0x2115, 0x2116, 0x2118, 0x2119, 0x2121, 0x2122}


def dma_sites(data: bytes, code_end: int = 0x80000) -> list[dict]:
    hits = []  # (file_offset_of_instruction, reg, opcode)
    code = data[:code_end]
    for reg in sorted(DMA_REGS):
        pat = bytes([reg & 0xFF, reg >> 8])
        for m in re.finditer(re.escape(pat), code):
            op_pos = m.start() - 1
            if op_pos >= 0 and code[op_pos] in STORE_OPS:
                hits.append((op_pos, reg, code[op_pos]))
    hits.sort()
    # cluster: >= 3 verschillende registers binnen een 0x40-byte venster
    sites = []
    used = [False] * len(hits)
    for i, (pos, reg, op) in enumerate(hits):
        if used[i]:
            continue
        window = [(p, r, o) for (p, r, o) in hits if pos <= p < pos + 0x40]
        regs = {r for _, r, _ in window}
        if len(regs) >= 3:
            for j, (p, _, _) in enumerate(hits):
                if pos <= p < pos + 0x40:
                    used[j] = True
            sites.append({
                "file_offset": pos,
                "cpu": file_to_cpu(pos),
                "registers": [f"${r:04X}" for _, r, _ in window],
                "stores": [{"file_offset": p, "cpu": file_to_cpu(p),
                            "opcode": f"{o:02X}", "mnemonic": STORE_OPS[o],
                            "register": f"${r:04X}"} for p, r, o in window],
                "window_hex": data[pos:pos + 0x40].hex(" "),
            })
    return sites


def long_pointer_tables(data: bytes, gfx0: int, gfx1: int,
                          src_end: int = 0x80000, min_run: int = 6) -> list[dict]:
    def target(off: int):
        if off + 2 >= len(data):
            return None
        addr = data[off] | (data[off + 1] << 8)
        bank = data[off + 2]
        if addr < 0x8000:
            return None
        b = bank if bank >= 0x80 else bank + 0x80
        f = ((b - 0x80) << 15) + (addr - 0x8000)
        return f if gfx0 <= f < gfx1 and f % 32 == 0 else None

    runs = []
    off = 0
    while off < src_end - 2:
        if target(off) is not None and target(off - 3) is None:
            seq, p = [], off
            while p < src_end - 2 and target(p) is not None:
                seq.append(target(p))
                p += 3
            if len(seq) >= min_run:
                runs.append({
                    "source_file_offset": off,
                    "source_cpu": file_to_cpu(off),
                    "entry_count": len(seq),
                    "all_same_target": len(set(seq)) == 1,
                    "monotonic": seq == sorted(seq),
                    "targets_file_offsets": [f"{t:06X}" for t in seq],
                })
                off = p
                continue
        off += 1
    return runs


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("rom", nargs="?", default="rom/mmpr-fighting-edition-usa.sfc")
    ap.add_argument("--gfx-start", default="0x80000")
    ap.add_argument("--gfx-end", default="0x140000")
    ap.add_argument("--out-dir", default="extracted")
    args = ap.parse_args()

    data = Path(args.rom).read_bytes()
    gfx0, gfx1 = int(args.gfx_start, 0), int(args.gfx_end, 0)
    gfx = data[gfx0:gfx1]
    out_dir = Path(args.out_dir)
    sheets = out_dir / "bank_sheets"
    sheets.mkdir(parents=True, exist_ok=True)

    align = alignment_test(gfx)
    banks = bank_stats(data, gfx0, gfx1)
    for row in banks:
        bank_sheet(data, row["file_offset"],
                   sheets / f"bank_{row['file_offset']:06X}_{row['cpu'].replace('$', '').replace(':', '_')}.png")
    sites = dma_sites(data)
    tables = long_pointer_tables(data, gfx0, gfx1)

    report = {
        "rom": args.rom,
        "rom_sha256": hashlib.sha256(data).hexdigest(),
        "gfx_region": [gfx0, gfx1],
        "alignment_test": align,
        "banks": banks,
        "dma_sites": sites,
        "long_pointer_table_candidates": tables,
    }
    (out_dir / "graphics_map.json").write_text(json.dumps(report, indent=2))

    # samenvatting
    a0 = align[0]
    print("ALIGNMENT (shift 0 verwacht: bytes16-31 vaker 0x00 dan bytes0-15):")
    for a in align:
        print(f"  shift {a['shift']:2d}: bytes0-15 zero {a['zero_pct_bytes0_15']:5.1f}% | "
              f"bytes16-31 zero {a['zero_pct_bytes16_31']:5.1f}%")
    print(f"  -> shift0 asymmetrie: {a0['zero_pct_bytes16_31'] - a0['zero_pct_bytes0_15']:.1f} punten "
          f"(SNES 4bpp plane-volgorde klopt alleen bij tile-alignement 0 mod 32)")

    print(f"\nBANKEN ({len(banks)} x 32 KiB = {len(banks)*1024} tiles):")
    print(f"  {'file':>8} {'cpu':>10} {'entropie':>8} {'zero%':>6} {'leeg%':>6} {'uniek':>6} {'nz/tile':>8}")
    for r in banks:
        print(f"  {r['file_offset']:08X} {r['cpu']:>10} {r['entropy']:8.3f} "
              f"{r['zero_pct']:6.1f} {r['empty_pct']:6.1f} {r['unique_tiles']:6d} "
              f"{r['avg_nonzero_bytes_per_tile']:8.1f}")

    print(f"\nDMA-SITES in code-regio (clusters van >=3 registers): {len(sites)}")
    for s in sites:
        print(f"  {s['file_offset']:06X} {s['cpu']}: {', '.join(s['registers'])}")

    print(f"\n24-bit pointer-tabellen (stride 3, >=6 entries): {len(tables)}")
    for t in tables:
        print(f"  bron {t['source_file_offset']:06X} {t['source_cpu']} n={t['entry_count']} "
              f"same={t['all_same_target']} mono={t['monotonic']} "
              f"targets={t['targets_file_offsets'][0]}..{t['targets_file_offsets'][-1]}")

    print(f"\nJSON: {out_dir / 'graphics_map.json'}")
    print(f"Contact-sheets: {sheets}/ ({len(banks)} PNGs)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
