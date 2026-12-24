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

## Open leads (volgende stap)

1. **$8140-familie @141,23 met palet-shift = 1812/2523 (72%)** — hoogste
   enige score; parts lijken visueel op bliksem-zigzag maar staan verkeerd.
   Wie schrijft `$1302=$2050` (A=$8140)? Nog niet gevonden — traceer
   `$9F56/$9F5A/$9F5E`-tabellen (slot1, `$0592`-geïndexeerd) en
   `$9FB0`-tabel (slots2+) volledig uit, inclusief `$0522`-offset.
2. **E4-per-engine uitzoeken**: `$AD56`/`$AF5B`/`$AEC1` (AE8A-familie),
   `$A220` ($E4=$0300 → palet+3?), `$84DA` — elk engine-call heeft een
   eigen E4 die (16×16/palet/spiegel) forceert; verkeerde E4 = verkeerde
   vorm, zoals nu bewezen.
3. **Slot-tabel `$9FB0`** (lists $2043/42/44/45 → $810C/8108/8110/8114)
   met `$0522`-y-offset renderen met E4=$3000 (16×16+palet4).
4. Fase-bepaling: welke `$0520`/`$05B0`/`$05B2`-fase is `ref.raw`? (Bepaalt
   $05B8-bron en of $8F00/$9725-patches al gedraaid zijn.)
5. De bliksem-dekt **y0-130**, patches/engines dekken vooral y64+ — de
   top (y0-64) is nog onverklaard.

## Ref-layout (256×224, `ref.raw`)

* Groen (0,82,49); letters y32-56; logo+THE FIGHTING EDITION y118-138;
  press-start y170-190; copyright y195-220.
* Bliksem: x≈95-150, y≈0-130, kleuren = palet74/78 (v9,v13,v14,v15…
  met ±1-rounding); wisps-roze = palet79.
* Masker voor scores: y0-116 × x88-160, tol12 vs palet74 = 4003 px.
