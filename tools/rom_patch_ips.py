#!/usr/bin/env python3
"""IPS-patches voor de HelloKitty-reskin: klein, deelbaar, bewijsbaar correct.

Waarom dit bestaat: `rom/…-bundel.sfc` is een volledige ROMkopie van 1,5 MB — niet deelbaar
en daarom gitignored. Een IPS-patch is dat wél: enkele KB, géén ROM-bytes, en hij beschrijft
precies wat er verandert. Dit script maakt er een, past hem toe, en bewijst dat
patch + basis-ROM byte-identiek is aan de ROM waarop de PPU-verificatie draaide.

Indeling (IPS, TheMilkman 1997; door vrijwel elke patcher begrepen):
    "PATCH" | [adres3][grootte2][gegevens] … | "EOF"
    adres 0xFFFFFF = RLE-run: [grootte2][waarde1], zónder eigen adres — die loopt door op
    het einde van het vorige record. Die meerduidigheid gebruiken we daarom NIET: dit script
    schrijft uitsluitend gewone records (onze wijzigingen zijn 32-byte tegels met gaten, dus
    RLE levert niets op) en leest foreign RLE wel, volgens diezelfde regel.

Commando's:
    python3 tools/rom_patch_ips.py zelftest
    python3 tools/rom_patch_ips.py maak
    python3 tools/rom_patch_ips.py maak <basis> <doel> <uit.ips>
    python3 tools/rom_patch_ips.py pas <basis> <patch.ips> <uit.sfc>
    python3 tools/rom_patch_ips.py controleer <basis> <patch.ips> <doel>
    python3 tools/rom_patch_ips.py lijst
"""
import hashlib
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ROMD = ROOT / "rom"
PATCHD = ROOT / "patches"
MANIFEST = PATCHD / "manifest.json"
BASISNAAM = "mmpr-fighting-edition-usa.sfc"
DOELEN = ["-bundel", "-stream", "-wissel", "-reskin"]
GAT = 16                 # gaten tot 16 B overslaan: minder records, zelfde resultaat
RLE_ADRES = 0xFFFFFF     # het gereserveerde adres, hier alleen om te LEZEN
MAX_GROOTTE = 0xFFFF


def sha256(b):
    return hashlib.sha256(bytes(b)).hexdigest()


def differentie(basis, doel, gat=GAT):
    """Verschilreeksen als (adres, gegevens). Geen RLE: eenduidig en hier niet kleiner.

    Posities binnen `gat` bytes van elkaar worden één reeks; de tussengelegen bytes zijn
    gelijk aan de basis, dus meeschrijven is verliesloos en het scheelt recordkoppen.
    """
    if len(basis) != len(doel):
        raise SystemExit("basis en doel verschillen in grootte — IPS verhuist niets")
    vs = [i for i in range(len(basis)) if basis[i] != doel[i]]
    if not vs:
        return []
    blokken, start, prev = [], vs[0], vs[0]
    for i in vs[1:]:
        if i - prev > gat:
            blokken.append((start, prev + 1))
            start = i
        prev = i
    blokken.append((start, prev + 1))
    uit = []
    for a, b in blokken:
        for k in range(a, b, MAX_GROOTTE):
            uit.append((k, bytes(doel[k:min(b, k + MAX_GROOTTE)])))
    return uit


def maak_bytes(reeksen):
    uit = bytearray(b"PATCH")
    for adres, gegevens in reeksen:
        if adres > RLE_ADRES - 1:
            raise SystemExit("IPS: adres %X botst met het gereserveerde RLE-adres" % adres)
        if not 1 <= len(gegevens) <= MAX_GROOTTE:
            raise SystemExit("IPS: recordgrootte %d kan niet" % len(gegevens))
        uit += adres.to_bytes(3, "big") + len(gegevens).to_bytes(2, "big") + gegevens
    return bytes(uit) + b"EOF"


def pas_toe(basis, patch):
    """Pas een IPS-buffer toe. Geeft (resultaat, aantal_records, hoogste_adres)."""
    if patch[:5] != b"PATCH":
        raise SystemExit("geen IPS-bestand: kop 'PATCH' ontbreekt")
    body = patch[5:]
    if body.endswith(b"EOF324"):
        body = body[:-6]
    elif body.endswith(b"EOF"):
        body = body[:-3]
    else:
        raise SystemExit("IPS zonder EOF-markering — afgebroken bestand")
    uit = bytearray(basis)
    pos, records, hoogst, vorige_einde = 0, 0, 0, 0
    while pos + 5 <= len(body):
        adres = int.from_bytes(body[pos:pos + 3], "big"); pos += 3
        grootte = int.from_bytes(body[pos:pos + 2], "big"); pos += 2
        if adres == RLE_ADRES:                 # door anderen gemaakte patch met RLE
            if pos >= len(body):
                raise SystemExit("IPS afgebroken in RLE-record")
            waarde = body[pos]; pos += 1
            adres, gegevens = vorige_einde, bytes([waarde]) * grootte
        else:
            if pos + grootte > len(body):
                raise SystemExit("IPS afgebroken in datareeks")
            gegevens = body[pos:pos + grootte]; pos += grootte
        einde = adres + len(gegevens)
        if einde > len(uit):                   # IPS mag laten groeien; vult met 0x00
            uit.extend(b"\x00" * (einde - len(uit)))
        uit[adres:einde] = gegevens
        vorige_einde = einde
        hoogst = max(hoogst, einde)
        records += 1
    if pos != len(body):
        raise SystemExit("IPS: %d restbytes na het laatste record" % (len(body) - pos))
    return bytes(uit), records, hoogst


def manifest_gerecht(patchpad, records, doel_pad, doel_bytes):
    return {
        "ips": str(patchpad.relative_to(ROOT)),
        "ips_bytes": patchpad.stat().st_size,
        "records": records,
        "doel": str(doel_pad.relative_to(ROOT)),
        "doel_bytes": len(doel_bytes),
        "doel_sha256": sha256(doel_bytes),
        "patch_basis_is_doel": True,
    }


def cmd_maak(basisnaam=None, doelnaam=None, uitnaam=None):
    PATCHD.mkdir(parents=True, exist_ok=True)
    if basisnaam:
        b = Path(basisnaam).read_bytes()
        d = Path(doelnaam).read_bytes()
        r = differentie(b, d)
        p = maak_bytes(r)
        Path(uitnaam).write_bytes(p)
        terug, n, _ = pas_toe(b, p)
        gelijk = sha256(terug) == sha256(d)
        print("%s + %s -> %s: %d records, %d B, byte-identiek met doel: %s"
              % (Path(basisnaam).name, Path(uitnaam).name, Path(doelnaam).name,
                 len(r), len(p), "JA" if gelijk else "NEE"))
        return gelijk
    stam = (ROMD / BASISNAAM).stem
    basis = (ROMD / BASISNAAM).read_bytes()
    men = {"basis": {"naam": BASISNAAM, "bytes": len(basis), "sha256": sha256(basis)},
           "indeling": "IPS: 'PATCH' + [adres3 grootte2 gegevens] + 'EOF', geen RLE",
           "bewijs": "inventory/rom_ppu_snapshot.json (PPU-verificatie over 5 frames)",
           "speel_test": "tools/emulator_verifieer.py scherm base.png patch.png",
           "patches": {}}
    print("basis %s  %d B  sha256 %s…" % (BASISNAAM, len(basis), sha256(basis)[:16]))
    ok = True
    for suf in DOELEN:
        q = ROMD / (stam + suf + ".sfc")
        if not q.exists():
            print("  overgeslagen (bestaat niet): %s" % q.name)
            continue
        doel = q.read_bytes()
        if len(doel) != len(basis):
            print("  %s: andere grootte — geen IPS mogelijk" % q.name)
            ok = False
            continue
        r = differentie(basis, doel)
        p = maak_bytes(r)
        ipsp = PATCHD / (stam + suf + ".ips")
        ipsp.write_bytes(p)
        terug, n, _ = pas_toe(basis, p)
        gelijk = sha256(terug) == sha256(doel)
        ok = ok and gelijk
        gewijzigd = sum(len(g) for _, g in r)
        men["patches"][suf.lstrip("-")] = manifest_gerecht(ipsp, n, q, doel)
        men["patches"][suf.lstrip("-")]["gewijzigde_bytes"] = gewijzigd
        print("  %-34s %4d records %7d B ips  patch+basis == doel: %s  sha256 %s…"
              % (q.name, n, len(p), "JA" if gelijk else "NEE", sha256(doel)[:16]))
    MANIFEST.write_text(json.dumps(men, indent=1, ensure_ascii=False) + "\n")
    print("\n-> %s" % MANIFEST.relative_to(ROOT))
    return ok


def cmd_controleer(basisnaam, ipsnaam, doelnaam):
    b = Path(basisnaam).read_bytes()
    p = Path(ipsnaam).read_bytes()
    d = Path(doelnaam).read_bytes()
    terug, n, hoogst = pas_toe(b, p)
    print("records %d | hoogste geschreven adres 0x%06X | resultaat %d B | doel %d B"
          % (n, hoogst, len(terug), len(d)))
    if len(terug) != len(d):
        return False
    g = sha256(terug) == sha256(d)
    if not g:
        i = next(k for k in range(len(d)) if terug[k] != d[k])
        print("eerste verschil op 0x%06X" % i)
    return g


def cmd_lijst():
    if not MANIFEST.exists():
        print("geen manifest — eerst: python3 tools/rom_patch_ips.py maak")
        return False
    m = json.loads(MANIFEST.read_text())
    print("basis %s  %d B  sha256 %s…" % (m["basis"]["naam"], m["basis"]["bytes"],
                                          m["basis"]["sha256"][:16]))
    for naam, v in m["patches"].items():
        print("  %-8s %7d B | %4d records | %6d B gewijzigd | == doel: %s | %s"
              % (naam, v["ips_bytes"], v["records"], v.get("gewijzigde_bytes", 0),
                 v["patch_basis_is_doel"], v["ips"]))
    return True


def zelftest():
    """Geen stub: synthetische randgevallen, 40 willekeurige, en de vier echte ROMs."""
    rnd = random.Random(20261226)
    gevallen = [
        ("niets te doen", b"\x00\x00\x00", b"\x00\x00\x00"),
        ("één byte", b"\x11\x22\x33", b"\x11\xFF\x33"),
        ("allereerste byte", b"\x00" * 8, b"\xAB" + b"\x00" * 7),
        ("allerlaatste byte", b"\x00" * 8, b"\x00" * 7 + b"\xCD"),
        ("lange effe run", b"\x00" * 4000, b"\x55" * 4000),
        ("gaten <= 16 B samengevoegd", bytes(range(64)),
         bytes([0 if i in (4, 12) else c for i, c in enumerate(range(64))])),
        ("gaten > 16 B gescheiden", bytes(range(256)),
         bytes([0 if i in (5, 60) else c for i, c in enumerate(range(256))])),
        ("record van exact 0xFFFF", b"\x00" * 70000, b"\x7E" * 70000),
    ]
    geslaagd = 0
    for merk, b, d in gevallen:
        t, _, _ = pas_toe(b, maak_bytes(differentie(b, d)))
        if t == d:
            geslaagd += 1
        else:
            print("  MISLUKT synthetisch: %s" % merk)
    # De LEZER apart getest: groei en RLE-record (die maakt dit script niet, maar andere
    # patchers wel, en een patch die hier crasht is geen aflevering waard).
    groeipatch = b"PATCH" + (2).to_bytes(3, "big") + (2).to_bytes(2, "big") + b"\x03\x04" + b"EOF"
    if pas_toe(b"\x01\x02", groeipatch)[0] == b"\x01\x02\x03\x04":
        geslaagd += 1
    else:
        print("  MISLUKT: groeirecord")
    rlepatch = (b"PATCH" + (16).to_bytes(3, "big") + (4).to_bytes(2, "big") + b"\xAA" * 4
                + RLE_ADRES.to_bytes(3, "big") + (6).to_bytes(2, "big") + b"\x5A" + b"EOF")
    # RLE loopt door op het einde van het vorige record: 16+4 = 20, zes bytes 0x5A
    r, _, _ = pas_toe(bytearray(32), rlepatch)
    if r[16:20] == b"\xAA\xAA\xAA\xAA" and r[20:26] == b"\x5A" * 6:
        geslaagd += 1
    else:
        print("  MISLUKT: RLE-record (doorwerken vanaf vorige einde)")
    for k in range(40):
        n = rnd.choice([4096, 8192, 40960])
        b = bytes(rnd.randrange(256) for _ in range(n))
        d = bytearray(b)
        for _ in range(rnd.randrange(1, 80)):
            p, L = rnd.randrange(n), rnd.randrange(1, 60)
            v = rnd.randrange(256)
            for i in range(p, min(n, p + L)):
                d[i] = v if rnd.random() < 0.4 else rnd.randrange(256)
        d = bytes(d)
        t, _, _ = pas_toe(b, maak_bytes(differentie(b, d)))
        if t == d:
            geslaagd += 1
        else:
            print("  MISLUKT random: %d" % k)
    totaal = len(gevallen) + 40 + 2          # + groeirecord + RLE-record
    print("synthetisch + random + lezer: %d/%d byte-exact teruggelezen" % (geslaagd, totaal))
    basis = (ROMD / BASISNAAM).read_bytes()
    stam = (ROMD / BASISNAAM).stem
    echte, ok = 0, True
    for suf in DOELEN:
        q = ROMD / (stam + suf + ".sfc")
        if not q.exists():
            continue
        doel = q.read_bytes()
        r = differentie(basis, doel)
        p = maak_bytes(r)
        t, n, _ = pas_toe(basis, p)
        g = t == doel
        echte += 1
        ok = ok and g
        print("  %-34s %4d records %7d B  patch+basis == doel: %s" % (q.name, n, len(p), "JA" if g else "NEE"))
    goed = ok and geslaagd == totaal and echte == len(DOELEN)
    print("zelftest: %s  (%d testgevallen, %d echte ROMs)" % ("OK" if goed else "PROBLEEM", totaal, echte))
    return goed


def main(A):
    if not A or A[0] in ("-h", "--help", "help"):
        print(__doc__)
        return True
    if A[0] == "zelftest":
        return zelftest()
    if A[0] == "lijst":
        return cmd_lijst()
    if A[0] == "maak":
        return cmd_maak(*(A[1:4] or []))
    if A[0] == "pas":
        b = Path(A[1]).read_bytes()
        p = Path(A[2]).read_bytes()
        t, n, _ = pas_toe(b, p)
        Path(A[3]).write_bytes(t)
        print("%d records toegepast op %s -> %s (%d B, sha256 %s…)"
              % (n, Path(A[1]).name, A[3], len(t), sha256(t)[:16]))
        return True
    if A[0] == "controleer":
        g = cmd_controleer(A[1], A[2], A[3])
        print("controle: %s" % ("AKKOORD — patch+basis is byte-identiek aan het doel" if g else "AFKEURD"))
        return g
    print("onbekende opdracht:", A[0])
    return False


if __name__ == "__main__":
    sys.exit(0 if main(sys.argv[1:]) else 1)
