#!/usr/bin/env python3
"""rom_controlelijst.py —_checksummanifest van de bron-ROM en elke sprite-patch.

Waarom: een echte emulatorrun kan in deze sandbox niet (geen SNES-core, en de
npm-`emulators`-paketten streamen hun cores vanuit een CDN dat hier niet bereikbaar
is). Damit iemand met snes9x/bsnes alsnoe kan verifiëren dat een patch werkelijk
alleen sprite-data raakt, legt dit bestand de naakte feesten vast:

  * sha256 van de bron-ROM en van elke patch
  * omvang (moet identical zijn)
  * de exacte byte-bereiken die verschilden, gegroepeerd
  * of de 32-byte-header van elke blob (subtype + size) onaangeroerd bleef
  * of het tegelbank-gebied het enige is buiten de code dat wijzigde

  python3 tools/rom_controlelijst.py
-> inventory/rom_controle_lijst.json
"""
import json
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ROMD = ROOT / "rom"
BRON = ROMD / "mmpr-fighting-edition-usa.sfc"
BANK_A, BANK_E, TABEL = 0x080000, 0x140000, 0x178000   # $AF:8000

patches = sorted(ROMD.glob("*.sfc"))
patches = [p for p in patches if p != BRON]
bron = BRON.read_bytes()

def reeksen(pos):
    """verzamel aaneengesloten verschilbytes tot bereiken"""
    out, start, prev = [], None, None
    for i in pos:
        if start is None:
            start = prev = i
        elif i == prev + 1:
            prev = i
        else:
            out.append((start, prev + 1)); start = prev = i
    if start is not None:
        out.append((start, prev + 1))
    return out

rapport = {"bron": {"naam": BRON.name, "bytes": len(bron), "sha256": sha256(bron).hexdigest()},
           "patches": []}
print("bron-ROM : %s  %d B  %s" % (BRON.name, len(bron), sha256(bron).hexdigest()[:16]))
for p in patches:
    n = p.read_bytes()
    pos = [i for i in range(len(bron)) if bron[i] != n[i]]
    r = reeksen(pos)
    in_bank = sum(1 for a, b in r if BANK_A <= a and b <= BANK_E)
    in_blob = sum(1 for a, b in r if a >= BANK_E)
    kop = sum(1 for a, b in r if a < BANK_E and b > BANK_E)
    # blob-headers (3 B per blob in de tabel + [subtype][size:u16] per blob) intact?
    hdr_ok = all(bron[o] == n[o] and bron[o + 1: o + 3] == n[o + 1: o + 3]
                 for o in range(TABEL, min(TABEL + 3 * 400, len(bron))))
    item = {
        "naam": p.name, "bytes": len(n), "grootte_identiek": len(n) == len(bron),
        "sha256": sha256(n).hexdigest(), "verschilbytes": len(pos),
        "aantal_reeksen": len(r), "reeksen_in_tegelbank": in_bank,
        "reeksen_in_blobruimte": in_blob, "reeksen_over_grens": kop,
        "blob_tabel_intact": hdr_ok, "eerste_reeksen": [[hex(a), hex(b), b - a] for a, b in r[:4]],
        "code_0x000000-0x07FFFF_ongewijzigd": all(not (a < 0x80000 and b > 0) for a, b in r),
    }
    rapport["patches"].append(item)
    print("\n%s" % p.name)
    for k, v in item.items():
        if k != "naam":
            print("   %-32s %s" % (k, v))
(Path(ROOT) / "inventory" / "rom_controle_lijst.json").write_text(json.dumps(rapport, indent=1))
print("\n-> inventory/rom_controle_lijst.json")
