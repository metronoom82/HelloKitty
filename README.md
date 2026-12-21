# HelloKitty — MMPR: The Fighting Edition sprite-project

Doel: **Mighty Morphin Power Rangers — The Fighting Edition (SNES)** volledig
in kaart brengen (disassembly in Ghidra), daarna alle sprite-data apart
leggen en uiteindelijk nieuwe sprites in de game stoppen.

De naam `HelloKitty` is de naam van deze repo / de Drive-map waarin de ROM
stond; de game zelf is de SNES-versie van *Mighty Morphin Power Rangers:
The Fighting Edition*.

## Start hier

1. [`docs/DECOMPILE_PLAN.md`](docs/DECOMPILE_PLAN.md) — het gefaseerde plan:
   ROM-intake → Ghidra → subsystemen → sprites vinden → apart leggen → vervangen.
2. [`docs/ROM_INFO.md`](docs/ROM_INFO.md) — fingerprint, header, vectors en
   bank-entropie van de ROM (al geanalyseerd).
3. [`docs/SUBSYSTEMS.md`](docs/SUBSYSTEMS.md) — levende kaart van de gamecode.
3b. [`docs/GRAPHICS_MAP.md`](docs/GRAPHICS_MAP.md) — tile-regio, DMA-uploaders en laadtabel-analyse.
3c. [`disassembly/README.md`](disassembly/README.md) — snesrc-disassembly van de hele getraceerde code.
4. [`ghidra/GHIDRA_SETUP.md`](ghidra/GHIDRA_SETUP.md) — Ghidra + SNES-extensie
   installeren en de ROM importeren.
5. [`inventory/sprite_inventory.csv`](inventory/sprite_inventory.csv) —
   registratie van elke gevonden sprite (offsets, VRAM, palette, …).

## Tools (Python, alleen stdlib nodig)

```bash
# ROM analyseren (header, hashes, bank-entropie, strings)
python3 tools/analyze_rom.py rom/mmpr-fighting-edition-usa.sfc

# Systematische graphics-kartering (bankstats, DMA-sites, contact-sheets)
python3 tools/map_tile_region.py

# Ruwe SNES-tiles (2/3/4/8 bpp planar) als PNG bekijken
python3 tools/extract_tiles.py rom/mmpr-fighting-edition-usa.sfc \
    --offset 0x80000 --tiles 512 --bpp 4 --columns 16 \
    --out extracted/voorbeeld.png

# Eén sprite-frame samenstellen (parts + tiles + palet)
python3 tools/render_frame.py rom/mmpr-fighting-edition-usa.sfc \
    --module 88:004 --scale 2 --out extracted/frames/MOD-88-004.png

# Alles los: alle frames/tilesets/tilemaps apart + register
python3 tools/extract_all_assets.py rom/mmpr-fighting-edition-usa.sfc
# -> extracted/assets/{sprites,tilesets,tilemaps,blobs}/ +
#    inventory/asset_catalog.csv (zie docs/SPRITE_MAP.md "Stap 4")
```

## Harde regels

- **De ROM (`.sfc`) en ruwe extracts staan nooit in Git** — zie `.gitignore`.
  Ze herscheppen duurt seconden vanaf je eigen Drive-kopie.
- Ghidra-projectdatabases (`*.gpr`, `*.rep/`) blijven ook lokaal;
  commit alleen geëxporteerde disassembly-tekst en notities.
- Eerst de laadketen van een sprite begrijpen (ROM → WRAM → VRAM → OAM),
  dan pas ROM-bytes aanraken.
