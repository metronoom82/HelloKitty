#!/usr/bin/env python3
"""lz03.py — round-trip voor de `$03`-LZ-streams (subtype 1) van de ROM.

Aanleiding: 81 % van de VRAM-tegels staat niet letterlijk in de tegelbank maar zit
in gecomprimeerde blobs (tabel $AF:8000, header [subtype][size:u16], payload =
groepen van 16 items met een u16-vlagwoord, LSB-first: bit 0 = literal (1 B),
bit 1 = backref-token [off:11 | len-3:5] (2 B, dus lengte 3..34)). `tools/extract_sprites.py::dec_lz`
decodeert die al byte-exact; dit is de andere kant, zodat nieuwe tegeldata in de
ORIGINELE containerlengte teruggezet kan worden — de voorwaarde om "alleen sprites
te vervangen" zonder iets te verplaatsen.

Twee decoder-eigenschappen maken het veilig:
  * de lus stopt zodra `len(out) >= size`, dus bytes voorbij de laatste gelezen
    token worden nooit gelezen -> opvullen tot de originele lengte is gratis;
  * een vlagwoord 0 betekent "16 literals", behalve in de laatste groep: dan leest
    de decoder precies `size - len(out)` bytes. Een all-literal-groep van < 16 items
    mag dus alleen als allerlaatste groep — precies wat deze encoder doet.

Mislukking is maar één ding: payload langer dan het origineel. Dat meldt de tool
per blob met het tekort, in plaats van stilletjes iets te verschuiven.

  python3 tools/lz03.py zelftest              # round-trip over alle subtype-1 blobs
  python3 tools/lz03.py pas [blob [nieuw.bin]]   # lengte-hoofdruim van één blob tonen
"""
import hashlib
import re
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ROM_PATH = ROOT / "rom" / "mmpr-fighting-edition-usa.sfc"
BLOB_TABLE = (0xAF, 0x8000)
# 5 bits voor (len-3) -> max 31+3 = 34, en 11 bits offset -> max 2047
MAX_OFF, MAX_LEN, MIN_LEN = 0x7FF, 34, 3
# Kandidaten per trigram. Gemeten: 256 kapt te vroeg af en kost 10-11 items op de
# repetitiefste blobs (254/261 -> tekort 9 B en 2 B); 1024 lost dat op en meer dan
# 1024 levert niets extra's (gemeten gelijk op 4096 en ongelimiteerd).
KETEN = 1024


def lorom_off(bank_expanded, addr):
    """Expanded LoROM-bank ($80-$AF) + CPU-adres ($8000-$FFFF) -> file-offset.
    Zelfde formule als tools/extract_sprites.py::lorom_off ($AF:8000 = 0x178000)."""
    return (bank_expanded - 0x80) * 0x8000 + (addr - 0x8000)


# ----------------------------------------------------------------- decoder
def dec_lz(src, ret_consumed=False):
    """Idem extract_sprites.dec_lz, maar geeft ook de verbruikte payload-lengte."""
    size = struct.unpack_from("<H", src, 1)[0]
    p, out = 3, bytearray()

    def rb(pos):
        return out[pos] if 0 <= pos < len(out) else 0

    while len(out) < size:
        flags = struct.unpack_from("<H", src, p)[0]
        p += 2
        if flags == 0:
            if size - len(out) >= 16:
                out += src[p:p + 16]; p += 16
            else:
                for _ in range(size - len(out)):
                    out.append(src[p]); p += 1
            continue
        for bit in range(16):
            if len(out) >= size:
                break
            if (flags >> bit) & 1:
                tok = struct.unpack_from("<H", src, p)[0]; p += 2
                pos = len(out) - ((tok & MAX_OFF) + 1)
                for _ in range(((tok >> 11) & 0x1F) + 3):
                    out.append(rb(pos) if 0 <= pos < len(out) else 0)
                    pos += 1
            else:
                out.append(src[p]); p += 1
    out = bytes(out[:size])
    return (out, p) if ret_consumed else out


# ----------------------------------------------------------------- encoder
def _matches(index, data, i):
    """langste backref (3..34) binnen de window van 2048."""
    key = bytes(data[i:i + MIN_LEN])
    best_len, best_off = 0, 0
    limit = max(0, i - MAX_OFF - 1)
    for j in reversed(index.get(key, ())[-KETEN:]):
        if j < limit:
            break                     # index staat oplopend: verder is allen ouder
        L = MIN_LEN
        maxL = min(MAX_LEN, len(data) - i)
        while L < maxL and data[j + L] == data[i + L]:
            L += 1
        if L > best_len:
            best_len, best_off = L, i - j - 1
            if L >= maxL:
                break
    return best_off, best_len


def _matchlen(data, j, i, cap):
    L = MIN_LEN
    while L < cap and data[j + L] == data[i + L]:
        L += 1
    return L


def optimize(data):
    """Optimale parse: minimaliseer payload-bytes.

    Kostenmodel, exact zoals de decoder leest: elk groepje van <=16 items kost 2
    bytes vlagwoord, een literal 1 byte, een backref 2 bytes. DP over (positie,
    items-in-huidige-groep) — die 16 staatzijde is nodig omdat de vlagwoordkosten
    van de groepsvulling afhangen; greedy en lazy-only kwamen gemiddeld 5 bytes
    per blob boven de origineele stream uit.
    """
    n = len(data)
    # kandidaten: langste match per positie (window 2048, len 3..34)
    index, best = {}, [(0, 0)] * n
    for i in range(n):
        key = bytes(data[i:i + MIN_LEN])
        lim = max(0, i - MAX_OFF - 1)
        BL, BO = 0, 0
        for j in reversed(index.get(key, ())[-KETEN:]):
            if j < lim:
                break                 # idem: ouder dan de window-limiet, geen nut
            L = _matchlen(data, j, i, min(MAX_LEN, n - i))
            if L > BL:
                BL, BO = L, i - j - 1
                if BL >= min(MAX_LEN, n - i):
                    break
        best[i] = (BL, BO)
        index.setdefault(key, []).append(i)

    INF = float("inf")
    dp = [[INF] * 16 for _ in range(n + 1)]
    keus = [[None] * 16 for _ in range(n + 1)]
    for g in range(16):
        dp[n][g] = 0
    for i in range(n - 1, -1, -1):
        for g in range(16):
            start = 2 if g == 0 else 0           # vlagwoord van een verse groep, exact
            ng = (g + 1) % 16
            bestk, bestv = start + 1 + dp[i + 1][ng], ("lit",)
            BL, BO = best[i]
            for L in range(MIN_LEN, BL + 1):
                k = start + 2 + dp[i + L][ng]
                if k < bestk:
                    bestk, bestv = k, ("ref", BO, L)
            dp[i][g] = bestk
            keus[i][g] = bestv
    items, i, g = [], 0, 0
    while i < n:
        v = keus[i][g]
        if v[0] == "lit":
            items.append(("lit", data[i])); i += 1
        else:
            items.append(("ref", v[1], v[2])); i += v[2]
        g = (g + 1) % 16
    return items


def tokenize(data):
    return optimize(data)


def encode(data, pad_to=None, items=None):
    """payload-bytes (zonder de 3-byte header). Optioneel opgevuld tot pad_to.

    `items` mag vooraf berekend worden doorgeven (tokenize is het dure deel)."""
    items = tokenize(data) if items is None else items
    out = bytearray()
    pos = 0
    while pos < len(items):
        grp = items[pos:pos + 16]
        pos += len(grp)
        is_last = pos >= len(items)
        all_lit = all(it[0] == "lit" for it in grp)
        if all_lit:
            if len(grp) == 16 or is_last:
                # flags 0: 16 literals, of in de laatste groep precies de rest
                out += struct.pack("<H", 0) + bytes(it[1] for it in grp)
                continue
            raise RuntimeError("interne fout: all-literal-groep van %d midden in de stream" % len(grp))
        flags, words = 0, bytearray()
        for b, it in enumerate(grp):
            if it[0] == "ref":
                flags |= 1 << b
                words += struct.pack("<H", (it[2] - 3) << 11 | it[1])
            else:
                words.append(it[1])
        out += struct.pack("<H", flags) + bytes(words)
    if pad_to is not None:
        if len(out) > pad_to:
            raise ValueError("past niet: %d B nodig vs %d B beschikbaar (tekort %d)"
                             % (len(out), pad_to, len(out) - pad_to))
        out += bytes(pad_to - len(out))
    return bytes(out)


def container(data, pad_to=None):
    """complete blob: [subtype 1][size:u16][payload]."""
    return bytes([1]) + struct.pack("<H", len(data)) + encode(data, pad_to)


# ----------------------------------------------------------------- blobs
def blob_list(rom):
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
        out.append({"index": i, "subtype": st, "file_offset": foff,
                    "bank": "$%02X" % (bank + 0x80), "addr": "$%04X" % off})
    return out


def zelftest(rom, bl):
    ok, te_lang, slecht, marge = [], [], [], []
    for b in bl:
        if b["subtype"] != 1:
            continue
        src = rom[b["file_offset"]:]
        out, consumed = dec_lz(src, True)
        orig = consumed - 3
        it = tokenize(out)
        marge.append((orig - len(encode(out, items=it)), b["index"], orig))
        try:
            new = encode(out, pad_to=orig, items=it)
        except ValueError as e:
            nodig, besk, tekort = (int(x) for x in re.findall(r"\d+", str(e)))
            te_lang.append((b["index"], tekort, nodig, besk))
            continue
        if dec_lz(bytes([1]) + struct.pack("<H", len(out)) + new) == out and len(new) == orig:
            ok.append((b["index"], len(out), orig))
        else:
            slecht.append(b["index"])
    print("=== $03 LZ round-trip op ECHTE ROM-blobs ===")
    print("subtype-1 blobs      :", len([b for b in bl if b['subtype'] == 1]))
    print("exact teruggelezen   :", len(ok), "in dezelfde containerlengte")
    print("niet teruggelezen    :", len(slecht), slecht[:5])
    print("te lang voor originaal:", len(te_lang))
    if te_lang:
        tek = [t[1] for t in te_lang]
        print("   tekorten (bytes)   : max %d, mediaan %d, voorbeelden %s"
              % (max(tek), sorted(tek)[len(tek) // 2], te_lang[:4]))
    m = [x[0] for x in marge]
    if m:
        print("vrije marge      : totaal %d B in %d blobs, gem. %.1f B, mediaan %d B, min %d B"
              % (sum(m), len(m), sum(m) / len(m), sorted(m)[len(m) // 2], min(m)))
        kn = sorted(marge)
        print("   krapste 5 blobs   : %s" % [(i, mm, "budget %d" % o) for mm, i, o in kn[:5]])
    if ok:
        out = sum(o[1] for o in ok); pay = sum(o[2] for o in ok)
        print("dekking: %d B output in %d B payload (gem. %.2f B/B), origineel %d B" %
              (out, pay, pay / out, sum(o[2] for o in ok)))
    return 0 if not slecht else 1


def main():
    rom = ROM_PATH.read_bytes()
    bl = blob_list(rom)
    taak = sys.argv[1] if len(sys.argv) > 1 else "zelftest"
    if taak == "zelftest":
        sys.exit(zelftest(rom, bl))
    if taak == "pas":
        i = int(sys.argv[2]) if len(sys.argv) > 2 else next(
            b["index"] for b in bl if b["subtype"] == 1)
        b = next(x for x in bl if x["index"] == i)
        src = rom[b["file_offset"]:]
        out, consumed = dec_lz(src, True)
        print("blob %d @%s%s  bestandsoffset %s" % (i, b["bank"], b["addr"], hex(b["file_offset"])))
        print("output %d B | originele payload %d B | sha256 %s" % (len(out), consumed - 3, hashlib.sha256(out).hexdigest()[:12]))
        pad = sys.argv[3] if len(sys.argv) > 3 else None
        data = Path(pad).read_bytes() if pad and Path(pad).exists() else out
        try:
            p = encode(data, pad_to=consumed - 3)
            print("hercodeerd naar %d B (padding %d B) -> past" % (len(p), consumed - 3 - len(encode(data))))
        except ValueError as e:
            print("past NIET:", e)
        return
    print(__doc__)


if __name__ == "__main__":
    main()
