# Titel-screen & de gouden bliksem — analyse-status

Doel: de titel van *MMPR: The Fighting Edition* realistisch nabootsen
(ROM → afbeelding), inclusief de **gouden bliksemschicht + witte wisps**
die v3 (`composed/title_screen.png`) mist. Alle renders hieronder zijn
**ooggecheckt** (PNG naast `ref.raw`); exact-match alleen is *niet*
voldoende (zie les qq/rr).

## Bewezen mechaniek (deze ronde)

### $A283/OAM-attribuut — E4 is een masker, geen tegelbank
`$00:A283` bouwt het OAM-attr-woord zo:
```
E8 = E4 & $78FF ; EA = (E4 & $0700) | E6
attr = (tabel_attr & $CFFF) ^ E8 + EA     ; + = CLC/ADC
```
* **E4=$3000** (gebruikt door `$9FC0` slot-walker): forceert **bit13
  (16×16!)** + **bit12 (palet +4)** — elke part wordt 16×16, palet +4.
* **E4=$2000** (gebruikt door `$97F1`, state0A via `$1382`): forceert
  **bit13 → alle parts 16×16**, palet ongewijzigd.
* **E4-bit6 ($0040)** = spiegel-X ( `$A2D5` BVC-pad: x = −16−rx−16 ).
* Fout geïnterpreteerde eerdere renders (per-at-bit13) waren dus
  structureel te klein; 16×16-her-render verbetert n1 van 570 → 699
  exact / 1022 op-mask (1467 px), maar oogcheck blijft **brokken**.

### Twee titel-regsets (bank01)
| | `$801D`-blok | `$8680`-blok (state02) |
|---|---|---|
| OBSEL `$0102` | $61 → OBJ=w$1000 | **$60 → OBJ=w$0000** |
| BG1SC `$0108` | $61 → map w$6000 | $40 → map w$4000 |
| BG2SC `$010A` | $62 (of $44 via $86BC) → w$6200/w$4400 | $44 → map w$4400 |
| BG3SC `$010C` | $40 → map w$4000 | **$50 → map w$5000** |
| BG12NBA `$0110` | $00 → chars w$0000 | $00 → chars w$0000 |
| BG34NBA `$0112` | $01 → BG3 chars w$1000 | **$03 → BG3 chars w$3000** |
| $05B6 (enqueue-doel) | — | **$5000** |

### Titel-loaders (gecorrigeerd)
* `$9463` (state02): id32→w$0000, id33→w$1000, id34→w$2000, id1→w$6000.
* **`$949C`: id24→VRAM w$3000, id25→VRAM w$3400** (niet id36/37 — die
  gaan via `$9560` naar *WRAM* `$7F2000`/`$7F4000`).
* `$94B9`: id23→WRAM `$7F0000` + DMA → **w$4000 (BG1-map, 2048B)**.
* `$9593` (state02): CGRAM r6/r7 ← palet **73** (paletten `$49`).
* `$A002`: r11 ← palet 67.

### Per-frame enqueue `$01D6E5` → `$D6FE`
```
src = $7F:[$05B8] (size $800), dst = VRAM [$05B6]
$05B8 uit tabellen $98D9/$98EB/$98FD (op $05B2): $2000,$2800,$3000…
$2000 = id27-staging ($9560), $4000 = id26.
```
Titel-fase zet `$05B6=$5000` ($86C8) → **$800 → BG3-map w$5000**.

### Overig
* `$8F00`: $7F0C00 → w$4600 $C0B (BG2-map-entry256, id8-tail).
* `$9725`: $7F05C0 → w$42E0 $100B (BG3-map-entry368, id8-tail).
* **Palet-les (rr-herhaling)**: de "4 raadselkleuren" zitten **wél** in
  palet 74/78 met ±1-rounding — `tol≥2` verplicht; exact-tol0 is misleidend.
  Palet 79 bevat de roze wisp-kleur (255,66,181).

## Gegenereerde renders + oogcheck (ALLE mislukt als "bliksem")

| render | bestand | score | oog |
|---|---|---|---|
| 5-config union | `composed/bolt_eye.png` | 940 exact | ruis |
| n1@128,119 | `composed/bolt_n1_eye.png` | 570/968 op-mask | flarden |
| n1 16×16 (E4=$2000) | `composed/bolt_n1_16_eye.png` | 699 exact, 1022 op-mask | brokken |
| id41-blok | `composed/bolt_id41_block.png` | — | tekst |
| id8-patches (rA+rB) | `composed/bolt_id8_eye.png` | 368+406 pal73 | tekst-flarden |
| top-3 stemmen | `composed/bolt_top3_eye.png` | — | flarden |
| AE8A-familie union | `composed/bolt_ae8a_eye.png` | 436 exact | blokken |
| n1+AE8A union | `composed/bolt_union3_eye.png` | 1010 exact | blokken |
| 8140/n1/812C (shift) | `composed/bolt_best_eye.png` | 1030 exact | brokken, wel "bliksem-goud" |
| id23/id27/id36-maps | (alleen scores) | 0–2% | — |

## Uitgesloten (niet opnieuw proberen)

* OBJ-engine-posities op stemmen: $AE8A-familie, $9FC0-slot0/1,
  $A220 ($07BC/$07BE nooit geschreven → inactief), $84DA-anim
  ($2016/17/18 → 1-part 8×8).
* BG1=id40+id41 (tekstblok y80-144), BG1=id32+id1 (verkeerde scene, 2%),
  BG3=id8-patches (tekst), BG3=id27/id23-maps (0%), BG2=id8-tail (1%).
* Per-entry palet-bits (e>>10) als enige route (slechter: 67/1506).
* Rauwe-ROM-tegelzoek (4bpp+2bpp, alle banken): 0 hits = gecomprimeerd.
* Statische exact-kleur-tol0 (rr-les); 'o'-zones-klassificatie.

## ROMDEV-ROUND (2026-12-24): bliksem = OBJ-sprites, reconstructie 99.6%

Ground truth via romdev-emulator (sessie `title-bolt-research`,
herstel-script `/tmp/romdev-feas/rd.py`): frame 1040 gedumpt
(`/tmp/romdev-feas/{vram,cgram,oam,wram}.bin` + `final.png`, diff 0.30
vs `ref.raw`).

### PPU-config live (`background{view:renderState}`)
mode1, brightness15, TM=$17. BG1 map w$8000/chars w$0000/4bpp;
BG2 map w$8800/chars w$0000/4bpp; BG3 map w$A000/chars w$6000/2bpp;
OBJ OBSEL=$60 → small 16×16 / large 32×32, tilebase w$0000, page-gap
$2000; 8 zichtbare sprites.

### De gouden bliksem = 11 OBJ-slots (OAM $7E:0D00-shadow)
| slot | xy | tile | size | bijzonderheid |
|---|---|---|---|---|
| 123 | (93,7) | 32 | 32×32 | |
| 124 | (125,7) | 36 | 32×32 | |
| 125 | (93,39) | 40 | 32×32 | |
| 119 | (125,39) | 6 | 16×16 | |
| 120 | (141,39) | 8 | 16×16 | |
| 121 | (125,55) | 10 | 16×16 | |
| 126 | (101,71) | 44 | 32×32 | |
| 127 | (109,103) | 12 | 16×16 | |
| 117/118/122 | (125/109/93, **247**) | 4/2/14 | 16×16 | **Y-wrap: top = 247−256 = −9** → bedekt y0-6 |

* Allemaal palet 2 → CGRAM **160+v**, pri 2, geen flips.
* **Tegel-indexregel: `tile = t + (rij//8)*16 + (kolom//8)`** — de
  tegel-rij-stride is **16** (niet de sprite-breedte!); zo komen de
  kwadranten op de juiste plek (98.8% match).
* Bliksem-render matcht ref: **3481/3525 = 98.8% tol3** + oogcheck
  identiek (`bolt_check2.png`).
* OAM-bytevolgorde in dumps/tool = **[X][Y][tile][attr]** (niet de
  hardware-volgorde; bevestigd doordat tool-waarden exact renderen).

### Volledige scherm-reconstructie = 99.6%
`ref(x,y) = BG(x, y+1)` — **alle BG's moeten 1 px omhoog** (dy=+1);
sprites zónder verschuiving. Verder: tile-mask **10 bit** (`e&0x3FF`),
pal = bits10-12 (4bpp) resp. bits10-11×8 (2bpp), backdrop = CGRAM[0].
Compositie BG3→BG2→BG1→OBJ: **57100/57344 = 99.6% tol3**, restfouten
BG3=161, OBJ=44, BG1=39, **GEEN=0**. Deliverables:
`extracted/assets/composed/title_screen_v4.png` + `title_screen_v4_check.png`
(ref | mine, oogcheck geslaagd: bliksem, wisps, logo, teksten identiek).

### Provenance: OAM-writer = `$00:A283` (live breakpoint)
* Breakpoint `write $7E0EDC` (shadow-slot119) → **PC=$A31D**,
  X=$1DC (119×4), Y=$97F0 (entry in `$0A:97xx`), DB=$0A, P=$80.
  Writer-instructie = `STA $0D00,X` op **file 0x231D → bank $00**
  (code in bank $00, data in bank $0A — db≠pbr!).
* Routine `$00:A283` (file 0x2283): A = lijst-pointer; bits14-15 kiezen
  DB ∈ {$08,$09,$0A,$0B}; Y=A&$0FFF; head = $xx:8000+Y; entries = 6-byte
  records, term **$7FFF**; per entry: `y=$00+scrollY`, `x=$02+scrollX`,
  `attr=($04 & $CFFF) ^ (E4&$78FF) + ((E4&$0700)|E6)` (exact de bekende
  $A283-E4-formule); offscreen → park-write `$E0E0`; grootte via
  `$A37F,X`-hi-tabel. Schrijft shadow **$0D00+slot×4** (Y, X, attr),
  hi-tabel vanaf $0E00. DMA → PPU-OAM.
* Tile-herkomst (ROM→VRAM): **OPGELOST** — zie sectie "Tegelbron via
  DMA-trace" hieronder (id32, file 0x164397).

## Tegelbron via DMA-trace (2026-12-24): OPGELOST = id32 LZ-g16

**Bewijs: `dec_lz(id32)` == `vram[0:0x2000]` byte-voor-byte
(256/256 tegels), incl. bliksem-t6 ($00C0) en t0.**

* **BRON**: id32-entry in id-tabel file 0x178000+32·3 = `2C C3 97` →
  **$2C:C397 → file 0x164397**, hdr `[01][00 20]` = subtype1
  (LZ-g16), size **$2000 = 8192 B**.
* **ROUTINE**: `$01:946D`: `LDA #$0020 / JSL $99AE / LDY #$0000 /
  JSL $9897`. $99AE zet dst-staging **$7F0000** ($E4/$E6); $99C1
  leest id-tabel ($2F:$8000+id×3 = [src16][bank], `pea $2F00/plb`);
  $95F8-sub1 ($963F) decodeert LZ-g16 naar $7F0000; $9897 zet
  src=$7F:0000 → **$98A6**: `sty $2116` (Y=dst), `stx $4305`
  (X=size), $420B=1 → DMA naar **VRAM w$0000** (byte $0000-$1FFF).
* **DECODER-FIX** (`tools/extract_sprites.py` dec_lz): copy-afstand
  = **off+1** (`pos = len(out)-(off+1)`, bewegende copy-ptr), niet
  `off`. Zonder fix: 0% match; met fix: **256/256**. id40/id84 etc.
  blijven laag = niet de tegelbron.
* **$98A6-callers** (ROM-scan `22 A6 98 00`,8 stuks): dst=$0060
  size=$1000 met id84 (file 0x471A-blok), dst=$0020/$0030 met
  id82/83, dst=$007C met id85 — id84/82/83/85-decodes matchen
  VRAM NIET (id84-dekking $00C0+ wordt door id32 al gedekt).
* **Methodologie-kennis (valkuilen)**:
  - conditions op PPU-regs ($2116/$2117) en $4305/$4306 **werken
    niet** (churn-filter of DMA-engine-afhandeling); WRAM-conds
    ($7E00xx) wél.
  - `watch on:'range'` logt alleen value-**changes**; last-write-
    per-frame breakpoint verbergt mainline-uploads (NMI-flush
    $87D5/$89EF is altijd laatst).
  - $2116-setup met dst=$xx00 is churn-onzichtbaar (init=$00).
  - Titel-load-timing ~frame 250-300 (niet-deterministisch).
  - `watch on:'dma'` = Genesis-only; `outputPath` werkt niet voor
    range-watches; `limit` max 4000.

## Open leads (volgende stap)

1. ~~Tegel-herkomst bliksem~~ **AFGEROND** (id32, zie boven). Rest:
   integratie v4-render in repo kan nu ook ROM→VRAM-only.
2. **V4-pipeline ROM→image**: BG-dump-route (romdev) vastleggen als
   herhaalbaar script; of static-renderer updaten met dy=+1/10-bit/
   OBJ-regels zodat v4 zonder emulator reproduceerbaar is.
3. **Battle-screen** — dezelfde techniek (renderState + dumps +
   attributie) toepassen.
4. Eerdere engine-vragen ($8140-familie, E4-per-engine, $9FB0) zijn
   minder dringend nu de bliksem via OAM is opgelost; alleen bewaren
   als aanvulling op de slot-walker-theorie.

## Ref-layout (256×224, `ref.raw`)

* Groen (0,82,49); letters y32-56; logo+THE FIGHTING EDITION y118-138;
  press-start y170-190; copyright y195-220.
* Bliksem: x≈95-150, y≈0-130, kleuren = palet74/78 (v9,v13,v14,v15…
  met ±1-rounding); wisps-roze = palet79.
* Masker voor scores: y0-116 × x88-160, tol12 vs palet74 = 4003 px.
