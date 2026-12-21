# ROM-info — Mighty Morphin Power Rangers: The Fighting Edition (USA)

Bron: Google Drive, map `hello kitty`
(`https://drive.google.com/drive/folders/1aloSFIg1LOoPZ_vDYCJHNI3B200MPwAJ`),
bestand `Mighty Morphin Power Rangers - The Fighting Edition (USA).sfc`
(Drive-ID `1s8EF31XxSLJ0cgMd_6xLw4fYJVxNMyTR`).
Lokaal: `rom/mmpr-fighting-edition-usa.sfc` (**gitignored — nooit committen**).

Reproduceerbaar met:

```bash
python3 tools/analyze_rom.py rom/mmpr-fighting-edition-usa.sfc --json extracted/rom_analyse.json
```

## Fingerprint

| Kenmerk | Waarde |
|---|---|
| Bestandsgrootte | 1.572.864 bytes (`0x180000`, 12 Mbit) |
| MD5 | `bdfcd02f353bc9745dda4556fb7db08a` |
| SHA-1 | `80a856dba0f12fd1e9eded75d219b854910e990f` |
| SHA-256 | `1b85c0690aa156a255c7f79e133e453345452698fa98abf8df744c262d0cf865` |
| CRC32 | `460B0A60` |
| Copier-header (512 B .smc) | **Nee** — header ligt exact op de LoROM-plek |

## Interne SNES-header (LoROM, file-offset `0x7FC0` = CPU `$00:$FFC0`)

| Veld | Waarde |
|---|---|
| Titel (21 bytes) | `POWER RANGERS FIGHT  ` |
| Map mode | `$20` — LoROM |
| Cartridge type | `$00` — ROM only (geen SA-1/SuperFX o.i.d.) |
| ROM-size code | `$0B` — header declareert 2048 KiB, **bestand is 1536 KiB** (zie onder) |
| SRAM size code | `$00` — geen SRAM |
| Country | `$01` — USA |
| Licensee | `$33` |
| Version | `0` |
| Complement / checksum | `$9B62` / `$649D` — XOR = `$FFFF` ✅ geldig |

⚠️ Let op de grootte-afwijking: de header zegt 2 MiB, het bestand is
1,5 MiB (`0x180000`). De CRC32 matcht wel de bekende USA-dump, dus het
bestand is correct; reken er in Ghidra/emulator op dat loaders op
**bestandsgrootte** moeten mappen, niet blind op de gedeclareerde 2 MiB
padding. De `ghidra-snes`-loader doet header-detectie op score
(LoROM vs HiROM) — controleer na import dat de laatste banken niet als
spiegeling/extra ROM worden weergegeven.

## Start-/vectorcode

- File-offset `0x000000` (CPU `$00:8000`, LoROM-bank 0) begint met
  `SEI CLD CLC XCE REP #$20 ...` — de klassieke SNES-resetinitalisatie.
  Het woord op file-offset `0x7FFC` (CPU-vector `$FFFC`) is `$8000`. ✅
- Vectorwoorden vanaf `$FFE0` (file `0x7FE0`):
  `BBFF FFEF 0000 DDF2 0000 83BC EAEF 8AC3 BFFF EFEF EFEB BEFE FAFF 83BC 8000 8AC3`
- Plausibele handlers in bank 0 (allemaal starten met
  `REP #$30 PHA PHX PHY PHB ...` = register-save proloog):
  - `$00:83BC` (file `0x3BC`) — komt 2× voor in de vectoren
  - `$00:8000` (file `0x0`) — reset/startup
  - `$00:8AC3` (file `0xAC3`) — komt 2× voor in de vectoren
- De exacte native/emulation-toewijzing van de `$FFE0-$FFFF`-vectoren
  verifiëren we in Ghidra zodra de registers gelabeld zijn; de ruwe
  woorden hierboven zijn de bron van waarheid.

## Strings die ertoe doen

| File-offset | Tekst |
|---|---|
| `0x1F6` | `PROGRAMD BY NATSUME 1995 PROGRAM:` (+ GRAPHIC/SOUND-credits) |
| `0xB88B` | `TEST MODE` |
| `0xBAA1` | `OBJ TEST` — verborgen sprite/tile-viewer in het debugmenu |
| `0xBA4F` / `0xBA78` / `0xBABE` | `SE TEST` / `BGM TEST` / `EXIT` |
| `0xC176` / `0xC18F` | `TIME MODE` / `FACE DISPLAY`, `SOUND MODE` |

De `OBJ TEST`-strings bevestigen het verborgen debugmenu dat in de
literatuur over deze game beschreven staat. Dat is onze snelste
manier om de sprite-inventaris te maken (fase 3 van het plan).

## Bank-entropie (32 KiB-blokken, ruwe classificatie)

| File-bereik | Entropie | zero% | Vermoeden |
|---|---|---|---|
| `0x000000-0x07FFFF` | 5,5–7,0 | 5–20% | Code (`$80-$9F`-banken) + datatabellen |
| `0x080000-0x13FFFF` | 4,6–5,7 | 30–46% | Graphics/tiles (4bpp-planar bevat veel `0x00`) en/of tilemaps — **hier eerst tiles zoeken** |
| `0x140000-0x17FFFF` | 6,3–7,0 | 8–20% | **Code + data-tabellen** (banken `$A8-$AF`): snesrc traceerde er o.a. de palette-routine `$A8:9056` (zie `GRAPHICS_MAP.md`). Een 4bpp-scan geeft hier ruis — terecht, het zijn geen tiles |

## Tile-scan bevinding (2026-12-21, met `tools/extract_tiles.py`, 4bpp)

De regio **`0x080000-0x13FFFF` is direct leesbaar als ongecomprimeerde
SNES 4bpp-planar tiles** — geen decompressie nodig om de tiles te zien:

| File-offset | CPU (LoROM) | Resultaat van 4bpp-scan |
|---|---|---|
| `0x080000` | `$90:8000` | Duidelijk herkenbare Megazord/robot-tiles (torso, hoofd, benen) |
| `0x090000` | `$92:8000` | Robot-/monsteronderdelen, groot gebogen object, klauwen |
| `0x0A0000` | `$94:8000` | Robot-/Megazord-tiles (o.a. benen/voeten) |
| `0x100000` | `$A0:8000` | Robot met wapen/zwaard, laarzen, hand |
| `0x120000` | `$A4:8000` | Handen/klauwen, gehoornd monster, robot-torso |

Kanttekeningen:

- De tiles staan in ROM-volgorde van elkaar (sprite-onderdelen achter
  elkaar), **niet** in de 16-koloms raster die onze scan toont. Per sprite
  is de juiste breedte/opbouw nog onbekend — daarvoor zijn de OAM-partlijsten
  (uit de gamecode) of de OBJ TEST-viewer nodig.
- De menselijke Ranger-sprites zijn in deze scans nog niet apart
  geïdentificeerd; ze kunnen verderop in dezelfde regio staan, of in een
  andere (mogelijk wél gecomprimeerde) regio. Dat is fase-3-werk.
- Download-/extractbestanden van deze scans blijven lokaal in
  `extracted/` (gitignored).

## Volgende stap
Fase 1: Ghidra-project opzetten (`ghidra/GHIDRA_SETUP.md`). Daarna pas
fase 3: sprites inventariseren met OBJ TEST + emulator-debugger.
