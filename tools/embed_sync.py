#!/usr/bin/env python3
"""embed_sync.py — sprite-index in battle.html opnieuw genereren uit de manifest.

battle.html bevat een `const EMBED = {...}` blok met id -> pad, zodat het bestand
zelfstandig werkt. Nieuwe leveringen zitten in gallery/manifest.json; dit script
plakt die in battle.html (paden relatief aan de repository-wortel) en meldt alles
wat de choreografie referent maar niet bestaat.

  python3 tools/embed_sync.py [--check]     (--check: alleen rapporteren)
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MANIFEST = os.path.join(ROOT, "gallery/manifest.json")
PAGE = os.path.join(ROOT, "battle.html")


def main():
    check = "--check" in sys.argv
    m = json.load(open(MANIFEST))
    embed = {}
    for it in m["items"]:
        if it.get("type") != "READY" or not it.get("id") or not it.get("file"):
            continue
        rel = it["file"].replace("../", "")
        if os.path.exists(os.path.join(ROOT, rel)):
            embed[it["id"]] = rel

    src = open(PAGE).read()
    hits = set(re.findall(r"'(BG-[A-Z0-9-]+)'", src))
    ontbind = sorted(h for h in hits if h not in embed)

    blok = "const EMBED = " + json.dumps(embed, separators=(",", ":")) + ";\n"
    new = re.search(r"^const EMBED = \{.*?\};\n", src, re.M | re.S)
    if not new:
        print("geen EMBED-blok gevonden in battle.html")
        return 1
    out = src[:new.start()] + blok + src[new.end():]

    print("embed: %d id's | choreografie-referenties: %d | niet opgelost: %d"
          % (len(embed), len(hits), len(ontbind)))
    for x in ontbind:
        print("   MISS:", x)
    if check:
        print("--check: niets geschreven")
        return 1 if ontbind else 0
    open(PAGE, "w").write(out)
    print("battle.html bijgewerkt (%d bytes)" % len(out))
    return 1 if ontbind else 0


if __name__ == "__main__":
    sys.exit(main())
