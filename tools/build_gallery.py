#!/usr/bin/env python3
"""
build_gallery.py — bouw gallery/manifest.json voor de webgalerij.

Leest inventory/asset_catalog.csv (sprites/statics/tilesets/tilemaps) en
scant extracted/bank_sheets/*.png. Pad in het manifest is relatief t.o.v.
de gallery-map (dus "../extracted/..."), zodat de pagina geserveerd kan
worden vanaf de repo-root (bijv. python3 -m http.server 8000).

Gebruik:
    python3 tools/build_gallery.py
"""
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CATALOG = ROOT / "inventory" / "asset_catalog.csv"
OUT = ROOT / "gallery" / "manifest.json"


def main() -> int:
    items = []
    seen_files = set()
    with CATALOG.open(newline="") as f:
        for row in csv.DictReader(f):
            rel = row["file"].strip()
            if not rel:
                continue
            if (ROOT / rel).exists() is False:
                continue
            seen_files.add(rel)
            items.append({
                "id": row["asset_id"],
                "type": row["type"],
                "category": row["category"],
                "file": "../" + rel,
                "w": row["width"],
                "h": row["height"],
                "size": row["size_bytes"],
                "parts": row["parts"],
                "notes": row["notes"],
            })
    sheets_dir = ROOT / "extracted" / "bank_sheets"
    for png in sorted(sheets_dir.glob("*.png")):
        rel = png.relative_to(ROOT).as_posix()
        if rel in seen_files:
            continue
        items.append({
            "id": png.stem,
            "type": "BANK_SHEET",
            "category": "bank_sheet_ruw",
            "file": "../" + rel,
            "w": "", "h": "", "size": "", "parts": "",
            "notes": "Ruwe tegelplaat per ROM-bankregio (4bpp, raster 16 tiles/breed)",
        })
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"items": items}, ensure_ascii=False, indent=0))
    from collections import Counter
    print(f"{OUT}: {len(items)} items", Counter(i["type"] for i in items))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
