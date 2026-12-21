#!/usr/bin/env python3
"""
analyze_rom.py — SNES ROM-header + bankanalyse (alleen stdlib).

Gebruik:
    python3 tools/analyze_rom.py rom/mmpr-fighting-edition-usa.sfc
    python3 tools/analyze_rom.py rom/mmpr-fighting-edition-usa.sfc --json rapport.json

Rapporteert:
  - hashes (MD5/SHA1/SHA256/CRC32) + bestandsgrootte
  - copier-header (512 byte .smc) detectie
  - interne SNES-header LoROM ($7FC0) / HiROM ($FFC0): titel, map mode,
    cartridge type, ROM-grootte, SRAM, land, checksum/complement
  - vectorbytes $FFE0-$FFFF (LoROM file-offset 0x7FE0) als ruwe woorden
  - entropie + zero/FF-percentage per 32 KiB-bank (= fileblok)
  - ASCII-strings >= 6 tekens (o.a. debugmenu's zoals "OBJ TEST")

De ROM zelf wordt nooit geschreven; dit script leest alleen.
"""
import argparse
import binascii
import collections
import hashlib
import json
import math
import re
import sys
from pathlib import Path

ROM_SIZE_NAMES = {
    0x20: "LoROM (map $20)",
    0x21: "LoROM+SA1? / variant ($21)",
    0x25: "HiROM (map $25)",
}


def entropy(block: bytes) -> float:
    if not block:
        return 0.0
    counts = collections.Counter(block)
    n = len(block)
    return -sum((c / n) * math.log2(c / n) for c in counts.values())


def parse_header(data: bytes, base: int, kind: str) -> dict | None:
    if base + 0x40 > len(data):
        return None
    h = data[base:base + 0x40]
    title = h[0x00:0x15]
    try:
        title_txt = title.decode("ascii")
    except UnicodeDecodeError:
        title_txt = None
    complement = int.from_bytes(h[0x1C:0x1E], "little")
    checksum = int.from_bytes(h[0x1E:0x20], "little")
    vector_words = [
        int.from_bytes(data[base + 0x20 + i: base + 0x22 + i], "little")
        for i in range(0, 0x20, 2)
    ]
    return {
        "kind": kind,
        "file_offset": base,
        "title_raw_hex": title.hex(),
        "title_ascii": title_txt,
        "map_mode": h[0x15],
        "cartridge_type": h[0x16],
        "rom_size_code": h[0x17],
        "rom_size_declared_kib": (1 << h[0x17]) if h[0x17] < 24 else None,
        "sram_size_code": h[0x18],
        "country_code": h[0x19],
        "licensee_code": h[0x1A],
        "version": h[0x1B],
        "complement": complement,
        "checksum": checksum,
        "complement_xor_checksum": complement ^ checksum,
        "vector_words_from_cpu_FFE0": [f"{w:04X}" for w in vector_words],
    }


def plausible_header(headers: list[dict]) -> dict | None:
    """Kies de header waarvan complement XOR checksum == 0xFFFF en titel ASCII is."""
    for h in headers:
        if not h or h["title_ascii"] is None:
            continue
        if h["complement_xor_checksum"] == 0xFFFF:
            return h
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("rom", help="pad naar .sfc/.smc-bestand (wordt alleen gelezen)")
    ap.add_argument("--json", help="schrijf volledige analyse als JSON naar dit pad")
    ap.add_argument("--min-string", type=int, default=6)
    args = ap.parse_args()

    path = Path(args.rom)
    data = path.read_bytes()
    size = len(data)

    # Copier-header: 512 extra bytes vóór de eigenlijke ROM (.smc)
    copier = 512 if size % 32768 == 512 else 0
    body = data[copier:]

    lorom = parse_header(body, 0x7FC0, "LoROM")
    hirom = parse_header(body, 0xFFC0, "HiROM")
    chosen = plausible_header([lorom, hirom])

    banks = []
    for i in range(0, len(body), 0x8000):
        blk = body[i:i + 0x8000]
        banks.append({
            "file_offset": i,
            "size": len(blk),
            "entropy": round(entropy(blk), 3),
            "zero_pct": round(blk.count(0) * 100 / len(blk), 1) if blk else 0,
            "ff_pct": round(blk.count(0xFF) * 100 / len(blk), 1) if blk else 0,
        })

    strings = [
        {"file_offset": m.start() + copier, "text": m.group().decode("ascii")[:120]}
        for m in re.finditer(rb"[\x20-\x7E]{%d,}" % args.min_string, data)
    ]

    report = {
        "file": str(path),
        "size_bytes": size,
        "size_hex": hex(size),
        "copier_header_bytes": copier,
        "md5": hashlib.md5(data).hexdigest(),
        "sha1": hashlib.sha1(data).hexdigest(),
        "sha256": hashlib.sha256(data).hexdigest(),
        "crc32": f"{binascii.crc32(data) & 0xFFFFFFFF:08X}",
        "plausible_header": chosen,
        "headers": {"LoROM": lorom, "HiROM": hirom},
        "banks_32kib": banks,
        "string_count": len(strings),
        "strings": strings,
    }

    if chosen:
        print(f"Titel        : {chosen['title_ascii']!r}")
        print(f"Mapping      : {ROM_SIZE_NAMES.get(chosen['map_mode'], hex(chosen['map_mode']))}")
        print(f"ROM-grootte  : code 0x{chosen['rom_size_code']:02X} -> "
              f"{chosen['rom_size_declared_kib']} KiB gedeclareerd; "
              f"bestand is {size} bytes (0x{size:X})")
        print(f"Complement XOR checksum: 0x{chosen['complement_xor_checksum']:04X} "
              f"(0xFFFF = geldig)")
        print(f"Vectorwoorden vanaf $FFE0: {' '.join(chosen['vector_words_from_cpu_FFE0'])}")
    else:
        print("Geen geloofwaardige interne header gevonden "
              "(controleer LoROM/HiROM/copier-header handmatig).", file=sys.stderr)

    print(f"\nSHA256       : {report['sha256']}")
    print(f"CRC32        : {report['crc32']}")
    print("\nEntropie per 32 KiB-blok (hoog ~7 = gecomprimeerd/gesampled, laag + veel 0x00 = tiles/code):")
    for b in banks:
        print(f"  {b['file_offset']:06X}: entropie {b['entropy']:.3f}  "
              f"zero {b['zero_pct']:5.1f}%  FF {b['ff_pct']:5.1f}%")

    interesting = [s for s in strings
                   if any(k in s["text"] for k in ("TEST", "NATSUME", "PROGRAM", "GRAPHIC", "SOUND"))]
    if interesting:
        print("\nInteressante strings (TEST/credits):")
        for s in interesting[:40]:
            print(f"  {s['file_offset']:06X}: {s['text']}")

    if args.json:
        Path(args.json).write_text(json.dumps(report, indent=2))
        print(f"\nJSON-rapport geschreven naar {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
