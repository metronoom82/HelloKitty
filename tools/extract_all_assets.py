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
    $8A:$100-$1CC) -> previews uit de scène-blobdicts (bank15-init-uploads).
  Frames worden met de loadsim-cache gerenderd
  (render_frame.py --loadsim): cumulatieve $07C0-cache over alle modules
  in (bank,id)-volgorde, resterende missers continuïteit-gevuld.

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


def snes_offset(tx: int, ty: int) -> int:
    # SNES-hardwarefetch: subtile (tx,ty) op tile-offset tx + 16*ty
    # (rijen op stride 16 tiles = $100 woorden; de $A800-chunkdestinaties).
    return tx + ty * 16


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
                 "--module", spec, "--loadsim", "--out", str(out_png)],
                capture_output=True, text=True)
            dims = re.search(r": (\d+)x(\d+)", r.stdout)
            mcount = re.search(r"(\d+) tile-misses", r.stdout)
            fcount = re.search(r"(\d+) loadsim-gevuld", r.stdout)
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
                nfilled = int(fcount.group(1)) if fcount else 0
                note = (f"loadsim: cumulatieve cache t/m deze module; "
                        f"{nfilled} continuïteit-gevuld; magenta=geen kandidaat")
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
    # VRAM-bron per static = de blob-uploads van de bank15-init-scope waarin
    # de draw-site draait (woordregio's $0000/$1000/$2000). Herkomst:
    # upload-asm ($99AE/$9897-decode + DMA) in entry0/entry16/entry32 en de
    # $938D-resp. $9B88-dispatchergroepen, gamesim-provenance (snapshots) en
    # oogverificatie van elke preview. Fetch = SNES-hardwarelayout
    # (offset tx + 16*ty); tileNum = W & $1FF met OBJ-basis $0000.
    def _blob_bytes(n: int) -> bytes:
        return (root.parent / "blobs" / f"blob-{n:03d}.bin").read_bytes()

    SCENES = {
        "S0":  {0x0000: _blob_bytes(96),  0x1000: _blob_bytes(97),  0x2000: _blob_bytes(98)},
        "S16": {0x0000: _blob_bytes(99),  0x1000: _blob_bytes(97),  0x2000: _blob_bytes(98)},
        "S32": {0x0000: _blob_bytes(100), 0x1000: _blob_bytes(101), 0x2000: _blob_bytes(98)},
        "G2a": {0x0000: _blob_bytes(208), 0x1000: _blob_bytes(209), 0x2000: _blob_bytes(210)},
        "G3":  {0x0000: _blob_bytes(224), 0x1000: _blob_bytes(225), 0x2000: _blob_bytes(98)},
    }
    SCENE_BY_ID = {
        0x100: "S0", 0x104: "S0", 0x108: "S0", 0x10C: "S0", 0x110: "S0",
        0x114: "S0", 0x120: "S0", 0x124: "S0", 0x160: "S0",
        0x118: "S16", 0x11C: "S16",
        0x128: "S32", 0x12C: "S32", 0x130: "S32",
        0x134: "G2a", 0x138: "G2a", 0x13C: "G2a", 0x190: "G2a", 0x198: "G2a",
        0x1C8: "G3", 0x1CC: "G3",
    }
    # $E4 uit de code-contexten (bank15): standaard $2000; $3000 voor deze ids.
    # (Beïnvloedt alleen priority-bit, niet tileNum/palet — wel genoteerd.)
    E4_BY_ID = {0x108: 0x3000, 0x10C: 0x3000, 0x134: 0x3000, 0x190: 0x3000,
                0x198: 0x3000, 0x1C8: 0x3000, 0x1CC: 0x3000}

    def palette_of(idx: int):
        return [bgr555(rom.word(0xA8, 0x9824 + 2 * (idx * 16 + i))) for i in range(16)]

    tile_cache_scene: dict[tuple[int, int], list] = {}

    def get_tile_scene(scene: dict, wa: int):
        data = scene.get(wa & ~0xFFF)
        if data is None:
            return None
        off = (wa & 0xFFF) * 2
        if off + 32 > len(data):
            return None
        key = (id(data), off)
        if key not in tile_cache_scene:
            tile_cache_scene[key] = decode_tile(data[off:off + 32], 4)
        return tile_cache_scene[key]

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
        e4val = E4_BY_ID.get(mid, 0x2000)
        e8v = e4val & 0x78FF
        eav = e4val & 0x0700  # $E6 = 0 in alle statische aanroepen
        placements = []
        for (px, py, at) in parts:
            w = (((at & 0xCFFF) ^ e8v) + eav) & 0xFFFF
            base = (w & 0x1FF) * 16  # OBJ-basis $0000 in deze scenes
            part_px = 32 if at & 0x2000 else 16
            n = part_px // 8
            pal = (w >> 9) & 7
            hf, vf = (w >> 14) & 1, (w >> 15) & 1
            for ty in range(n):
                for tx in range(n):
                    stx = (n - 1 - tx) if hf else tx
                    sty = (n - 1 - ty) if vf else ty
                    swa = base + snes_offset(stx, sty) * 16
                    placements.append((px + tx * 8, py + ty * 8, swa, pal, hf, vf))
        minx = min(p[0] for p in placements) - 8
        miny = min(p[1] for p in placements) - 8
        maxx = max(p[0] for p in placements) + 8
        maxy = max(p[1] for p in placements) + 8
        width, height = maxx - minx, maxy - miny
        if aval == 0x8020:
            # object-specifiek: $E4/$E6 komen per object uit $A63E/$B59E-tabellen
            rows.append({
                "asset_id": name, "type": "STATIC_PARTLIST", "category": "hud_statisch",
                "bank": f"${bank:02X}", "id": f"${mid:03X}", "size_bytes": "",
                "parts": len(parts), "records": "", "width": width, "height": height,
                "misses": "", "file": "",
                "notes": "$8020: $E4/$E6 per object uit tabellen ($A63E/$B59E); geen eenduidige preview",
            })
            continue
        scene_name = SCENE_BY_ID[mid]
        scene = SCENES[scene_name]
        scale = 2
        buf = bytearray(width * scale * height * scale * 4)
        pal_cache: dict[int, list] = {}
        misses = 0

        for (sx, sy, swa, pal, hf, vf) in placements:
            pix = get_tile_scene(scene, swa)
            present = pix is not None
            if not present:
                misses += 1
                pix = [[1] * 8 for _ in range(8)]
            if pal not in pal_cache:
                pal_cache[pal] = palette_of(pal)
            prgb = pal_cache[pal]
            for ty in range(8):
                for tx in range(8):
                    v = pix[7 - ty if vf else ty][7 - tx if hf else tx]
                    cx, cy = sx - minx + tx, sy - miny + ty
                    if not (0 <= cx < width and 0 <= cy < height):
                        continue
                    if v == 0 and present:
                        continue  # kleur 0 = transparant
                    r_, g_, b_ = (255, 0, 255) if not present else prgb[v]
                    for dy in range(scale):
                        for dx in range(scale):
                            i = ((cy * scale + dy) * width * scale + cx * scale + dx) * 4
                            buf[i:i + 4] = bytes((r_, g_, b_, 255))
        out_png = root / "static_hud" / f"{name}.png"
        write_png_rgba(out_png, width * scale, height * scale, bytes(buf))
        rows.append({
            "asset_id": name, "type": "STATIC_PARTLIST", "category": "hud_statisch",
            "bank": f"${bank:02X}", "id": f"${mid:03X}", "size_bytes": "",
            "parts": len(parts), "records": "", "width": width, "height": height,
            "misses": misses, "file": str(out_png),
            "notes": (f"$A27F statisch pad $E4=${e4val:04X}; scene {scene_name} "
                      f"(bank15-init blob-uploads), SNES-fetch, {misses} missers"),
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
