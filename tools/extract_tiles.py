#!/usr/bin/env python3
"""
extract_tiles.py — SNES-planar tiles naar PNG decoderen (alleen stdlib).

SNES 4bpp-tile (8x8) = 32 byte, plannar in paren:
  bytegroep 0: plane0/plane1 per rij (rij*2 + plane)
  bytegroep 1: plane2/plane3 per rij (8 + rij*2 + (plane-2))
2bpp = 16 byte (1 groep), 3bpp = 24 byte, 8bpp = 2x 4bpp-structuur (64 byte).

Gebruik:
    python3 tools/extract_tiles.py rom/mmpr-fighting-edition-usa.sfc \
        --offset 0x80000 --tiles 512 --bpp 4 --columns 16 \
        --out extracted/testregion.png

De PNG is een grijswaarden-visualisatie van de tile-indexen. Voor echte
sprites moet je later de juiste CGRAM-paletten toepassen — dit script is
bedoeld om te herkennen óf een ROM-regio leesbare tiles bevat, of ruis
(= vermoedelijk gecomprimeerd).
"""
import argparse
import struct
import zlib
from pathlib import Path


def decode_tile(raw: bytes, bpp: int) -> list[list[int]]:
    """Geef 8x8 pixels (tile-indexen 0..2**bpp-1) terug."""
    px = [[0] * 8 for _ in range(8)]
    bytes_per_plane_row_group = 16  # 8 rijen x 2 planes

    def plane_byte(plane: int, row: int) -> int:
        # planes komen in paren: (0,1), (2,3), (4,5), (6,7)
        pair = plane // 2
        off = pair * bytes_per_plane_row_group + row * 2 + (plane % 2)
        return raw[off] if off < len(raw) else 0

    for y in range(8):
        for x in range(8):
            v = 0
            for plane in range(bpp):
                bit = (plane_byte(plane, y) >> (7 - x)) & 1
                v |= bit << plane
            px[y][x] = v
    return px


def write_png(path: Path, width: int, height: int, rows: list[bytes]) -> None:
    """Schrijf een 8-bit grayscale PNG met alleen stdlib (zlib)."""
    def chunk(tag: bytes, data: bytes) -> bytes:
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    raw = b"".join(b"\x00" + row for row in rows)  # filter-type 0 per scanline
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw))
           + chunk(b"IEND", b""))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("rom")
    ap.add_argument("--offset", required=True, help="file-offset hex, bijv. 0x80000")
    ap.add_argument("--tiles", type=int, default=256)
    ap.add_argument("--bpp", type=int, default=4, choices=(2, 3, 4, 8))
    ap.add_argument("--columns", type=int, default=16)
    ap.add_argument("--scale", type=int, default=2, help="pixelschaal per tilepixel")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    data = Path(args.rom).read_bytes()
    offset = int(args.offset, 0)
    tile_bytes = {2: 16, 3: 24, 4: 32, 8: 64}[args.bpp]
    max_index = (1 << args.bpp) - 1

    cols = args.columns
    rows_of_tiles = (args.tiles + cols - 1) // cols
    width, height = cols * 8 * args.scale, rows_of_tiles * 8 * args.scale
    # grayscale: index 0 = zwart (transparant), rest lineair oplopend
    img = [bytearray(width) for _ in range(height)]

    for t in range(args.tiles):
        raw = data[offset + t * tile_bytes: offset + (t + 1) * tile_bytes]
        if len(raw) < tile_bytes:
            break
        tile = decode_tile(raw, args.bpp)
        tx, ty = (t % cols) * 8, (t // cols) * 8
        for y in range(8):
            for x in range(8):
                v = tile[y][x]
                g = 0 if v == 0 else int(40 + 215 * v / max_index)
                for dy in range(args.scale):
                    row = img[(ty + y) * args.scale + dy]
                    for dx in range(args.scale):
                        row[(tx + x) * args.scale + dx] = g

    write_png(Path(args.out), width, height, [bytes(r) for r in img])
    print(f"{args.tiles} tiles ({args.bpp}bpp) vanaf {offset:#x} -> {args.out} ({width}x{height})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
