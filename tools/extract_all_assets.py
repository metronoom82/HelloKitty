#!/usr/bin/env python3
"""
extract_all_assets.py — Alles los: elke graphics-asset apart exporteren.

Bouwstenen (allemaal byte/code-geverifieerd, zie docs/SPRITE_MAP.md):
  * 966 descriptor-modules -> samengestelde sprite-frames
    (tools/render_frame.py, stap 3) in extracted/assets/sprites/
  * 264 blobs ($AF:8000) -> gedecodeerde .bin + previews:
      subtype 1 (LZ)  = tile-data  -> tileset-sheets (extracted/assets/tilesets/)
      subtype 2 (RLE) = woord-data -> tilemap-index-sheets (extracted/assets/tilemaps/)
    De .bin-bestanden staan ook in extracted/blobs/ (extract_sprites.py).
  * statische $00:A27F-partlijsten (HUD/meters/menu-onderdelen, o.a.
    $8A:$100-$1CC) -> alleen partlist-data + geometrie in het register.
    Let op: hun tiles komen uit de VRAM-cache van op dat moment geladen
    modules; een betrouwbare preview vereist load-set-simulatie.

Register: inventory/asset_catalog.csv (type per asset + bewijs/notities).
Alleen stdlib. Vereist rom/ + extracted/sprites/modules.json.

Gebruik:
    python3 tools/extract_all_assets.py rom/mmpr-fighting-edition-usa.sfc
"""
import argparse
import csv
import json
import re
import struct
import subprocess
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from extract_tiles import decode_tile  # noqa: E402


def lorom(exp_bank: int, addr: int) -> int:
    return (exp_bank - 0x80) * 0x8000 + (addr - 0x8000)


class Rom:
    def __init__(self, data: bytes):
        self.d = data

    def word(self, exp_bank: int, addr: int) -> int:
        return struct.unpack_from("<H", self.d, lorom(exp_bank, addr))[0]


def write_png_rgba(path: Path, width: int, height: int, rgba: bytes) -> None:
    def chunk(tag: bytes, data: bytes) -> bytes:
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    stride = width * 4
    raw = b"".join(b"\x00" + rgba[y * stride:(y + 1) * stride] for y in range(height))
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw))
           + chunk(b"IEND", b""))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png)


def bgr555(word: int) -> tuple[int, int, int]:
    return ((word & 0x1F) << 3 | (word & 0x1F) >> 2,
            ((word >> 5) & 0x1F) << 3 | ((word >> 5) & 0x1F) >> 2,
            ((word >> 10) & 0x1F) << 3 | ((word >> 10) & 0x1F) >> 2)


def tile_sheet_png(path: Path, rom_data: bytes, cols: int) -> tuple[int, int]:
    """Lineaire 4bpp-tiles als grijs sheet. Geeft (tiles, ) terug via grootte."""
    n_tiles = len(rom_data) // 32
    rows = (n_tiles + cols - 1) // cols
    w, h = cols * 8, rows * 8
    buf = bytearray(w * h * 4)
    for i in range(w * h):
        buf[i * 4:i * 4 + 4] = bytes((24, 24, 24, 255))
    for t in range(n_tiles):
        px = decode_tile(rom_data[t * 32:(t + 1) * 32], 4)
        ox, oy = (t % cols) * 8, (t // cols) * 8
        for y in range(8):
            for x in range(8):
                v = px[y][x]
                if v == 0:
                    continue
                c = 40 + v * 13
                i = ((oy + y) * w + ox + x) * 4
                buf[i:i + 4] = bytes((c, c, c, 255))
    write_png_rgba(path, w, h, bytes(buf))
    return n_tiles


def tilemap_index_png(path: Path, data: bytes, cols: int = 32) -> int:
    """Woord-RLE output als tilemap-index sheet: helderheid ~ tile-index."""
    words = struct.unpack(f"<{len(data) // 2}H", data[:len(data) // 2 * 2])
    rows = (len(words) + cols - 1) // cols
    w, h = cols * 8, rows * 8
    buf = bytearray(w * h * 4)
    for i in range(w * h):
        buf[i * 4:i * 4 + 4] = bytes((16, 16, 16, 255))
    for idx, entry in enumerate(words):
        tile = entry & 0x3FF
        c = 30 + min(200, tile)
        ox, oy = (idx % cols) * 8, (idx // cols) * 8
        for y in range(8):
            for x in range(8):
                i = ((oy + y) * w + ox + x) * 4
                buf[i:i + 4] = bytes((c, c, c, 255))
    write_png_rgba(path, w, h, bytes(buf))
    return len(words)


def parse_parts(rom: Rom, bank: int, mid: int) -> list[tuple[int, int, int]] | None:
    ptr = rom.word(bank, 0x8000 + mid)
    if ptr == 0xFFFF:
        return None
    o = lorom(bank, ptr)
    out = []
    for i in range(512):
        x, y, at = struct.unpack_from("<hhH", rom.d, o + 6 * i)
        if x == 0x7FFF:
            break
        out.append((x, y, at))
    return out


def quad_offset(tx: int, ty: int, n: int) -> int:
    if n == 4:
        return ((tx >> 1) + (ty >> 1) * 2) * 16 + (ty & 1) * 2 + (tx & 1)
    return ty * n + tx


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("rom")
    ap.add_argument("--manifest", default="extracted/sprites/modules.json")
    ap.add_argument("--out-root", default="extracted/assets")
    ap.add_argument("--catalog", default="inventory/asset_catalog.csv")
    ap.add_argument("--skip-frames", action="store_true",
                    help="sla het renderen van alle 966 frames over")
    args = ap.parse_args()

    rom_path = Path(args.rom)
    rom = Rom(rom_path.read_bytes())
    manifest = json.loads(Path(args.manifest).read_text())
    root = Path(args.out_root)
    for d in ("sprites", "tilesets", "tilemaps", "static_hud", "blobs"):
        (root / d).mkdir(parents=True, exist_ok=True)

    rows: list[dict] = []

    # --- 1. alle sprite-frames -------------------------------------------------
    if not args.skip_frames:
        print("render alle module-frames ...")
        for m in manifest["modules"]:
            bank = int(m["bank_expanded"].replace("$", ""), 16)
            mid = int(m["module_id"].replace("$", ""), 16)
            spec = f"{bank:02X}:{mid:03X}"
            out_png = root / "sprites" / f"{m['id'].replace('$', '')}.png"
            r = subprocess.run(
                [sys.executable, "tools/render_frame.py", str(rom_path),
                 "--module", spec, "--out", str(out_png)],
                capture_output=True, text=True)
            dims = re.search(r": (\d+)x(\d+)", r.stdout)
            mcount = re.search(r"(\d+) tile-misses", r.stdout)
            pcount = re.search(r"(\d+) parts", r.stdout)
            w = int(dims.group(1)) if dims else ""
            h = int(dims.group(2)) if dims else ""
            misses = int(mcount.group(1)) if mcount else ""
            nparts = int(pcount.group(1)) if pcount else ""
            if r.returncode != 0:
                cat = "geen_frame"
                note = (r.stderr.strip().splitlines() or [""])[-1][:80]
                out_png = Path("")
            else:
                if nparts == 1:
                    cat = "effect_icon_1part"
                elif isinstance(h, int) and h >= 80:
                    cat = "fighter_candidate_groot"
                elif isinstance(h, int) and h <= 40:
                    cat = "klein_effect_hud_kandidaat"
                else:
                    cat = "sprite"
                note = "eigen records gesimuleerd; magenta=subtile uit gedeelde cache-slot"
            rows.append({
                "asset_id": m["id"], "type": "SPRITE_FRAME", "category": cat,
                "bank": m["bank_expanded"], "id": m["module_id"],
                "size_bytes": "", "parts": nparts,
                "records": len(m["records"]), "width": w, "height": h,
                "misses": misses, "file": str(out_png) if r.returncode == 0 else "",
                "notes": note,
            })
        print(f"  frames klaar: {len(rows)}")

    # --- 2. blobs: tilesets (subtype1) + tilemaps (subtype2) -------------------
    known_blob_notes = {
        32: ("menu_titel_logo", "visueel bevestigd titel-logo (256 tiles)"),
        8: ("titel_tileset", "code $00:AD50-ish routine: -> VRAM $5800"),
        10: ("titel_tileset", "code $00:AD50-ish routine: -> VRAM $7000"),
        12: ("titel_hud_tilemap", "code: -> WRAM $7E:A800 (upload $8C68 -> VRAM $6380)"),
        13: ("titel_hud_tilemap", "code: -> WRAM $7E:A900 (upload $8C68 -> VRAM $7E80)"),
    }
    for b in manifest["blobs"]:
        idx = b["index"]
        data = (Path("extracted") / b["bin"]).read_bytes() \
            if (Path("extracted") / b["bin"]).exists() else b""
        dst_bin = root / "blobs" / f"blob-{idx:03d}.bin"
        dst_bin.write_bytes(data)
        if b["subtype"] == 1:
            n_tiles = tile_sheet_png(root / "tilesets" / f"blob-{idx:03d}.png", data, cols=16)
            typ, detail = "BG_TILESET", f"{n_tiles} tiles"
            cat = "tileset"
        else:
            n_words = tilemap_index_png(root / "tilemaps" / f"blob-{idx:03d}.png", data)
            typ, detail = "BG_TILEMAP", f"{n_words} woorden"
            cat = "tilemap"
        note = ""
        if idx in known_blob_notes:
            cat, note = known_blob_notes[idx]
        rows.append({
            "asset_id": f"BLOB-{idx:03d}", "type": typ, "category": cat,
            "bank": b["src_bank_expanded"], "id": f"${idx:03X}",
            "size_bytes": b["size"], "parts": "", "records": "",
            "width": "", "height": "", "misses": "",
            "file": str(root / ("tilesets" if b["subtype"] == 1 else "tilemaps")
                        / f"blob-{idx:03d}.png"),
            "notes": f"{detail}; subtype={b['subtype']}; bin={dst_bin}" + (f"; {note}" if note else ""),
        })

    # --- 3. statische $A27F-partlijsten (HUD/meters/menu-onderdelen) ----------
    # Union-pool: alle modules uploaden (base $00 en $18), laatste wint per slot.
    pool: dict[int, int] = {}
    for m in manifest["modules"]:
        for rec in m["records"]:
            for e0 in (0, 0x18):
                byteoff = rec["tileWord"] + e0
                if byteoff < 0 or byteoff + 1 >= 64:
                    continue
                dest = rom.word(0x80, 0xA7B8 + byteoff)
                for k, ch in enumerate(rec["chunks"]):
                    for j in range(4):
                        pool[dest + k * 0x100 + j * 16] = ch["file_offset"] + j * 32

    def palette_of(idx: int):
        return [bgr555(rom.word(0xA8, 0x9824 + 2 * (idx * 16 + i))) for i in range(16)]

    static_a_values = [0x8020, 0x8100, 0x8104, 0x8108, 0x810C, 0x8110, 0x8114,
                       0x8118, 0x811C, 0x8120, 0x8124, 0x8128, 0x812C, 0x8130,
                       0x8134, 0x8138, 0x813C, 0x8160, 0x8190, 0x8198, 0x81C8, 0x81CC]
    for aval in static_a_values:
        bank = ((aval >> 14) & 3) + 0x88
        mid = aval & 0xFFF
        parts = parse_parts(rom, bank, mid)
        name = f"STAT-{bank:02X}-{mid:03X}"
        if not parts:
            rows.append({
                "asset_id": name, "type": "STATIC_PARTLIST", "category": "hud_statisch",
                "bank": f"${bank:02X}", "id": f"${mid:03X}", "size_bytes": "",
                "parts": 0, "records": "", "width": "", "height": "", "misses": "",
                "file": "", "notes": "$00:A27F-aanroep gevonden; geen partlijst op $8000+id",
            })
            continue
        # bbox uit partposities + groottes. Geen tile-render: de tiles zijn
        # VRAM-cache-resident en pas betrouwbaar met de exacte load-set.
        minx, miny, maxx, maxy = 10**9, 10**9, -10**9, -10**9
        misses = 0
        total_sub = 0
        for (px, py, at) in parts:
            w = ((at & 0xCFFF) ^ 0x2000) & 0xFFFF  # statisch pad: $E4=$2000, $E6=0
            tile = w & 0x1FF
            base = 0x4000 + tile * 16
            part_px = 32 if at & 0x2000 else 16
            n = part_px // 8
            hf, vf = (w >> 14) & 1, (w >> 15) & 1
            minx, miny = min(minx, px), min(miny, py)
            maxx, maxy = max(maxx, px + part_px), max(maxy, py + part_px)
            for ty in range(n):
                for tx in range(n):
                    stx = (n - 1 - tx) if hf else tx
                    sty = (n - 1 - ty) if vf else ty
                    swa = base + quad_offset(stx, sty, n) * 16
                    total_sub += 1
                    if swa not in pool:
                        misses += 1
        rows.append({
            "asset_id": name, "type": "STATIC_PARTLIST", "category": "hud_statisch",
            "bank": f"${bank:02X}", "id": f"${mid:03X}", "size_bytes": "",
            "parts": len(parts), "records": "",
            "width": maxx - minx, "height": maxy - miny,
            "misses": misses, "file": "",
            "notes": (f"$00:A27F statisch pad ($E4=$2000); tiles cache-resident "
                      f"(load-set nodig); union-pool mist {misses}/{total_sub} subtiles"),
        })

    # --- catalogus --------------------------------------------------------------
    cat_path = Path(args.catalog)
    cat_path.parent.mkdir(parents=True, exist_ok=True)
    fields = ["asset_id", "type", "category", "bank", "id", "size_bytes", "parts",
              "records", "width", "height", "misses", "file", "notes"]
    with cat_path.open("w", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=fields)
        wr.writeheader()
        wr.writerows(rows)

    from collections import Counter
    print("catalogus:", cat_path, f"({len(rows)} assets)")
    print(Counter(r["type"] for r in rows))
    print(Counter(r["category"] for r in rows if r["type"] == "SPRITE_FRAME"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
