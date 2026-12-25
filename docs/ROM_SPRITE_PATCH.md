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
| `wissel` (links↔rechts-romp, echte game-data) | 11 | 270 | 1 572 864 B ✓ | ✓ | ✓ | **sha256 gelijk** |
| `png` (onze reskin-tegel, palette 5) | 6 | 192 = 6 × 32 | 1 572 864 B ✓ | ✓ | ✓ | **sha256 gelijk** |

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

Elke schrijfactie print: omvang gelijk, aantal tegels/bytes, 32-alignement, ligging in de
bank, en de sha256 van álle bytes buiten de aangepaste tegels (moet gelijk zijn aan de bron-ROM).

## Second stream: `$03`-LZ recompressie op identieke lengte

Een deel van de vechter-tegels staat **niet** in de ruwe tegelbank maar in een
gecomprimeerde `$03`-stream (subtype-1-blobs uit de tabel op `$AF:8000`). Die
tegels zijn alleen te vervangen door de stream te decoderen, te patchen en
weer te comprimeren. Dat is gelukt met een eigen round-trip-encoder:

`tools/lz03.py` — bevat dezelfde decoder als `tools/extract_sprites.py::dec_lz` plus
een optimale packer (LZSS-achtig) voor hetzelfde formaat: vlagwoord per ≤16 items,
literal = 1 B, backref = 2 B `[off:11 | len-3:5]`, max afstand `0x7FF`
(afstand = veld + 1, dus 1..2048), max lengte **34** (5 bits), minimum lengte 3.

Gemeten met `python3 tools/lz03.py zelftest` (199 echte subtype-1-blobs van de
VS-ROM, 32,4 s):

| fase | past in de originele containerlengte | opmerking |
|---|---|---|
| greedy | 23 / 199 | tekort mediaan 5 B, max 84 B |
| DP, kandidatendiepte 24 | 78 / 199 | tekort mediaan 2 B, max 40 B |
| DP, kandidatendiepte 256 | 197 / 199 | blob 254 tekort 9 B, blob 261 tekort 2 B |
| **DP, kandidatendiepte 1024** | **199 / 199** | 0 tekorten, 0 niet-byte-exact |

* **Alle 199** blobs lezen byte-exact terug (`dec_lz(encode(x)) == x`) en passen in de
  oorspronkelijke lengte.
* De twee eerdere tekorten waren géén formaatkwestie maar een afkapping in mijn eigen
  zoekloop: per trigram werden alleen de laatste 256 kandidaten bekeken. Exact
  gemeten op blob 254/261 — bij diepte 256 heeft mijn parse 640 items waar het
  origineel 630 heeft (10 gemiste matches); bij 1024 daalt blob 254 naar 991 B
  (12 B onder budget) en blob 261 naar precies 394 B. Dieper dan 1024 (getest: 4096
  en ongelimiteerd) levert niets meer op, dus 1024 is de constante in `tools/lz03.py`.
* Optionele versnelling: de window-limiet mag een `break` zijn in plaats van een
  `continue`, want de kandidatenlijst staat oplopend.
* Vrije marge over alle 199 blobs: **4344 B** totaal, gemiddeld 21,8 B, mediaan 7 B,
  minimum 0 B (blob 24 t/m 28 zitten precies vol). Dit is de headroom die een
  reskin-tegel mag opslokken zonder dat de container groeit.
* Dekking: 762.752 B output in 354.686 B payload (0,47 B/B).
* Het kostenmodel telt de vlagwoordkosten exact (2 B voor elke nieuwe groep van
  ≤16 items); greedy en lazy matchen verliezen het van de originele encoder —
  alleen de DP over `(positie, vulling van de 16-groep)` haalt 199.
* Restvulling: `encode(data, pad_to=n)` vult op tot de oorspronkelijke lengte met
  nullen; de decoder stopt zodra `len(out) >= size`, dus die bytes worden nooit
  gelezen.
### Patch via de stream (`stream`-opdracht)

```bash
python3 tools/rom_sprite_patch.py stream extracted/assets/battle/hk_ready/cat_stand_1_ready.png --pal 4 --max 6
```

Localiseert niet-bank-tegels in de `$03`-blobs, overschrijft de 32-byte-tegels in
de decoded output, recommprimeert op dezelfde containerlengte en toetst
`dec_lz(gepatchte_payload) == gewenste_data` vóór het schrijven.
Resultaat (`rom/mmpr-fighting-edition-usa-stream.sfc`):

* blob 8 payload **2830 B → 2830 B** (containerlengte behouden)
* 2742 bytes veranderd, allemaal binnen die ene payload-regio (de tokenlayout
  is anders dan bij zoekdiepte 256, de container blijft 2830 B)
* sha256 van alle bytes buiten de regio **identiek** aan de bron: `552a46fa7274c29f…`
* gevonden tegels: 384 → blob 8 offset `0x0000` (rom `0x166e98`),
  386 → blob 8 offset `0x0040` (rom `0x166ed8`)

## Headless verificatie zonder emulator

In deze sandbox is **geen SNES-emulator beschikbaar**: geen `snes9x`/`bsnes`/`mame`
binary, `pysnes` e.d. bestaan niet op pypi, en het npm-paket `emulators` (8.5.3)
bundelt alleen DOSBox — de RetroArch-cores komen uit een CDN dat hier
buiten de toegestane hosts valt. De emulator-snapshot is daarmee **niet** gedraaid;
zie `tools/rom_controlelijst.py` voor het manifest waarmee een run elders
vergelijkbaar wordt.

In plaats daarvan bewijst `tools/rom_ppu_snapshot.py` de wijziging via de
**data-route van het spel zelf** (ROM → `$03`-decode / tegelbank → VRAM →
OBJ-composiet, met dezelfde decoders die in de extractie gebruikt worden):

| ROM | bank / stream | tiles gewijzigd | OBJ-pixels anders | bbox | buiten de bbox |
|---|---|---|---|---|---|
| `-stream` | 22 / 2 | 2 | 252 | `[36,169,99,177]` | **0** |
| `-reskin` | 22 / 2 | 4 | 215 | `[90,102,169,157]` | **0** |

Beeld: `extracted/assets/battle/rom_ppu_bewijs.png` (bron vs patched, bbox geel).

Belangrijke nuance die het-meet ook laat zien: de twee stream-tegels van `-stream`
(`0x0180`, `0x0182`) worden in dit frame door **zes** OBJ-slots gedeeld — vier
schaduw-/laag-tegels van palette 4 (linkervechter, `y=169/170`) en één 32-px-sprite
op `x=160 y=224` met palette 1 die **buiten dit beeld** valt. De patch raakt dus
alle zes de referenties (tegels zijn gedeeld, dat is hoe de PPU werkt; in dit
snapshot levert alleen de palette-4-rij zichtbare pixels op. Dit is het soort
bij-effect dat alleen door een emulatorrun over meerdere frames uitgesloten wordt,
en staat hier expliciet als open punt.

Bijkomende correcties die dit werk nodig maakte: `MAX_LEN` is **34** niet 37
(5 bits voor `len-3`; de `3..37`-omschrijving in `tools/extract_sprites.py` is onjuist),
en de LoROM-formule is `(bank-0x80)*0x8000 + (addr-0x8000)`.
