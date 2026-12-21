# Ghidra-setup (op je eigen pc)

> **Status-update:** de gebruiker kan niets installeren, dus het eigenlijke
> decompileerwerk is in de sandbox gedaan met **snesrc**
> (zie `disassembly/README.md` en `docs/GRAPHICS_MAP.md`).
> Dit document blijft bruikbaar als er ooit een machine mét installatie-
> mogelijkheden beschikbaar is — de registerlabels hieronder zijn ook
> voor snesrc-analyse en verdere handmatige tracing waardevol.

## Benodigdheden

1. **JDK 21 (64-bit)** — Ghidra eist een specifieke JDK-major; gebruik
   exact wat de door jou gekozen Ghidra-release vraagt.
2. **Ghidra** (release-ZIP van github.com/NationalSecurityAgency/ghidra) —
   uitpakken, `ghidraRun.bat` (Windows) of `ghidraRun` (Linux/macOS).
3. **SNES-extensie**: `joshleaves/ghidra-snes`
   (https://github.com/joshleaves/ghidra-snes)
   - Bouwen volgens de README van dat project
     (`GHIDRA_INSTALL_DIR=<ghidra-map> ./gradlew clean buildExtension`)
     óf een gezipped release in `dist/` gebruiken.
   - In Ghidra: **File → Install Extensions… → +** → kies de ZIP → herstart.
   - De extensie levert een SNES ROM-loader en een 65816-taalspecificatie
     (`65816:LE:24:snes`) met LoROM/HiROM-detectie op score, WRAM-mirrors
     en MMIO-labels. Jouw ROM is ROM-only LoROM (zie `docs/ROM_INFO.md`).

## Project aanmaken

1. **File → New Project** (non-shared), naam bijv. `mmpr_fighting_edition`.
   ⚠️ De projectmap (`*.gpr` + `*.rep/`) blijft **buiten** deze repo of
   in een genegeerde map — ze staat al in `.gitignore`.
2. **File → Import File…** → selecteer een **kopie** van de ROM
   (bijv. `rom/mmpr-fighting-edition-usa.sfc` uit deze repo, lokaal).
   - Kies format **SNES ROM Loader** (niet "Raw Binary").
   - Controleer de detectie: verwacht **LoROM**, 12 Mbit bestand
     (`0x180000`) dat in de header 2 MiB declareert — vertrouw op de
     bestandsgrootte, niet op padding tot 2 MiB.
3. Laat bij de eerste vraag het startadres op **`$00:8000`** staan
   (resetcode; bevestigd: `SEI CLD CLC XCE …`).
4. **Analysis → Auto Analyze** aan laten staan. Eerste run kan lang duren.
5. Zet daarna in **Analysis → Analysis Options** eventueel extra
   passeurs aan en her-analyseer selectief na het labelen hieronder.

## Direct te labelen registers (SNES MMIO)

| Adres | Symbool | Betekenis |
|---|---|---|
| `$2100` | BGCOLOUR / INIDISP | Scherm aan/uit + helderheid |
| `$2101` | OBSEL | OBJ tile-base + grootte |
| `$2102-$2104` | OAMADDL/H/L, OAMDATAW | OAM-schrijfport |
| `$2105` | BGMODE | BG-modus |
| `$2107-$210A` | BG1SC…BG4SC | Tilemap-adressen per BG-laag |
| `$210B-$210D`, `$210E/F`, `$2110/11`, `$2112/13`, `$2114/15` | BGxNBA/BGxHOFS/… | Tile-bases + scroll |
| `$2115` | VMAIN | VRAM increment-mode |
| `$2116-$2117` | VMADDL/H | VRAM-adres |
| `$2118-$2119` | VMDATAL/H | VRAM-data |
| `$2121-$2122` | CGADD/CGDATA | CGRAM (palettes) |
| `$420B` | MDMAEN | DMA-kanalen starten |
| `$420C` | HDMAEN | HDMA-kanalen starten |
| `$4218-$4219` | JOY1L/H | Pad-state |
| `$4300-$4307` | DMA0 $4300-ctrl, `$4302` bron-lo, `$4303` bron-hi, `$4304` bron-bank, `$4305-$4306` lengte (+$2102/$2103 op ch0) | DMA-kanaal 0–7 (zelfde patroon per +$10) |
| `$4016` | JOYpad-strobe | Controller latch |

Geheugenzones om te benoemen: WRAM `$7E:0000-$7F:FFFF` (stack + buffers),
ROM LoROM-banken `$80-$FF:8000-$FFFF` (via de loader al gemapt).

## Werkwijze na import

1. Repareer de resterende fouten in instructiewidths na
   `SEP/REP` (M/X-vlaggen) — de extension modelleert dit, maar data-in-code
   en bankwissels blijven handwerk.
2. Label de vectoren `$FFE0-$FFFF` (ruwe woorden staan in `docs/ROM_INFO.md`).
3. Doorzoek de listing op writes naar `$4300-$4307` / `$420B` — dat zijn
   alle graphics-/audio-uploads. Schrijf per routine een notitie in
   `docs/SUBSYSTEMS.md`.
4. Exporteer regelmatig: **File → Export Program → Assembly**
   naar `disassembly/` (tekst, wél commitbaar) en bewaar handmatige
   hernoemingen als een `.csv` met `adres;nieuwe_naam` in deze map,
   zodat het werk reproduceerbaar is zonder de Ghidra-database.

## Wat de emulator blijft doen (Ghidra kan dit niet)

Ghidra is statisch: geen beeld, geen runtime-registerwaarden.
Voor "waar komt déze sprite op het scherm vandaan" blijft
**Mesen-S of bsnes-plus** (PPU-viewers + VRAM-write-breakpoints)
het hoofdgereedschap — zie Fase 3 in `docs/DECOMPILE_PLAN.md`,
inclusief de verborgen `OBJ TEST`-viewer van de game zelf.
