# Sprite-kaart — hoe graphics in deze ROM echt geladen worden

> Status: **byte-gegenifieerd** (elke claim hieronder is teruggerekend naar ROM-bytes
> of getraceerde code). Alleen items die expliciet als "nog onopgelost" staan
> gemarkeerd zijn niet volledig dichtgetimmerd.
>
> Extractie uitgevoerd met `tools/extract_sprites.py`. Resultaat in
> `extracted/sprites/` en `extracted/blobs/` (gitignored). Register:
> `inventory/sprite_inventory.csv` (966 module-rijen + 264 blob-rijen).

## Het laadmechanisme (3 lagen)

### Laag 1 — Descriptor-modules (banken `$88-$8B` expanded) → directe DMA

`$00:A750` (entry `$00:A83F` voor `$E2=0`) leest per module een recordlijst:

- Argument (A): bits 14-15 kiezen mirrorbank (`$08/$09/$0A/$0B` = expanded
  `$88/$89/$8A/$8B`); bits 0-11 = id (byte-offset).
- Pointer = woord op `$8002 + id` in die bank. `0` = lege module.
- Records van 4 bytes tot een woord met bit15 gezet (`$FFFF`):
  - woord0 = `tileWord` (even, klein): X = tileWord + `$E0` (caller-basis, vaak 0 of $18)
  - woord1 = gepakt: `srcOff = woord1 & $FFC0`, `srcMirrorBank = woord1 & $3F`
- Per record: cachecheck (`$07C0,X`), `$E4 = srcOff`, `$E6 = srcMirrorBank`,
  `$E2 = $A7B8[X]` (VRAM-doel-wordslot uit de 32-woorden-tabel op `$00:A7B8`:
  `$4000,$4040,...,$5CC0`), daarna `$00:A800`.

`$00:A800` bouwt per record een WRAM-descriptor op `$0800` (cursor `$22`, stride `$12`):
`$E2, $E4, $E6` en +`$100`/+$200-varianten. `$00:8A39` voert per descriptor
**4 DMA's van 128 bytes** uit: VRAM-words `$E2 + k*$100` ← ROM-bank `$E6` op
`$E4 + k*$200` (k=0..3). Dus: **1 record = 16 tiles = 4 chunks van 4 tiles**,
ROM-chunks `$200` uit elkaar, VRAM-chunks `$100` woorden uit elkaar.

Census (gevalideerd via lijst-`packing`: echte lijsten liggen aaneengesloten,
2-byte `$FFFF`-terminator):

| bank | modules | records |
|------|---------|---------|
| `$88` | 263 | 1711 |
| `$89` | 260 | 1887 |
| `$8A` | 224 | 1069 |
| `$8B` | 219 | 1518 |
| **totaal** | **966** | **6185** |

Chunk-deling is gangbaar (converter-dedup op 128B-niveau): 6180 distancte
chunk-starts in `$90-$A7`; verdeling refs/chunk: 1902×1, 1272×2, 690×3, 650×4,
378×5, … max 38. Slechts **20 van de 6144** 128B-eenheden in `$90-$A7` worden
door geen enkele module geraakt (4 groepen van 4: `$90` units 0/4/8/12 en
210/214/218/222, `$99` 144/148/152/156, `$A1` 35/39/43/47, `$A3` 16/20/24/28) —
vermoedelijk materiaal voor een ander pad of oude/alternatieve data.

Bekende statische aanroepers (16 modules): tabellen `$8F:9F5B` en `$8F:9FB0`
(8 entries elk, `$E0=$18`, selector WRAM `$063E`). De meeste modules worden
runtime aangeroepen met een id uit objectvelden (o.a. WRAM `$1302,X`) — dat
koppelvlak (welk object = welke module) is de volgende fase.

### Laag 2 — Blob-tab `$AF:8000` → WRAM-staging → decompressie

Tabel van 3-byte entries `[off16, bank8]` op expanded `$AF:8000`, **264 entries**.
`$00:$99AE/$99C1` leest entry[hard index], zet bron `$E0/$E2`, doel `$7F:0000`,
en `$00:$95F8` dispatcht op de subtype-byte van de blob:

| subtype | handler | formaat | census |
|---------|---------|---------|--------|
| 0 | `$960F` | `[00][count:u16][bytes]` (ongebruikt in deze tabel) | 0 |
| 1 | `$963F` | `[01][uitSize:u16][LZ-stroom]` | 199 |
| 2 | `$977B` | `[01]`-variant: `[02][outBytes:u16][oneven byte?][woord-RLE]` | 65 |
| 3 | `$A58B` | vermoedelijk ongebruikt | 0 |

LZ ($963F): vlagwoord u16 LSB-first; bit 0 → literal-byte; bit 1 → backref
`[offset:11][len-3:5]` t.o.v. huidige uitvoerpositie; vlagwoord `$0000` →
16 literal-bytes ineens. Termineren bij `uitSize` bytes (asm is word-georiënteerd
met +1 byte-stappen; byte-semantiek is equivalent, incl. de 1-byte overshoot die
de guard-byte op `dest+size` herstelt).

Woord-RLE ($977B): controlebyte bits7-6 = modus, bits5-0 = n:
`%00` n+1 literale woorden · `%01` woord ×(n+2) · `%10` oplopend ×(n+2) ·
`%11` aflopend ×(n+2). Oneven `outBytes` → eerst 1 extra byte die als hoge byte
van het laatste woord eindigt. Typisch tilemap-data.

Alle **264 blobs decoderen exact naar hun header-lengte** (validatie van tabel +
beide decoders). Groottes: 114× LZ-2048B, 51× LZ-8192B, 46× RLE-2048B, …
Blob-032 is visueel bevestigd: het **titel-logo** ("Mighty Morphin Power Rangers /
The Fighting Edition", 8192B = 256 tiles).

### Laag 3 — WRAM-uploads naar VRAM ($89CD / $89FD / $895E)

Gedecodeerde/geragede data in WRAM gaat via drie uploaders naar VRAM
(zie `docs/SUBSYSTEMS.md` voor de details uit de trace):

- `$89CD`: generiek, params op `$40-$47` (src-adres/bank, VMADD, lengte).
- `$89FD`: tabel-uploader over WRAM `$04C0-$04DE` (gevuld door `$01:$D68F`
  uit `$E0/$E2/$E4/$E6`; o.a. `$01:$8F00`, `$01:$93CA`, `$01:$CC1F`).
- `$895E`: multi-block uploader op WRAM `$7E:2000` (instructie-voor-instructie
  ontleed uit de ruwe bytes `$895E-$89CC`): exit als woord op `+$00` ≠ 0 of
  `+$02` = 0; daarna DMA1-blokken `[lengte][VMADD][data...]` vanaf `+$04`
  (bit15 van VMADD → `$2115` = `$81`, anders `$80`), volgende record op
  `X+4+lengte`, einde als `X == [+$02]`, waarna `+$02` = 0 wordt gezet.
  **Er bestaat geen schrijver van dit blok in deze ROM** — zie "Fix 3"
  hieronder. `$895E` is in de praktijk een no-op.

## Fix 3 — de schrijver van het `$895E`-blok bestaat niet (bewezen)

Het blok is nu exact ontleed (`$895E-$89CC`, byte-voor-byte): het leest
woorden op WRAM `$7E:2000` (`+$00` = vlag: ≠0 → exit; `+$02` = eind-offset:
=0 → exit), per record `[lengte][VMADD][data]` vanaf `+$04`, bronadres
`$2000+X+8`, lengte → `$4305`/`$D0`, VMADD `&$7FFF` → `$2116`, bit15 →
`$2115` (`$81`/`$80`), DMA1 (`$4304=$7E`, `$4300=1`, `$4301=$18`), volgende
record op `X+4+lengte`, stop als `X == [+$02]`, daarna `STX $2002` (=0).

**Wie zet `[$2002]` ooit ≠0? Niemand.** Alle mechanismen zijn uitgesloten
met byte-scans over de codegebieden + volledige traces (snesrc, onzaaid met
de `$8F:8039`-state-tabel, de NMI-tabel `$83DE` en alle indirecte
jumptabel-targets; daarna nóg een reseed met alle `JMP ($E0)`-tabellen —
nog steeds geen enkele schrijver gevonden):

1. Absolute/geïndexeerde/lange stores op `$2000-$200F`: 0 echte hits
   (alle scan-hits zijn JSL-operandbytes of data; gecontroleerd).
2. WRAM-poort `$2180-$2183` (CPU): alleen subtype-0 blob-copy `$960F` en de
   reset-wisroutines `$80E0/$8112` (die vullen `$7E:2000` juist met nullen).
3. DMA/HDMA naar `$2180`: alleen de twee wis-DMA's; geïndexeerde
   DMA-register-writes: 0; HDMA-B-bus nooit `$80`.
4. `MVN`/`MVP` naar bank `$7E`: 0 echte hits.
5. Pointer-stores `STA [$E4]`: alleen de decoders, memcpy `$99E3` (22
   aanroepers, alle dests geumerereerd — geen `$7E:2000`), reverse-copy
   `$DD3E` (0 aanroepers; dests `$8000/$9000`-gebaseerd) en de `$AFxx`-
   shuffle (bereik <$2000).
6. Blob → `$7E:2000`: alle 37 `$99C1`-destinaties geclassificeerd (geen
   `$2000`; tabel-gestuurd = `$4000`), de 264 gedecodeerde blobs passen
   0× in de `$895E`-grammatica, sound-aanroeper `$28:97E9` → `$7F:8000`.
7. DP-wissel (`TCD` met `$2000`): 0 patronen.
8. `[$2002]`-zetter: alleen `$9981` (zeroed) en `$895E` zelf (wist op einde).

Conclusie (100%): het blok blijft altijd leeg (`$9981`/reset zetten
`$2000=$2002=0`), `$895E` verlaat direct via de `BEQ`. De routine is
vestigiaal — de echte VRAM-uploads lopen via `$89CD`, `$89FD` en `$8A39`.
Voor sprite-vervanging is dit pad dus irrelevant.

## Stap 1 — object-/OAM-systeem (opgelost)

Per-frame renderketen (bank `$00`): `$00:B174`-familie roept
`JSL $00A57D` → `JSL $00A13B` aan.

- **`$00:A57D`** verbergt alle 128 sprites: cursor `$20 = $01FC`, byte `$E0`
  naar `$0D01+$10k` in vier groepen (sprites 0/4/8…, 1/5/9…, enz.).
- **`$00:A13B`** loopt 16 queues af: vlagwoorden `$07A0-$07BE`, X-offsets
  `$00,$20,…,$1E0`, roept per queue `$00:A220` aan.
- **`$00:A220`** (queue-walker): bitmask-loop over de 32 slots op
  `$7EB000,X`. Per gezet bit: `Y = [slot]`, slot := `$FFFF`. Als
  `$1382,Y` bit15 gezet heeft én `((Y>>2) ^ $08) & 1 == 0` → overslaan
  (om-en-om-frame-flicker). Anders: `$E0 = $1101,Y - $0630` (scroll-X),
  `$E2 = $1181,Y - $0632`, `$E4 = $1382,Y & $7E00`,
  `$E6 = $A277[$1402,Y]` (woorden `$0000,$0000,$0000,$00C0`; alleen index
  0-3 zinvol), `A = $1380,Y`, `JSR $A283`.
- **`$00:A283`** (part-renderer; DB = mirrorbank uit A-bits14-15):
  eerste part-pointer = woord op `$8000 + (A & $0FFF)` in bank `$88-$8B`.
  Part-entry = 6 bytes: `[+0] Xpos` `[+2] Ypos` `[+4] attr` `[+6] next`
  (`$7FFF` = einde). Per part: X = partX + `$E0` (het spiegel-pad via
  `BIT $E4`/BVC is **dood**: `$E4 & $7E00` heeft lage byte altijd `00`,
  dus V=0 → altijd het rechte pad); buiten bereik → volgend part.
  Y = partY + `$E2`; buiten `$00-$DF`/`$FFE0-` → verberg (`$E0E0`).
  Tile-woord = `((attr & $CFFF) ^ ($E4 & $78FF)) + (($E4 & $0700) | $E6)`
  → `STA $0D02,X`. OAM-cursor (`$20`, start `$01FC`) -= 4 per part.
  **Prioriteitstabel** `$A37D-$A57C` (128 entries à 4 bytes, geïndexeerd
  met de rauwe cursor X): maskWord = enkele bit die per 8 entries
  cyclt (`$0002,$0008,…,$8000`), groupWord = `(X>>5)*2`. Als de
  carry van de X-bereiktest gezet staat: `OR (mask>>1)` in
  `$0F00,Y` (OAM-hoogtetabel-schaduw); als part-attr bit13 = 0:
  `EOR mask` (toggle). Deze tabel werd door snesrc als code
  misdisassembleerd — de ruwe bytes zijn leidend.
- **Statisch pad `$00:A27F`** (`JSR $A283; RTL`, `$E4=$2000`, `$E6=0`):
  `$01:8505`-loop over `$1500,X*4`-templates én de `$8F`-serie
  (`LDA #$81xx; JSL $00A27F` → expanded `$8A:$8100+`) voor HUD/statische
  elementen.

Objectvelden (WRAM, `X` = object-offset): `$1300` huidige module,
`$1302` doelmodule, `$1380` render-module (A voor `$A283`),
`$1382` attributen (b15 = flicker-skip in walker, b14 = facing in
`$03`-streams, b11-14 worden in de tile-XOR gemengd, b6
spiegel-coördinaat is dood), `$1400` (pad via `JSL $009D10`),
`$1402` tilebase-selector (`$03:$8650`-tabel → `$E0`-basis voor
`$A750/$A83F`; `$00:$A277` → `$E6` voor `$A283`), `$1101` Xpos,
`$1181` Ypos, `$1500` statische template-index.

Module-wissel (`$03:85xx`): als `$1302,X ≠ $1300,X` en
budget-teller `$2A` (`≤ $0161`) het toelaat: `$A83F` (of `$A750`
als `$1402,X = 0`), daarna `$1300,X = $1380,X = $1302,X`.

**Compositie-formule voor extractie:** part → schermpos
`(objX - scrollX + partX, objY - scrollY + partY)`; VRAM-tile-index via
bovenstaande tile-formule; ROM-tile via het `$A750`-record dat die
VRAM-slot (`$A7B8`-tabel) vult; flips uit finale attr-bits
(15 = V, 14 = H = part14 ^ obj14); palet = finale attr-bits 9-11.

Apart systeem (géén OAM): **particle-registratie** `$00:A898` +
consument `$00:AA4E` (32 slots `$1D00/$1E00/$1F01/$1F81/$1E02/$1E82`;
schrijft tilemap-markers op `$7EC400`). Enige aanroeper:
animatie-stream-handler `$03:FEB8` (streamwoorden → `$E2` type,
`$E4` = objX ± w1 met facing-teken, `$E6` = objY + w2, `$E8` = w3,
`$EA` = object-index).

## Stap 2 — paletten (mechaniek opgelost)

CGRAM-schaduw WRAM `$0900` (DMA `$00:87D9`: `$2121=0`, `$4301=$22`,
lengte `$0200` → alle 256 kleuren). Vullen via **palette-blender**
(expanded `$A8`):

- Wrapper **`$28:9034`**: `$EC = 16` kleuren; `$EE/$F0/$F2` ×16
  (palet-indices); `JSL $289056`. **168 aanroepers.**
- Kern **`$28:9056`**: bron A = woord op `$A8:$9824 + $F0*2 + 2i`,
  bron B idem met `$F2` — 16-kleurenpaletten in BGR555 (index 0 =
  transparant/achtergrond, laatste vaak `$7FFF`). Fade-niveau `$E0`
  (0-31) kiest ramp-pointer uit tabel `$A8:$916C` (32 ramps à 32 bytes
  vanaf `$91AC`; ramp 0 = alles nul → kopieer A). Per kanaal:
  uit = A + teken-gecorrigeerde ramp[`|B−A|`] (groen via >>2-opzoek en
  <<2-terug). Resultaat → `$0900 + $EE*32` (doelrij `$EE` 0-15).
  30 directe aanroepers van `$9056` met eigen params.
- Per-sprite paletkeuze: finale OAM-attr bits 9-11 (zie stap 1).

Nog open binnen stap 2: welke `(doelrij, bronA, bronB, fade)` per mode
wordt gebruikt — de 198 call-sites hebben runtime-params; vereist
per-mode trace van de load-routines. De previews in `extracted/` zijn
daarom (nog) grijs.

## Stap 3 — frame-rendertool (gebouwd)

`tools/render_frame.py` componeert een compleet frame uit één module:
partlijst (pointer op `$8000+id`, 6-byte records) + gesimuleerde
`$A750/$A800/$8A39`-uploads (records uit `extracted/sprites/modules.json`,
VRAM-doelen via `$A7B8`) + `$A283`-tileformule + paletten uit
`$A8:$9824`. Gebruik:

    python3 tools/render_frame.py rom/mmpr-fighting-edition-usa.sfc \
        --module 88:004 --scale 2 --out extracted/frames/MOD-88-004.png
    # opties: --selector 0-3, --attr 0x2000, --objx/--objy/--scrollx/--scrolly,
    #         --mode engine (SNES-clipping), --part-size auto|8|16|32,
    #         --layout snes|raster|morton|quadrant|perm, --palette-base N, --debug

**Gemengde spritegroottes (nieuw bewijs vs. eerdere aanname "alles 16×16"):**
alle `$0102`-shadow-traces zetten `$2101 = $60/$61/$62` (size-selectie
3 = klein 16×16 / groot 32×32). `$00:A57D` initialiseert de OAM-hoogtetabel
`$0F00` per frame op `$AAAA` (size-bit = 1 = groot); `$00:A283` toggelt
precies dat bit via de `$A37D`-maskertabel als de **ruwe** part-attr bit13
= 0 → klein; bit13 = 1 → groot blijft. (Bit13 verdwijnt daarna uit het
OAM-woord door de `$CFFF`-maskering — het is een interne engine-vlag.)

**Fetch = SNES-hardwarelayout**: subtile-offset = `tx + 16*ty` voor
zowel 16×16- als 32×32-sprites (8×8-rijen op stride 16 tiles = $100
woorden). De ROM-record van een 32×32-part staat in rastervolgorde
(4 tiles/rij); `$A800` stride't de vier 4-tile-chunkjes naar
VRAM-offsets 0/$100/$200/$300 woorden — exact de hardwareposities.
(Eerder hier `kwadrant-layout` verondersteld; dat was fout — de
"0 missers"-toets mat alleen tile-beschikbaarheid, niet de
fetch-volgorde. Geverifieerd door de perfecte render van `$8A:$108`
en van alle fighter-frames met alleen de fetch-fix.)

**Loadsim-sweep over alle 966 modules**: met `--loadsim` (cumulatieve
`$07C0`-cache in (bank,id)-volgorde, zustermodules inbegrepen — in het
spel blijft de cache tussen modulewissels bestaan) renderen 924 frames
met **0 tile-missers**; 42 modules hebben geen bruikbare partlijst
(te groot canvas → nette foutmelding i.p.v. MemoryError). 14 subtiles
zijn daarbij via een continuïteit-keuze gevuld (zie de
catalogusnotities).

Paletten: de tool neemt bronpalet `finaleIndex + --palette-base` uit
`$A8:$9824`; de echte CGRAM-rijen zijn blender-outputs (zie stap 2), dus
preview-kleuren zijn indicatief (bronpalet 4 is o.a. een grijswaarden-ramp).

## Stap 4 — alles los geëxtraheerd (sprites, achtergronden, HUD, menu's)

`tools/extract_all_assets.py` exporteert elke graphics-asset apart naar
`extracted/assets/` en schrijft het register `inventory/asset_catalog.csv`
(1252 assets). Structuur:

| pad | inhoud |
|-----|--------|
| `extracted/assets/sprites/` | 924 samengestelde frames (966 modules − 42 zonder bruikbare partlijst in eigen-record-simulatie), PNG per module |
| `extracted/assets/tilesets/` | 199 subtype-1 blobs als tile-sheets (BG-/menu-/titel-tilesets; 2048 B = 64 tiles, 8192 B = 256 tiles) |
| `extracted/assets/tilemaps/` | 65 subtype-2 blobs als tilemap-index-sheets (woord-data; de `.bin` in `../blobs/` is de ruwe decompressie) |
| `extracted/assets/blobs/` | alle 264 gedecodeerde blobs (ruwe bytes) |

Categorieën in het register zijn **meetbare eigenschappen, geen namen**:
`fighter_candidate_groot` = hoge multi-part frames (hoogte ≥ 80 px),
`effect_icon_1part` = modules met exact één 32×32-part (11 stuks, o.a.
`MOD-$8A-$398/$39C/$550/$554/$558/$568/$56C/$570`, `MOD-$88-$168`,
`MOD-$8B-$1AC/$1B0` — effect-/projectielkandidaten op vorm), enz.
Alle 924 frames renderen met 0 missers via de loadsim-cache (zie
stap 3); waar een slot door meerdere modules kan zijn gevuld, is de
continuïteit-beste kandidaat gekozen (14 subtiles totaal).

Bekende menu-/titel-assets (code-geverifieerd): blob-032 = titel-logo
(8192 B, visueel bevestigd); in de titel-routine (`$00:AD50`-omgeving)
worden blob-008 → VRAM `$5800`, blob-010 → VRAM `$7000` (tilesets) en
blob-012 → `$7E:A800`, blob-013 → `$7E:A900` (kleine HUD-tilemaps) geladen.

Statische `$00:A27F`-partlijsten (HUD/meters/menu-onderdelen): 22 stuks
gevonden in de code (`$8A:$020`, `$8A:$100-$13C`, `$160/$190/$198/
$1C8/$1CC`). Hun tiles wonen niet in de `$A750`-cache maar in lineaire
blob-uploads naar VRAM `$0000/$1000/$2000` van de bank15-init-scope
waarin de draw-site draait. Previews (`static_hud/`, alle 0 missers)
gebruiken per static de juiste scène-dict, herleid uit de upload-asm
(`$99AE/$9897`-clusters in entry0/16/32 en de `$938D`-/`$9B88`-groepen),
gamesim-snapshot-provenance en oogverificatie van elke render:

| scène | VRAM $0000/$1000/$2000 | statics |
|-------|------------------------|---------|
| S0 (entry0) | blob-096/097/098 | $100,$104,$108,$10C,$110,$114,$120,$124,$160 |
| S16 (entry16) | blob-099/097/098 | $118,$11C |
| S32 (entry32) | blob-100/101/098 | $128,$12C,$130 |
| G2a ($938D-groep) | blob-208/209/210 | $134,$138,$13C,$190,$198 |
| G3 ($9B88-groep) | blob-224/225/098 | $1C8,$1CC |

Uitzondering: `$8020` (per-object `$E4/$E6` uit tabellen `$A63E/$B59E`)
heeft geen eenduidige preview en blijft data-only in het register.

Nog niet samengesteld: complete arena-achtergronden als screenshot.
De losse delen liggen klaar (tilesets + tilemaps + `.bin`); compositie
vraagt per-mode VRAM-layout + PPU-configuratie (`$0108-$0112`-shadow)
+ paletten — de mode-init routines laden de blobs wel aantoonbaar
opeenvolgend naar `$0000/$1000/...` (tiles) en `$6000/$6800/...` (maps).

## Wat er geëxtraheerd ligt

| pad | inhoud |
|-----|--------|
| `extracted/sprites/modules.json` | manifest: 966 modules, per record tileWord + 4 chunk-bronnen (bank/adres/file-offset) |
| `extracted/sprites/modules/MOD-BB-III.png` | preview per module (records als 16-tile strips, grijs) |
| `extracted/blobs.json` | blob-stats |
| `extracted/blobs/blob-NNN.bin` | 264 gedecodeerde blobs (ruwe bytes) |
| `extracted/blobs/blob-NNN.png` | preview van subtype-1 blobs (lineaire tiles) |
| `extracted/frames/` | samengestelde frames per module (`tools/render_frame.py`, stap 3) |
| `extracted/assets/` | alles los (stap 4): `sprites/` 924 frames, `tilesets/` 199 sheets, `tilemaps/` 65 index-sheets, `blobs/` 264 bins |
| `inventory/asset_catalog.csv` | register van alle 1252 assets (stap 4) |
| `extracted/bank_sheets/` | eerdere lineaire bank-sheets (32KB banks als tile-grid) |
| `inventory/sprite_inventory.csv` | register met 1230 rijen |

Belangrijk besef voor de "sprites apart leggen"-stap: **een record is géén
sprite-afbeelding**. Een record uploadt 16 tiles naar VRAM-werkslots; het
objectsysteem (OAM + `$00:A898`-tabellen `$1D00/$1E00/$1F00/$1F81/$1F01` +
objectstructen) componeert daar frames uit. De previews zijn dus
tile-verzamelingen per module, geen eind/sprites. De montage (welke tiles +
posities + flips + paletten per frame) is inmiddels gebouwd in stap 3
(`tools/render_frame.py`); wat nog ontbreekt zijn de namen (welk
personage/actie bij welke module hoort) en de load-set-simulatie.

## Open punten (expliciet)

1. **Module→personage/actie-koppeling**: `$1302`-module-ids zijn
   runtime-waarden; per object-initialisatieplek benoemen (verfighters,
   Megazord, HUD) is nog niet gedaan. De frame-montage zelf kan de
   rendertool (stap 3); wat nog mist voor 419 modules is de
   load-set-simulatie (welke modules zijn samen in de VRAM-cache geladen).
2. **Palet-mapping per mode**: welke `$9034/$9056`-params (doelrij,
   bronA/bronB uit `$A8:$9824`, fade) per mode/vechter horen — vereist
   trace van de ~198 call-sites.
3. **20 ongerefereerde 128B-eenheden** in `$90-$A7` (zie hierboven).
4. **`$95F8` DBR-dans**: de byte-sequentie `PHB PHK PLB PHY LDA [$E0] ...`
   is geverifieerd, en de data-layout (tabel + headers + 264/264 exacte
   decodes) is zeker; de exacte DBR-stacklogica bij de subtype-read is nog
   niet volledig gereconstrueerd (raakt de extractie niet).
5. **Nog niet benoemde helpers**: `$00:$DD3E` reverse-copy (0 aanroepers
   gevonden), `$00:$9D10` (pad uit `$03:85xx` als `$1400,X` gezet is),
   snesrc-desyncs bij `BRK #$86`-bytes in de NMI-tabeltargets.
6. **Banken `$84-$8E`** blijken data (geen code-prologues); `$82:$8000`-
   dispatcher is deels getraceerd. Disassembly in `disassembly/snesrc/`
   is onzaaid met `$8F:8039` (43 targets) + NMI-tabel + indirecte
   jumptabel-targets (snesrc in `/tmp/ext_tools/snesrc` gepatcht).

## Volgende stappen (voorstel)

1. ~~Object-systeem tracen + frames renderen~~ — gedaan (stap 1 + stap 3,
   `tools/render_frame.py`). Resterend: load-set/cache-simulatie voor de
   419 modules met gedeelde slots.
2. Module-ids koppelen aan personages via objectinitialisatie-plekken.
3. Paletten uitzoeken (CGRAM `$A8:9056`, `$0900`-uploads) en previews in kleur.
4. ~~`$895E`-blokschrijver vinden~~ — bewezen: bestaat niet (vestigiaal).
   Ontbrekende banken disassembleren blijft optioneel.
5. Pas dán: sprite-vervanging voorbereiden (ROM-patchpad per record vastleggen).
6. Arena-achtergronden als screenshot componeren: per-mode VRAM-simulatie
   (blob-uploads naar `$0000+`/`$6000+`) + PPU-shadow `$0108-$0112` +
   paletten; de losse tilesets/tilemaps liggen klaar (stap 4).
