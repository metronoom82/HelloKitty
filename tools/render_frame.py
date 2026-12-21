#!/usr/bin/env python3
"""
render_frame.py — Componeer één sprite-frame uit een descriptor-module.

Combineert (100% byte-geverifieerd, zie docs/SPRITE_MAP.md "Stap 1"):
  * partlijst uit banken $88-$8B (pointer op $8000+id; contiguous
    6-byte records [x][y][attr], terminator = record met x=$7FFF),
  * tile-uploads via $00:A750-records (modules.json) naar VRAM-slots
    ($00:A7B8-tabel, cache-index = tileWord + $E0-basis),
  * $00:A283-tileformule: W = ((attr & $CFFF) ^ (objAttr&$7800))
    + ((objAttr&$0700) | tilebase), tileNum = W & $1FF,
  * sprite-grootte per part: ruwe part-attr bit13 schakelt via de
    $A37D-hoogtetabel het OAM-size-bit. Met $2101=$60 (alle traces)
    betekent bit13=1 een 32x32-sprite en bit13=0 een 16x16-sprite.
    32x32-fetch = kwadrant-layout (kwadranten op tile-stride 16,
    exact de $A800/$8A39-chunklayout); 16x16 = raster.
  * palette-bronnen uit $A8:$9824 (BGR555, 16 kleuren per palet).

Gebruik:
    python3 tools/render_frame.py rom/mmpr-fighting-edition-usa.sfc \
        --module 88:004 --out extracted/frames/MOD-88-004.png
    python3 tools/render_frame.py rom/...sfc --module 88:110 \
        --selector 0 --attr 0x0000 --scale 2 --out ...

Vereist extracted/sprites/modules.json (maak met tools/extract_sprites.py).
Alleen stdlib.
"""
import argparse
import json
import struct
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

    def bytes_at(self, exp_bank: int, addr: int, n: int) -> bytes:
        o = lorom(exp_bank, addr)
        return self.d[o:o + n]


def bgr555(word: int) -> tuple[int, int, int]:
    r = (word & 0x001F) << 3 | (word & 0x001F) >> 2
    g = ((word >> 5) & 0x001F) << 3 | ((word >> 5) & 0x001F) >> 2
    b = ((word >> 10) & 0x001F) << 3 | ((word >> 10) & 0x001F) >> 2
    return (r, g, b)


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


def parse_module_spec(spec: str) -> tuple[int, int]:
    s = spec.replace("$", "").replace("-", ":")
    bank_s, id_s = s.split(":")
    bank = int(bank_s, 16)
    mid = int(id_s, 16)
    if bank < 0x80:  # mirror-bank gegeven -> expanded
        bank += 0x80
    return bank, mid


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("rom")
    ap.add_argument("--module", required=True, help="bank:id hex, bijv. 88:004")
    ap.add_argument("--manifest", default="extracted/sprites/modules.json")
    ap.add_argument("--selector", type=int, default=0,
                    help="$1402-selector (0-3): kies $8650/$A277-tabelentry")
    ap.add_argument("--attr", type=lambda s: int(s, 0), default=0,
                    help="object-attr $1382 (hex, bijv. 0x2000)")
    ap.add_argument("--objx", type=int, default=0)
    ap.add_argument("--objy", type=int, default=0)
    ap.add_argument("--scrollx", type=int, default=0)
    ap.add_argument("--scrolly", type=int, default=0)
    ap.add_argument("--objbase", type=lambda s: int(s, 0), default=0x4000,
                    help="OBJ VRAM-basis in woorden (hex, def. $4000 = $210B=$04)")
    ap.add_argument("--palette-base", type=int, default=0,
                    help="tel op bij finale palet-index voor bronpalet in $A8:$9824")
    ap.add_argument("--scale", type=int, default=1)
    ap.add_argument("--mode", choices=("full", "engine"), default="full",
                    help="full = alle parts tekenen (extractie); engine = "
                         "SNES-schermclipping zoals $A283 toepassen")
    ap.add_argument("--part-size", default="auto", choices=("auto", "8", "16", "32"),
                    help="sprite-grootte per part in pixels; auto = bit13 "
                         "van de ruwe part-attr (1=32x32, 0=16x16 bij $2101=$60)")
    ap.add_argument("--layout", choices=("raster", "morton", "quadrant", "perm"), default="quadrant",
                    help="tile-volgorde binnen grote sprites: raster, Morton (Z-order) "
                         "of quadrant (SNES 32x32-fetch, kwadrant-stride 16)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--perm", default=None,
                    help="layout=perm: tile-offset per (tx,ty) rasterpositie, bijv. 0,1,2,3")
    ap.add_argument("--debug", action="store_true", help="print part-tabel")
    args = ap.parse_args()

    rom = Rom(Path(args.rom).read_bytes())
    bank, mid = parse_module_spec(args.module)

    manifest = json.loads(Path(args.manifest).read_text())
    mod = None
    for m in manifest["modules"]:
        if int(m["bank_expanded"].replace("$", ""), 16) == bank and \
           int(m["module_id"].replace("$", ""), 16) == mid:
            mod = m
            break
    if mod is None:
        print(f"module {args.module} niet in manifest", file=sys.stderr)
        return 2

    sel = args.selector
    if not 0 <= sel <= 3:
        print(f"selector moet 0-3 zijn (tabel heeft 4 entries), kreeg {sel}",
              file=sys.stderr)
        return 2
    e0_base = rom.word(0x83, 0x8650 + 2 * sel)   # $03:$8650[sel]
    e6_base = rom.word(0x80, 0xA277 + 2 * sel)   # $00:$A277[sel]
    obj_attr = args.attr & 0xFFFF
    e4 = obj_attr & 0x7E00
    e8 = e4 & 0x78FF
    ea = (e4 & 0x0700) | e6_base

    # VRAM word-adres -> ROM file-offset van tile (32 bytes, 4bpp),
    # door $A750/$A800/$8A39-uploads van deze module te simuleren.
    vram_tiles: dict[int, int] = {}
    for rec in mod["records"]:
        cache_idx = rec["tileWord"] + e0_base
        dest_word = rom.word(0x80, 0xA7B8 + cache_idx)
        for k, chunk in enumerate(rec["chunks"]):
            base_word = dest_word + k * 0x100
            for j in range(4):
                vram_tiles[base_word + j * 16] = chunk["file_offset"] + j * 32

    # Partlijst: pointer op $8000+id, contiguous 6-byte records,
    # terminator = record met x == $7FFF (word-waarde).
    parts = []
    ptr = rom.word(bank, 0x8000 + mid)
    if ptr != 0xFFFF:
        o = lorom(bank, ptr)
        for i in range(512):
            x, y, at = struct.unpack_from("<hhH", rom.d, o + 6 * i)
            if x == 0x7FFF:
                break
            parts.append((x, y, at))
        else:
            print("waarschuwing: geen $7FFF-terminator in partlijst", file=sys.stderr)

    # Paletten uit $A8:$9824 (16 woorden elk, BGR555).
    def palette(idx: int) -> list[tuple[int, int, int]]:
        src = idx + args.palette_base
        words = [rom.word(0xA8, 0x9824 + 2 * (src * 16 + i)) for i in range(16)]
        return [bgr555(w) for w in words]

    pal_cache: dict[int, list[tuple[int, int, int]]] = {}

    perm_table = [int(v) for v in args.perm.split(",")] if args.perm else None

    def sub_offset(tx: int, ty: int, n: int) -> int:
        if args.layout == "perm":
            return perm_table[ty * n + tx]
        if args.layout == "quadrant":
            # SNES 32x32-fetch: kwadranten (16x16) op tile-stride 16
            # (=$100 woorden, exact de $A800/$8A39-chunklayout);
            # binnen een kwadrant 2x2 tiles raster. Voor 16x16 sprites
            # degenerateert dit naar raster.
            if n == 4:
                return ((tx >> 1) + (ty >> 1) * 2) * 16 + (ty & 1) * 2 + (tx & 1)
            return ty * n + tx
        if args.layout == "raster":
            return ty * n + tx
        # Morton/Z-order: bits interleave (x0,y0,x1,y1,...)
        off, bit = 0, 1
        x, y = tx, ty
        while x or y:
            off |= (x & 1) * bit
            off |= (y & 1) * bit * 2
            x >>= 1
            y >>= 1
            bit <<= 2
        return off

    drawn, skipped, missing = 0, 0, 0
    placements = []  # (sx, sy, word_addr, pal, hflip, vflip) per 8x8-subtile
    for (px, py, at) in parts:
        sx16 = (px + args.objx - args.scrollx) & 0xFFFF
        sy16 = (py + args.objy - args.scrolly) & 0xFFFF
        xvis = sx16 <= 0x00FF or sx16 >= 0xFFE0
        yvis = sy16 <= 0x00DF or sy16 >= 0xFFE0
        w = ((at & 0xCFFF) ^ e8) + ea & 0xFFFF
        tile_num = w & 0x01FF
        word_addr = args.objbase + tile_num * 16
        # Grootte: $A283 toggelt het hoge-tabel-size-bit op de RUWE
        # part-attr bit13 (initieel $AA => bit=1; bit13=0 -> EOR -> klein).
        if args.part_size == "auto":
            part_px = 32 if at & 0x2000 else 16
        else:
            part_px = int(args.part_size)
        n_sub = part_px // 8
        if args.debug:
            print(f"part x={px:5d} y={py:5d} attr=${at:04X} -> W=${w:04X} "
                  f"tile=${tile_num:03X} VRAMword=${word_addr:04X} size={part_px} "
                  f"pal={(w >> 9) & 7} H={(w >> 14) & 1} V={(w >> 15) & 1} "
                  f"vis={xvis and yvis} {'HIT' if word_addr in vram_tiles else 'MISS'}")
        if args.mode == "engine" and not (xvis and yvis):
            skipped += 1
            continue
        sx = sx16 - 0x10000 if sx16 >= 0x8000 else sx16
        sy = sy16 - 0x10000 if sy16 >= 0x8000 else sy16
        pal = (w >> 9) & 7
        hf, vf = (w >> 14) & 1, (w >> 15) & 1
        for ty in range(n_sub):
            for tx in range(n_sub):
                # Bij flips spiegelt de PPU de hele sprite; de subtile-positie
                # volgt dan de gespiegelde tile-inhoud. Raster-plaatsing van
                # subtile (tx,ty) blijft de logische positie; de tile-index
                # binnen het blok wordt mee-gespiegeld via hf/vf hieronder.
                stx = (n_sub - 1 - tx) if hf else tx
                sty = (n_sub - 1 - ty) if vf else ty
                swa = word_addr + sub_offset(stx, sty, n_sub) * 16
                placements.append((sx + tx * 8, sy + ty * 8, swa, pal, hf, vf))
                if swa not in vram_tiles:
                    missing += 1
        drawn += 1

    if not placements:
        print("geen zichtbare parts om te renderen", file=sys.stderr)
        return 1

    minx = min(p[0] for p in placements) - 8
    miny = min(p[1] for p in placements) - 8
    maxx = max(p[0] for p in placements) + 8 + 8
    maxy = max(p[1] for p in placements) + 8 + 8
    width, height = maxx - minx, maxy - miny
    if width > 2048 or height > 2048:
        print(f"canvas {width}x{height} te groot — vermoedelijk geen echte "
              f"partlijst (module {args.module})", file=sys.stderr)
        return 1
    buf = bytearray(width * height * 4)  # RGBA, start transparant

    for (sx, sy, word_addr, pal, hf, vf) in placements:
        foff = vram_tiles.get(word_addr)
        if foff is None:
            px = [[1] * 8 for _ in range(8)]
        else:
            px = decode_tile(rom.d[foff:foff + 32], 4)
        if pal not in pal_cache:
            pal_cache[pal] = palette(pal)
        pal_rgb = pal_cache[pal]
        for ty in range(8):
            for tx in range(8):
                v = px[7 - ty if vf else ty][7 - tx if hf else tx]
                if v == 0 and foff is not None:
                    continue  # kleur 0 = transparant
                cx, cy = sx - minx + tx, sy - miny + ty
                if not (0 <= cx < width and 0 <= cy < height):
                    continue
                if foff is None:
                    r, g, b = 0xFF, 0x00, 0xFF
                else:
                    r, g, b = pal_rgb[v]
                i = (cy * width + cx) * 4
                buf[i:i + 4] = bytes((r, g, b, 0xFF))

    if args.scale != 1:
        s = args.scale
        out = bytearray(width * s * height * s * 4)
        for y in range(height * s):
            for x in range(width * s):
                si = ((y // s) * width + x // s) * 4
                di = (y * width * s + x) * 4
                out[di:di + 4] = buf[si:si + 4]
        buf, width, height = out, width * s, height * s

    write_png_rgba(Path(args.out), width, height, bytes(buf))
    print(f"{Path(args.out)}: {width}x{height} (ongeschaald {len(parts)} parts, "
          f"{drawn} zichtbaar, {skipped} overgeslagen, {missing} tile-misses)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
