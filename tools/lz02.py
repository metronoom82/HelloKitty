#!/usr/bin/env python3
"""lz02.py — round-trip voor de subtype-2 RLE-streams (controller $977B) van de ROM.

Zus van tools/lz03.py (dat de `$03`-LZ-streams doet). Aanleiding: na de LZ-route
bleven er sprite-contenten over die alléén in een subtype-2-blob voorkomen; om die
ook te kunnen vervangen zonder de containerlengte te veranderen, is een RLE-encoder
nodig die op dezelfde lengte terugpast.

Formaat, zoals tools/extract_sprites.py::dec_rle het byte-exact leest:
  header  [02][outBytes:u16]                       -> `size`
  als size oneven: één byte `odd` op payload-positie 0, en die byte staat
                    HELEMAAL ONDERAAN in de output
  daarna tokens, woord-gewijs (2 bytes, little-endian):
    besturingsbyte c: mode = c & 0xC0, n = c & 0x3F
      %00 -> n+1 literale woorden  (1 + 2(n+1) B, 1..64 woorden)
      %01 -> woord x (n+2) keer    (3 B, 2..65 woorden)
      %10 -> oplopende reeks  w+i  (3 B, 2..65 woorden)
      %11 -> aflopende reeks  w-i  (3 B, 2..65 woorden)
  de lus stopt zodra len(out) >= woorden*2, dus het LAATSTE token mag
  doorschieten voorbij het data-einde: die extra woorden worden afgetruncateerd.
  Bytes na het laatste token worden nooit gelezen -> opvullen is gratis.

Encoder = DP over de woordpositie (geen vlagwoord-groepen, dus hier is de DP in één
pas optimaal en snel). Keuzes per positie: literaal 1..64 woorden, of een
repeat/oploop/afloop van 2..65 woorden (met de overshoot-regel aan het einde).

  python3 tools/lz02.py zelftest          # round-trip over alle subtype-2 blobs
  python3 tools/lz02.py pas [blob]        # lengte-hoofdruim van één blob
"""
import re
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ROM_PATH = ROOT / "rom" / "mmpr-fighting-edition-usa.sfc"
BLOB_TABLE = (0xAF, 0x8000)
LIT_MAX, RUN_MAX = 64, 65          # n+1 woorden resp. n+2 woorden, n in 0..63


def lorom_off(bank_expanded, addr):
    return (bank_expanded - 0x80) * 0x8000 + (addr - 0x8000)


# ----------------------------------------------------------------- decoder
def dec_rle(src, ret_consumed=False):
    """Byte-equivalent aan extract_sprites.dec_rle, maar meldt ook de verbruikte
    payload-lengte (dat is het budget waar de encoder in moet passen)."""
    size = struct.unpack_from("<H", src, 1)[0]
    p = 3
    odd = None
    if size & 1:
        odd = src[p]
        p += 1
    words = size // 2
    out = bytearray()
    while len(out) < words * 2:
        c = src[p]
        p += 1
        mode, n = c & 0xC0, c & 0x3F
        if mode == 0x00:
            k = 2 * (n + 1)
            out += src[p:p + k]
            p += k
        elif mode == 0x40:
            w = src[p:p + 2]
            p += 2
            out += w * (n + 2)
        elif mode == 0x80:
            w = struct.unpack_from("<H", src, p)[0]
            p += 2
            for i in range(n + 2):
                out += struct.pack("<H", (w + i) & 0xFFFF)
        else:
            w = struct.unpack_from("<H", src, p)[0]
            p += 2
            for i in range(n + 2):
                out += struct.pack("<H", (w - i) & 0xFFFF)
    out = bytearray(out[:words * 2])
    if odd is not None:
        out.append(odd)
    return (bytes(out), p) if ret_consumed else bytes(out)


# ----------------------------------------------------------------- encoder
def loops(W, ws):
    """Langste repeat/oploop/afloop vanaf elke positie, in één lineaire pas
    (een kwadratische versie draait op de 64 KB-blobs minuten)."""
    herh, op, af = [1] * W, [1] * W, [1] * W
    for i in range(W - 2, -1, -1):
        herh[i] = herh[i + 1] + 1 if ws[i] == ws[i + 1] else 1
        op[i] = op[i + 1] + 1 if ws[i + 1] == (ws[i] + 1) & 0xFFFF else 1
        af[i] = af[i + 1] + 1 if ws[i + 1] == (ws[i] - 1) & 0xFFFF else 1
    return herh, op, af


def optimize(data):
    """Minimale tokenreeks voor `data` -> [(mode, n, woorden), ...] plus de odd-byte."""
    size = len(data)
    odd = data[-1] if size & 1 else None
    body = data[: (size // 2) * 2]
    W = len(body) // 2
    ws = [struct.unpack_from("<H", body, 2 * i)[0] for i in range(W)]
    herh, op, af = loops(W, ws)

    INF = float("inf")
    dp = [INF] * (W + 1)
    keus = [None] * (W + 1)
    dp[W] = 0
    for i in range(W - 1, -1, -1):
        # literaal: 1 + 2k bytes voor k woorden, k = 1..64
        for k in range(1, min(LIT_MAX, W - i) + 1):
            v = 1 + 2 * k + dp[i + k]
            if v < dp[i]:
                dp[i], keus[i] = v, (0x00, k, i)
        # runs: 3 bytes voor 2..65 woorden
        for mode, lang in ((0x40, herh[i]), (0x80, op[i]), (0xC0, af[i])):
            for k in range(2, min(RUN_MAX, lang) + 1):
                v = 3 + dp[i + k]
                if v < dp[i]:
                    dp[i], keus[i] = v, (mode, k, i)
            # overshoot aan het data-einde: het laatste token mag doorschieten,
            # de decoder truncteert. Geldig zodra de run de resterende woorden dekt.
            if i + lang >= W and W - i >= 1:
                k = min(RUN_MAX, max(2, lang))
                if 3 < dp[i]:
                    dp[i], keus[i] = 3, (mode, k, i)
    toks, i = [], 0
    while i < W:
        mode, k, start = keus[i]
        if mode == 0x00:
            toks.append((0x00, k - 1, body[2 * start:2 * start + 2 * k]))
        else:
            w = ws[start]
            toks.append((mode, k - 2, struct.pack("<H", w)))
        i += k
    return toks, odd, dp[0] if W else 0


def encode(data, pad_to=None):
    """payload (zonder de 3-byte header). `pad_to` vult op tot de originele lengte."""
    toks, odd, _ = optimize(data)
    out = bytearray()
    if odd is not None:
        out.append(odd)
    for mode, n, pak in toks:
        out.append(mode | n)
        out += pak
    if pad_to is not None:
        if len(out) > pad_to:
            raise ValueError("past niet: %d B nodig vs %d B beschikbaar (tekort %d)"
                             % (len(out), pad_to, len(out) - pad_to))
        out += bytes(pad_to - len(out))
    return bytes(out)


def container(data, pad_to=None):
    """complete blob: [subtype 2][size:u16][payload]."""
    return bytes([2]) + struct.pack("<H", len(data)) + encode(data, pad_to)


# ----------------------------------------------------------------- blobs
def blob_list(rom, subtype=None):
    base = lorom_off(*BLOB_TABLE)
    out = []
    for i in range(600):
        off, bank = struct.unpack_from("<HB", rom, base + 3 * i)
        if (off == 0 and bank == 0) or bank > 0x2F or off < 0x8000:
            break
        foff = lorom_off(bank + 0x80, off)
        st = rom[foff]
        if st not in (0, 1, 2):
            break
        if subtype is None or st == subtype:
            out.append({"index": i, "subtype": st, "file_offset": foff,
                        "bank": "$%02X" % (bank + 0x80), "addr": "$%04X" % off})
    return out


def zelftest(rom, bl):
    ok, te_lang, slecht, marge = [], [], [], []
    for b in bl:
        if b["subtype"] != 2:
            continue
        src = rom[b["file_offset"]:]
        out, consumed = dec_rle(src, True)
        orig = consumed - 3
        new = encode(out)
        marge.append((orig - len(new), b["index"], orig, len(out)))
        try:
            new = encode(out, pad_to=orig)
        except ValueError as e:
            nodig, besk, tekort = (int(x) for x in re.findall(r"\d+", str(e)))
            te_lang.append((b["index"], tekort, nodig, besk))
            continue
        if dec_rle(bytes([2]) + struct.pack("<H", len(out)) + new) == out and len(new) == orig:
            ok.append((b["index"], len(out), orig))
        else:
            slecht.append(b["index"])
    print("=== subtype-2 RLE round-trip op ECHTE ROM-blobs ===")
    print("subtype-2 blobs      :", len([b for b in bl if b["subtype"] == 2]))
    print("exact teruggelezen   :", len(ok), "in dezelfde containerlengte")
    print("niet teruggelezen    :", len(slecht), slecht[:5])
    print("te lang voor originaal:", len(te_lang))
    if te_lang:
        tek = [t[1] for t in te_lang]
        print("   tekorten (bytes)   : max %d, voorbeelden %s" % (max(tek), te_lang[:4]))
    m = [x[0] for x in marge]
    if m:
        print("vrije marge      : totaal %d B in %d blobs, gem. %.1f B, mediaan %d B, min %d B"
              % (sum(m), len(m), sum(m) / len(m), sorted(m)[len(m) // 2], min(m)))
        print("   krapste 5        : %s" % [(i, mm, "budget %d" % o) for mm, i, o, _ in sorted(marge)][:5])
    if ok:
        o = sum(x[1] for x in ok); py = sum(x[2] for x in ok)
        print("dekking          : %d B output in %d B payload (%.2f B/B)" % (o, py, o / py))
    return not slecht and not te_lang


if __name__ == "__main__":
    A = sys.argv[1:]
    rom = ROM_PATH.read_bytes()
    bl = blob_list(rom)
    if not A or A[0] == "zelftest":
        sys.exit(0 if zelftest(rom, bl) else 1)
    elif A[0] == "pas":
        bi = int(A[1]) if len(A) > 1 else 38
        b = [x for x in bl if x["index"] == bi][0]
        src = rom[b["file_offset"]:]
        out, consumed = dec_rle(src, True)
        new = encode(out)
        print("blob %d subtype %d @ %s:%s (bestandsoffset 0x%X)" % (bi, b["subtype"], b["bank"], b["addr"], b["file_offset"]))
        print("output %d B | originele payload %d B | nieuw %d B | marge %d B -> %s"
              % (len(out), consumed - 3, len(new), (consumed - 3) - len(new),
                 "past" if len(new) <= consumed - 3 else "PAST NIET"))
        print("teruggelezen identiek:", dec_rle(bytes([2]) + src[1:3] + encode(out, pad_to=consumed - 3)) == out)
    else:
        print(__doc__)
