#!/usr/bin/env python3
"""preview_check.py — controleert of de battle-demo op 8080 zijn art kan vinden.

Waarom dit bestaat: de frame-PNG's die battle.html in EMBED noemt, staan niet in git
(.gitignore: `extracted/*`, `rom/*`). Een verse sandbox/clone heeft dus een werkende
server en een pagina die keurig 200 teruggeeft, maar een leeg podium tekent — zonder
foutmelding. Dit script maakt dat differenceerbaar: het telt de EMBED-doelen, meldt wat
ontbreekt en geeft het herstelrecept.

  python3 tools/preview_check.py [--port 8080] [--live]

  --live  doet additionally een HTTP-head per ontbrekend bestand op de draaiende server,
          om een 404 van de server te onderscheiden van een ontbrekend bestand op schijf.

Afsluitcode 0 = alles aanwezig, 1 = art ontbreekt, 2 = pagina niet te vinden.
"""
import json
import os
import re
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LEEF = os.environ.get("PREVIEW_LIVE", "")


def embedded(path):
    """De EMBED-map uit battle.html: id -> relatief pad (losse JSON, geen JS eval)."""
    t = open(path, encoding="utf-8").read()
    m = re.search(r"const EMBED = (\{.*?\});", t, re.S)
    if not m:
        return None
    return json.loads(m.group(1))


def hoofddelijk(url, timeout=4):
    try:
        req = urllib.request.Request(url, method="HEAD")
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status
    except Exception as e:                                  # noqa: BLE001
        return getattr(e, "code", None) or "geen response"


def main(argv):
    live = "--live" in argv or bool(LEEF)
    port = "8080"
    if "--port" in argv:
        port = argv[argv.index("--port") + 1]
    pad = os.path.join(ROOT, "battle.html")
    if not os.path.exists(pad):
        print("battle.html niet gevonden in %s" % ROOT)
        return 2
    em = embedded(pad)
    if em is None:
        print("geen EMBED-map in battle.html — is het bestand gewijzigd?")
        return 2
    mist = {}
    for _id, rel in sorted(em.items()):
        rel = rel.split("?", 1)[0].lstrip("/")
        if not os.path.exists(os.path.join(ROOT, rel)):
            mist.setdefault(rel, []).append(_id)
    print("battle.html: %d EMBED-id's, %d verschillende bestanden" % (len(em), len(set(em.values()))))
    print("op schijf aanwezig: %d | ontbreekt: %d" % (len(set(em.values())) - len(mist), len(mist)))
    if mist:
        voorbeelden = sorted(mist)[:6]
        for rel in voorbeelden:
            print("   ONTBREEKT  %-58s (%d id's)" % (rel, len(mist[rel])))
        if len(mist) > len(voorbeelden):
            print("   ... en nog %d" % (len(mist) - len(voorbeelden)))
    if live:
        code = hoofddelijk("http://127.0.0.1:%s/battle.html" % port)
        print("server op poort %s: /battle.html -> %s" % (port, code))
        if mist:
            rel = sorted(mist)[0]
            print("server op poort %s: %s -> %s" % (port, rel, hoofddelijk("http://127.0.0.1:%s/%s" % (port, rel))))
    if not mist:
        print("AKKOORD — de demo heeft alle art.")
        return 0
    print("\nHerstel: dit is geen bug in de server. <extracted/*> en <rom/*> staan in")
    print(".gitignore, dus een verse workspace begint zonder die art. Zet de originele")
    print("ROM in rom/ en genereer de sheets opnieuw (tools/sprite_convert.py ->")
    print("tools/sheet_slice.py -> tools/reslice_all.py), of zet de workspace-snapshot")
    print("terug waarin ze stonden. Overweeg een beperkte set te force-adden:")
    print("   git add -f extracted/assets/battle/hk_ready/<bestand>.png")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
