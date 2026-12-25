# Sprite-only patch van de originele ROM

**Werkwijze (bevestigd):** we gebruiken de **originele versie van de game** en vervangen
**alleen de sprites**. Geen eigen game-regels, geen nieuwe engine, geen aangepaste
choreografie. De HTML-demo (`battle.html`) is daardoor teruggezet naar het originele
rondescenario en staat **byte-identiek** aan git-commit `c6c2056`.

| Feit | Waarde | Waar gemeten |
|---|---|---|
| `battle.html` omvang | 58 656 B | identiek aan `git show c6c2056:battle.html` |
| Rooktest op het origineel | 9000 frames, 0 runtime-fouten | `node tools/battle_rok.js battle.html` |
| Sprites geladen / ontbrekend | 171 / 0 id's | idem |
| Tekenpad | 27 001 `drawImage`, 45 000 `fillText`, 0 NaN | idem (strengere canvas-stub) |
| Engine-experiment | apart bestand, 72 215 B | `experiments/battle_gevechtskern.html` |

## Waar de sprite-bytes zitten

`tools/rom_sprite_patch.py index` zoekt de 32-byte-tegels uit de VRAM-dumps
(`extracted/assets/battle/dump*/vram.bin`) letterlijk in de tegelbank
`0x080000-0x140000` (alignement bewezen in `docs/GRAPHICS_MAP.md`).

| Groep | Tegels in gebruik | Letterlijk in de bank | Opmerking |
|---|---|---|---|
| Alle VRAM-tegels (1815 niet-leeg) | 1815 | **344 (19 %)** | rest komt uit runtime-gedecodeerde streams |
| OBJ-vechter palette 4 (links) | 15 | **11** | 2 leeg, 2 gedecodeerd |
| OBJ-vechter palette 5 (rechts) | 13 | **11** | 0 gedecodeerd |
| Unique 32-byte-plekken voor beide vechters | — | **27** | `inventory/rom_tegel_index.json` |

Conclusie: een deel van de vechterart staat **direct** in de ROM en is dus byte-voor-byte
vervangbaar. Het overige deel (ook de achtergronden/menu's) zit in de `$03`-streamblobs
(`docs/SPRITE_MAP.md`) en vereist her-coderen van die stream, waarbij de lengte gelijk moet
blijven om geen andere offsets te verschuiven. Dat is het volgende blok werk.

## Bewezen: alleen sprite-data, niets anders

Twee patches, beide op een kopie (`rom/*` staat in `.gitignore`, dus niet in de branch):

| Patch | Tegels | Bytes veranderd | Grootte | Uitgelijnd | In bank | Code buiten tegels |
|---|---|---|---|---|---|---|
| `wissel` (links↔rechts-romp, echte game-data) | 11 | 270 | 1 572 864 B ✓ | ✓ | ✓ | **sha256 identical** |
| `png` (onze reskin-tegel, palette 5) | 6 | 192 = 6 × 32 | 1 572 864 B ✓ | ✓ | ✓ | **sha256 identical** |

Rapport: `inventory/rom_patch_rapport.json`. De 4bpp-codec is omkeerbaar bewezen:
`encode(decode(raw)) == raw` op **11/11** echte vechter-tegels.

Zichtbaar bewijs (boven origineel, onder patched): `extracted/assets/battle/rom_tiles_bewijs.png`.

## Gebruik

```bash
python3 tools/rom_sprite_patch.py index                 # tile -> ROM-offset, per palette
python3 tools/rom_sprite_patch.py wissel                # ROM-kopie, vechters ruilen romp-tegels
python3 tools/rom_sprite_patch.py png <png> --pal 5     # eigen reskin-art -> 4bpp -> ROM
python3 tools/rom_sprite_patch.py toon --pal 5          # originele vs patched tegels als PNG
```

Elke schrijfactie print: omvang identical, aantal tegels/bytes, 32-alignement, ligging in de
bank, en de sha256 van álle bytes buiten de aangepaste tegels (moet equal zijn aan de bron-ROM).
