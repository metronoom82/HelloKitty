# Decompile-plan — MMPR: The Fighting Edition (SNES)

> Doel van het project: de hele game begrijpen ("decompilen"), daarna de
> sprite-data apart leggen, en uiteindelijk sprites in de game vervangen
> door nieuwe sprites.
>
> Let op taalgebruik: een SNES-game in Ghidra "decompilen" geeft vooral een
> **disassembly + onbetrouwbare C-achtige pseudocode**. Echte, schone
> C-broncode komt er niet uit. Het bruikbare product van dit plan is:
> gelabelde disassembly + een kaart van subsystemen, adressen en data-tabellen.

## Fasering

### Fase 0 — ROM-intake & fingerprint ✅ (deels klaar)
- [x] ROM gevonden in Google Drive, map `hello kitty`
      (`1aloSFIg1LOoPZ_vDYCJHNI3B200MPwAJ`), bestand
      `Mighty Morphin Power Rangers - The Fighting Edition (USA).sfc`
- [x] Lokaal gekopieerd naar `rom/` — **gitignored, wordt nooit gecommit**
- [x] Header/LoROM-mapping, hashes en bank-entropie bepaald
      → zie [`ROM_INFO.md`](ROM_INFO.md), reproduceerbaar met
      `tools/analyze_rom.py`
- [ ] Backup-checksum van de Drive-kopie opnieuw verifiëren na elke kopie

### Fase 1 — Decompilen/disassembleren ✅ (via snesrc in de sandbox)
Ghidra bleek hier niet haalbaar: de gebruiker kan niets installeren en de
Ghidra/JDK-downloads worden door de proxy geblokkeerd
(`release-assets.githubusercontent.com` niet bereikbaar).
Daarom: **snesrc** (C, recursive tracing) gebouwd en gedraaid in de sandbox.
- [x] snesrc gebouwd (`-std=gnu89 -fgnu89-inline`) en gedraaid op de ROM (~8 s)
- [x] Disassembly in `disassembly/snesrc/` (banken $80,$81,$83,$8F,$A8-deel)
- [x] Vectoren gelabeld: RESET `$00:8000`, NMI `$00:83BC`, IRQ `$00:8AC3`
- [x] DMA/PPU-uploadroutines gevonden en gedecodeerd (zie GRAPHICS_MAP.md)
- [ ] Banken $82-$8E en $A9-$AF traceren (via jump-tabel bank $8F / extra seeds)
- [ ] Ghidra-setup (`ghidra/GHIDRA_SETUP.md`) blijft een optie voor later
      op een machine waar installeren wél kan; niet nodig om verder te gaan

### Fase 2 — Subsystemen in kaart brengen
Volgorde die het meest oplevert (zie `SUBSYSTEMS.md` voor de groeiende kaart):
1. Reset/startup `$00:8000` — PPU uitzetten, WRAM wissen, stack opzetten
2. NMI/VBlank-handler — waar per frame OAM/pads/DMA worden bijgewerkt
3. DMA-routines — alle writes naar `$4300-$4307` + `$420B` labelen
4. VRAM-uploadroutine(s) — `$2115/$2116` + `$2118/$2119`
5. Graphic-loader/decompressor — de routine die graphics in WRAM zet
6. Game-mode/state machine — titel, select, gevecht, Megazord-modus
7. SPC700-geluid — aparte CPU in de SNES; apart te analyseren, pas later nodig
8. Pointertabellen per character / animatie / aanval vinden

### Fase 3 — Sprites vinden (statisch, in de sandbox)
- [x] Systematische tile-kartering: regio `0x080000-0x13FFFF` is
      ongecomprimeerde 4bpp-planar tile-data (24.576 tiles, alignement
      bewezen, per-bank statistieken + contact-sheets) — zie
      [`GRAPHICS_MAP.md`](GRAPHICS_MAP.md) en `tools/map_tile_region.py`.
- [x] Laadketen bepaald: generieke uploaders in bank $80 met WRAM-parameters
      (`$89CD`, `$89FD`, `$8A39`, `$895E`) + vaste WRAM→VRAM uploads.
      Sprite-blokken worden dus via die parametergebieden aangestuurd.
- [x] Vulcode getraceerd: `$00:A750/$A800` (descriptor-modules `$88-$8B`,
      966 stuks, 6185 records) + `$01:$D68F` — exacte blok-grenzen per
      record vastgelegd. Zie [`SPRITE_MAP.md`](SPRITE_MAP.md).
- [ ] OBJ TEST / emulator-viewers: **niet beschikbaar** (gebruiker kan niets
      installeren; emulator-downloads ook geblokkeerd in sandbox) —
      statische route hierboven is de vervanger.
- [x] Per module/blob registreren in `inventory/sprite_inventory.csv`
      (966 module-rijen + 264 blob-rijen, gegenereerd uit het manifest)

### Fase 4 — Sprite-data apart leggen
- [x] Per module apart: preview-PNG's + manifest met chunk-bronnen
      (`extracted/sprites/modules/`); blobs gedecodeerd naar
      `extracted/blobs/` (264 bins + previews) — **gitignored**
- [ ] Per sprite: paletten + OAM-onderdelenlijst per frame (object-fase)
- [x] Alleen de inventaris-CSV en metadata (offsets/context) in Git

### Fase 5 — Nieuwe sprites maken & terugplaatsen (later)
- [ ] Beslissen: alleen tiles vervangen (zelfde animatie) vs. compleet nieuwe vechter
- [ ] Ongcomprimeerd: tiles overschrijven op dezelfde ROM-offset
- [ ] Gecomprimeerd: recompressie ≤ originele grootte, óf repointen/ROM uitbreiden,
      óf Asar-hook ná decompressie maar vóór DMA naar VRAM
- [ ] Testen in emulator bij elke wijziging; patch als BPS/IPS bewaren i.p.v. een nieuwe ROM

## Harde regels
- De `.sfc` en ruwe extracts komen **nooit** in Git (zie `.gitignore`).
- Elke bevinding wordt een notitie/vinkje in deze docs — niet alleen in je hoofd
  of in de Ghidra-database.
- Eerst begrijpen, dan pas snijden: geen ROM-writes tot de laadketen van een
  sprite bekend is.
