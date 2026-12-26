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
python3 tools/rom_sprite_patch.py png <png> --pal 5     # eigen reskin-art -> 4bpp -> ROM (1 kopie)
# de echte reskin: alle vindplaatsen van elke tegel, bank + streams in één ROM
python3 tools/rom_sprite_patch.py bundel <png> --pal 4 --max 512 --dump 1,2,3,4,5
python3 tools/rom_sprite_patch.py toon --pal 5          # originele vs patched tegels als PNG
# mis-uitgelijnde ruwe bankkopieën meenemen (geen recompressie, dus geen lengterisico):
python3 tools/rom_sprite_patch.py bundel <png> --pal 4 --max 512 --dump 1,2,3,4,5 --roer
# alleen als je zeker weet dat de blob kaartdata is: --elke-offset (afval-route)
python3 tools/rom_sprite_patch.py stream <png> --pal both --max 16 --dump 1,2,3,4,5
python3 tools/rom_sprite_patch.py stream <png> --blob 8 --max 126   # hele blob als art-raster
python3 tools/lz02.py zelftest              # round-trip over alle 65 subtype-2 (RLE) blobs
python3 tools/lz02.py pas 148               # lengte-hoofdruim van één RLE-blob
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

Breedste variant (meerdere frames en blobs, gemeten):

```bash
python3 tools/rom_sprite_patch.py stream extracted/assets/battle/hk_ready/cat_special_1_ready.png \
    --pal both --max 16 --dump 1,2,3,4,5 --elke-offset
```

* 210 tegelindexen, **412 verschillende 32-byte-contenten** over 5 frame-dumps
* 201 tegels in de ruwe bank, **15 contenten niet in de bank**, daarvan 13 in een
  `$03`-blob gelokaliseerd en 1 in een RLE-blob (zie hieronder)

**Intrekking.** De 12-tegel-patch die hier eerst stond (blob 8 + 15 + 37, 7088 B) is
**ongeldig als sprite-patch** en is teruggedraaid. Structuurmeting per blob —
fractie van de 32-blokken die een échte VRAM-tegel is. Alleen dan is de blob een
tegel-array:

| blob | subtype | output | 32-blokken die VRAM-tegel zijn | dichtheid | oordeel |
|---|---|---|---|---|---|
| 8 | 1 (LZ) | 4096 B | 126 / 126 | **100 %** | tegel-array, VRAM-tegels 384..511 grotendeels opeenvolgend ✓ |
| 37 | 1 | 4096 B | 1 / 127 | 1 % | géén array — alleen toevalsbotsingen ✗ |
| 15 | 1 | 4096 B | 0 / 126 | 0 % | géén array ✗ |
| 47 | 1 | 2048 B | 0 / 63 | 0 % | kaart/lijst (78 % woordherhaling) ✗ |
| 0 | 1 | 2048 B | 0 / 64 | 0 % | kaart/lijst (67 % woordherhaling) ✗ |
| 148 | 2 (RLE) | 4096 B | 128 / 128 | **100 %** | tegel-array, OBJ-tegels 512..639 ✓ |
| 16 | 2 (RLE) | 2048 B | 48 / 64 | 75 % | tegel-array, VRAM-tegels 135..191 ✓ |
| 38 | 2 (RLE) | 16384 B | 0 / 512 | 0 % | tilemap, 84 % woordherhaling ✗ |
| 39, 49 | 2 | 8192 / 2048 B | 97 / 24 (allemaal dezelfde tegel 1684) | laag | palet/lijst ✗ |

De `--elke-offset`-route schreef in blob 15 en 37 op mis-uitgelijnde offsets in
niet-tegeldata: daar overschrijf je tegelNUMMERS of lijstdata, geen sprite-art. De
tool weigert dat nu standaard via `TEGELMIN = 0.4` (`tools/rom_sprite_patch.py`), en
print een waarschuwing als iemand het forceert. Veilige eindstand, gemeten:

* **8 tegels** vervangen, uitsluitend in blob 8 (dichtheid 100 %), container 2830 B
  **behouden** (marge 7 B), 2752 bytes veranderd, `alles_binnen_toegestane_regio True`,
  sha256 erbuiten **identiek** aan de bron (`552a46fa7274c29f…`)
* budget-bewaker greep in, geprint: `teruggenomen: tegel 112 uit blob 47 (637 B nodig
  vs 623 B budget)`

## RLE-route: `tools/lz02.py` (subtype 2)

De overige contenten zaten in subtype-2-blobs, dus daar is een tweede round-trip voor
gebouwd. Formaat: woord-georiënteerd, besturingsbyte `[mode:2 | n:6]` met vier modes —
`%00` = n+1 literale woorden, `%01` = woord ×(n+2), `%10` = oplopende reeks, `%11` =
aflopende reeks; één `odd`-byte vooraan de payload als `size` oneven is (die komt
ónderaan de output); het laatste token mag doorschieten want de decoder truncteert.

`python3 tools/lz02.py zelftest` — gemeten, 1,15 s over alle 65 subtype-2-blobs:

| | resultaat |
|---|---|
| exact teruggelezen | **65 / 65** in dezelfde containerlengte |
| niet-byte-exact | 0 |
| te lang | 0 |
| vrije marge | **13 B totaal**, gem. 0,2 B, mediaan **0 B** |
| dekking | 175.104 B output in 34.433 B payload (5,09 B/B) |

Conclusie, en die is negatief: de RLE-route **verbreedt de reskin niet**. De RLE-blobs
zitten tot op de byte vol (mediaan 0 B marge), en de twee echte tegelarrays zijn
te krap voor onze art — blob 148 (4096 B output in slechts 1224 B container) liet
**1 tegel** toe voordat de bewaker 31 toewijzingen terugnam, en blob 38 (de tilemap
met de enige RLE-botsing van de vechters) paste niet: `2512 B nodig vs 2482 B budget`.
Voor eigen art is de LZ-route (blob 8, 0,69 B/B) de enige bruikbare; de RLE-route is
wel de reden dat ik die blobs nu als niet-sprite kan aanwijzen.

Restpunt, en mijn eerdere bewering was **onjuist**: ik schreef dat er 6 contenten "in
kaartdata" stonden en **1 in het geheel niet** gevonden kon worden. Ná meten is **geen
enkele** content onvindbaar — alle 15 zijn gelokaliseerd. De oorzaak van declaim was een
fout in mijn eigen Zoeker: `locate()` liet uitsluitend 32-uitgelijnde banktreffers toe, dus
kopieen op een mis-uitgelijnde offset telden als "niet gevonden". Gemeten verdeling:

| contenten | vindplaats |
|---|---|
| 7 | ruwe tegelbank, **mis-uitgelijnd** (`0x847D2` voor tegel 6 én 295, `0x8242E`, `0x80CD5`, `0x88AA1`, `0x8D7AF`, `0xBE372`) |
| 6 | `$03`-blob 8, **32-uitgelijnd** (tegel 384–387, 400–401, offsets `0x0000`–`0x0220`) |
| 2 | in bèide: blob 8 uitgelijnd (`0x0240`) én een mis-uitgelijnde bankkopie op `0xBE372` (tegel 402/403) |

Bijkomend: diezelfde tegels hebben óók mis-uitgelijnde treffers in gecomprimeerde blobs
(blob 15/47/0, en tegel 251 in tilemap-blob 38). Dáár is de dichtheidsbewaker voor.

Dat is belangrijk omdat schrijven op een mis-uitgelijnde offset in de **ruwe** bank
geen recompressie vergt: geen container, dus geen lengte-risico. Alleen bij een mis-
uitgelijnde treffer ín een gecomprimeerde blob (blob 15/37/38/47/0) is het riskant, en
daarvoor is `TEGELMIN`/`tegeldichtheid()` de bewaker.


### Correctie op eerdere tellingen: OBJ-roosters

Eerder stond hier "22 tegels in de bank, 2 in streams". Dat was een **fout in mijn
eigen teller**: `used_tiles()` voegde alleen het basis-tegelnummer van een sprite
toe, niet het hele `n x n`-rooster (stride 16) dat `render()` wél gebruikt. Een
16-px-sprite beslaat 4 tegels, een 32-px-sprite 16. Gecorrigeerd en hermeet:

| teller | voor de fix | na de fix |
|---|---|---|
| tiles in use, dump1 | 28 | **184** |
| via de ruwe bank | 22 | **157** |
| via `$03`-streams | 2 | **8** |
| contenten buiten de bank (5 frames) | — | **15** |

Gevolg voor de andere opdrachten: `wissel` patcht nu 81 tegels (2256 B) in plaats
van 11, en `png` 5 tegels (160 B) in plaats van 6.

## De echte fix: één bundel-patch (`bundel`-opdracht)

**Canonieke artifact is nu `rom/mmpr-fighting-edition-usa-bundel.sfc`** — `-reskin` en
`-stream` blijven bestaan als kleine, gerichte demonstraties van beide routes.

`png` en `stream` samen hebben nooit een bespeelbare reskin opgeleverd: `png` schreef
bank-tegels naar `-reskin.sfc` en `stream` stream-tegels naar `-stream.sfc`, zodat in géén
enkele ROM beide soorten zaten. Meten bracht bovendien twee onjuiste aannames aan het licht:

1. **De tegelbank is niet 1-op-1 geïndexeerd met VRAM.** Van de 210 tegelindexen die de
   vechters (palette 4/5) gebruiken, staat de content in **geen enkel** geval op `t*32`
   in de bank; de vindplaatsen zitten op offsets die per frame met wisselende stapjes
   (`3972`, `832`, `1600`, `3136`, `960`, `-188` …) verschuiven. De bank wordt dus
   chunk-gewijs en per animatiefaseanders in VRAM geladen.
2. **Daarom had één tegel tot 26 bank-kopieen** (353 contenten hebben er 1, 46 hebben er
   2–5, 5 hebben er >5). Wie slechts één kopie vervangt, ziet zijn art in frame 1 en het
   origineel in frame 3 — precies wat de `-reskin`-patch vertoonde (0 gewijzigde tegels in
   dump3, dump4 en dump5).

`cmd_bundel` schrijft daarom **alle vindplaatsen** van een content: elke 32-uitgelijnde
bankkopie, plus de blob 8-tegels via recompressie op behouden containerlengte.

```bash
# canonieke reskin: recolor van de rechtervechter (palette 5 heeft wit én rood)
python3 tools/rom_sprite_patch.py bundel extracted/assets/battle/hk_ready/cat_fighter_128x144_ready.png \
    --pal 5 --max 512 --dump 1,2,3,4,5
python3 tools/rom_patch_ips.py maak && python3 tools/rom_patch_ips.py zelftest
# linkervechter: --pal 4 (let op: die palette heeft géén rood) ; beide vechters: --pal both
# op schermpositie in plaats van recolor: --mapping positie [--canvas 128x144|bbox]
# oude indexkaart (ruitjes, alleen voor vergelijkend werk): --mapping index
# geen mis-uitgelijnde bankkopieen: --stevig
```

Twee aanvullende metingen bepaalden de uiteindelijke vorm van deze opdracht:

3. **Het palette scheidt de vechters.** Per frame geteld: palette 4 tekent de linkervechter
   (dump1 x 14..106), palette 5 de rechtse (x 82..201). `--pal 4` is dus "onze figuur",
   en de tegenstander blijft byte voor byte origineel — gemeten 0 contenten die door beide
   palettes worden getekend in deze frames.
4. **Art moet op schermpositie toegewezen, niet op tegelindex.** `cmd_png` wees tegel *n*
   van de bron-PNG toe aan de n-de content; het resultaat was een ruitjespatroon in de
   kleuren van de kat (te zien in de -stream-rij van `rom_ppu_bewijs.png`). `sprite_posities()`
   bepaalt daarom per content waar het OBJ-slot dat die tegel tekent op scherm staat
   (`x+tx*8, y+ty*8`), normaliseert dat op de omvang van de figuur (gemeten 117×96 px in
   dump1) en monsterde daar de bron-PNG.

De **canonieke build** is `--pal 5 --mapping recolor` (recolor en `--roer` zijn inmiddels de
standaard van de opdracht). gemeten:

| | waarde |
|---|---|
| contenten van de rechtervechter (5 frames) | 213 geplaatst, 0 geblokkeerd als door-shared art |
| weggeschreven | **213 contenten** over **293 regio's** (292 bank-kopieen + 1 blob-payload) |
| kopieen per content | 173×1, 29×2–5, 3×>5 (chunk-lading per animatiefase) |
| blob 8 | container 2830 B **behouden**, marge 28 B, geen enkele toewijzing teruggenomen |
| bytes veranderd | **7 780** van 1 572 864 (patch: 10 144 B, 79 records) |
| groter geworden | nee (`grootte_identiek True`, blob-tabel intact) |
| code `0x000000-0x07FFFF` | **ongewijzigd** |
| PPU-verificatie 5 frames | **0 pixels buiten de voorspelde OBJ-vakken** |
| sha256 bundel | `adecdc7af9432257183e31214c778f4a20d8d4929ca801a8af594493c7d08b9b` |
| sha256 bron-ROM | `1b85c0690aa156a255c7f79e133e453345452698fa98abf8df744c262d0cf865` |

Met `--pal both` (beide vechters) werd 412 contenten over 540 regio's, 18 374 bytes.
Met `--pal 4` (linkervechter) 205 contenten, 258 regio's, 10 558 bytes — maar let op:
**palette 4 bevat geen rood** (dichtstbijzijnde is paars `#5A2073`), dus een rode strik kan
daar niet in; palette 5 heeft wél `#FFFFFF` én `#830831`. vandaar `--pal 5` als canoniek.

`--roer` opent bovendien de mis-uitgelijnde bankkopieen (geen recompressie, dus geen
lengterisico), maar raakt dan offsets die ook door niet-sprite-data gebruikt kunnen worden;
standaard uit, en de 2 resterende contenten zijn vlakke gedeelde tegels. Gemeten met
`--roer`: 550 regio's (549 bank-kopieen), 18 489 bytes — getest, maar niet de canonieke ROM.

**Reproduceerbaarheid.** Eerdere builds van dezelfde opdracht gaven verschillende bytes
(18 306 vs 18 316) omdat `sorted(set(...), key=lambda tp: tp[0])` gelijke tegelindexen
oploste op **set-volgorde**, en die hangt aan `PYTHONHASHSEED`. De tie-break is nu de
volledige content. Gemeten na de fix: `PYTHONHASHSEED=0/1/7` levert **identieke** sha256
op (`4ebb10e98f05a824…`, telkens 10 558 bytes).

## Headless verificatie zonder emulator

In deze sandbox is **geen SNES-emulator beschikbaar**: geen `snes9x`/`bsnes`/`mame`
binary, `pysnes` e.d. bestaan niet op pypi, en het npm-paket `emulators` (8.5.3)
bundelt alleen DOSBox — de RetroArch-cores komen uit een CDN dat hier
buiten de toegestane hosts valt. De emulator-snapshot is daarmee **niet** gedraaid;
zie `tools/rom_controlelijst.py` voor het manifest waarmee een run elders
vergelijkbaar wordt.

In plaats daarvan bewijst `tools/rom_ppu_snapshot.py` de wijziging via de
**data-route van het spel zelf** (ROM → `$03`-decode / tegelbank → VRAM →
OBJ-composiet, met dezelfde decoders die in de extractie gebruikt worden). De toets is
verscherpt: niet één omhullende bbox, maar **de rechthoek van elk OBJ-slot dat een
gewijzigde tegel referenciert** (`obj_vakken()`), want één box is een te zwakke eis.

Volledige matrix — `python3 tools/rom_ppu_snapshot.py --dump dump,dump2,dump3,dump4,dump5`,
15 metingen, gemeten aan de huidige ROMs:

| frame | `-stream` | `-reskin` | `-bundel` |
|---|---|---|---|
| dump1 | 8 t / 996 px / **0** erbuiten (5 vakken) | 4 t / 204 px / **0** (2) | **82 t / 3259 px / 0** (16) |
| dump2 | 8 t / 970 px / **0** (5) | 4 t / 204 px / **0** (2) | **82 t / 2865 px / 0** (14) |
| dump3 | 8 t / 711 px / **0** (4) | 0 t / 0 px / **0** (0) | **93 t / 3603 px / 0** (17) |
| dump4 | 8 t / 703 px / **0** (4) | 0 t / 0 px / **0** (0) | **89 t / 3617 px / 0** (17) |
| dump5 | 8 t / 975 px / **0** (4) | 0 t / 0 px / **0** (0) | **93 t / 3563 px / 0** (18) |

(t = tegels gewijzigd, px = OBJ-pixels anders, derde getal = pixels buiten de voorspelde
OBJ-vakken.) Beeld: `extracted/assets/battle/rom_ppu_bewijs.png` — groen is het voorspelde
OBJ-slot, geel de omhullende bbox.

Drie conclusies. Eén: in élk frame is `buiten_de_voorspelde_obj_vakken` **0**, dus de patch
raakt geen enkele pixel buiten de sprite-slots die hij zelf wijzigt — ook de achtergrond en
de HUD zijn in deze vijf frames ongemak. Twee: de `-reskin`-rijen van 0 zijn géén
"regime"-verveling maar het bewijs dat één kopie per tegel niet genoeg is (zie hierboven).
Drie: `-bundel` is de enige ROM die in álle vijf de frames anders uitziet (57–87 tegels
per frame) én de enige die de tegenstander onaangeroerd laat (`--pal 4`).

### Positiewijziging faalt over poses — recolor is daarom de canonieke kaart

> **Correctie (2026-12-21):** deze conclusie was te sterk. De oorzaak van de ruis was een
> bug in de kaart, niet het idee: `flipH`/`flipV` werden door `_boxes()` weggegooid. Zie
> "Kat in de originele stijl" hieronder. Recolor blijft de canonieke build, maar om een
> échte kattenvorm is deze bevinding de ingang.

Een sheet van 128×144 px (16×18 tegels, 1:1 met de figuur) op schermpositie gemapt gaf in
dump1 een witte massa met zwarte vlekken, geen kat. Twee oorzaken, beide gemeten:

* **transparantie.** SNES-OBJ-palette-entry 0 is leeg; `read_png` gooit alpha weg, dus de
  zwarte achtergrond van de sheet werd de donkerste palette-kleur (entry 1) → ondoorzichtige
  blokken. `_art_raster` leest nu RGBA via PIL en zet lege bronpixels op index 0.
* **pose-ambiguiteit.** Eén tegelcontent is in *álle* animatiefazen dezelfde 32 bytes, maar
  zit in de ene pose op een knie en in de andere op een schouder (de getekende omvang van
  palette 5 wisselt: 120×80 px in dump1, 69×103 in dump5). Er bestaat dus géén enkele
  "juiste positie" voor die content — gemiddelde coördinaten geven in élke pose een fout.

De kaart die wél pose-onafhankelijk is, is **recolor**: de indexstructuur van elke tegel
blijft het origineel (dus silhouet en maskering kloppen exact), en de 16 palette-
kleuren gaan door een vacht-transformatie `vacht_lut()` — helder → witte vacht, roodachtig
→ accenten, donker → konturen. Gemeten LUT voor palette 5:
`[0, 2, 2, 7, 7, 7, 7, 7, 15, 8, 8, 2, 2, 2, 2, 15]`, dus wit (15), kramoison (7) en
licht lavendel (8). Bijproduct: de LZ-output van blob 8 wordt *kleiner* (marge 28 B in
plaats van 5 B, geen enkele tegel wordt teruggenomen) en er veranderen 7 780 bytes in plaats
van 10 558. `--mapping positie` en `--mapping index` blijven bestaan voor vergelijkend werk.

**Beperking om eerlijk te benoemen.** Tegels vervangen verandert de *inhoud* van het
tegelrooster, niet de *vorm*: welke 8×8-blokken waar staan, hoe groot een OBJ-slot is en
welke flips gelden, staat in de OBJ-attributenlijst. Het resultaat is dus de kleuren en
lokale kenmerken van de kat, gemapt op het silhouet van de bestaande vechter. Een kat met
een eigen postuur vraagt om die attributenlijst te herschrijven — dat is méér dan
"sprites vervangen" en staat hier daarom expliciet als grens.

Belangrijke nuance die het-meet ook laat zien: de stream-tegels van `-stream`
(`0x0180`-`0x0183`, `0x0190`-`0x0193`) worden in dit frame door **24** OBJ-slots
gedeeld — de laagste rij tegels van de linkervechter (palette 4, `y=169/170`) en
een 32-px-sprite op `x=160 y=224` met palette 1 die **buiten dit beeld** valt.
Tegels zijn gedeeld, dat is hoe de PPU werkt. Dit is het soort bij-effect dat
alleen door een emulatorrun over meerdere frames uitgesloten wordt, en staat hier
expliciet als open punt.

## "Maak er een kat van, maar dan in de originele stijl"

### De stijlbron eerst gemeten, niet geraden
Palette 5 van deze vechter is géén felrood: `#FFFFFF` (wit), `#DED5DE` (lavendelgrijs),
`#949494` (grijs), `#830831` (karmozijn), `#080808` (kontuur). Een kat die "bij de stijl
hoort", moet uit precies die kleuren bestaan. De sheet wordt daarom *naar* de palette van het
spel gekwantiseerd (dichtste van de 16 echte CGRAM-kleuren), niet omgekeerd:
`extracted/assets/battle/hk_ready/cat_fit_96x96_ready.png` — witte vacht, karmozijnen
strepen en strik, zwarte kontuur; opgebouwd uit de twee originiele figuren als
stijlreferentie (`kit_figuur_pal5_dump1.png`, `kit_figuur_pal5_dump4.png`).

### Kan die vorm überhaupt over de poses heen?
Over de vijf dumps: **211 verschillende tegelcontenten**, waarvan er maar **41 (19 %)** in
één frame voorkomen — pose-voor-pose art is dus voor 81 % onmoontlik. Wat wél meetbaar is, is
de plaats *binnen de eigen figuur*: van die 170 gedeelde contenten zit **88 % binnen 8 px**
(mediaan 4 px, 96 % binnen 16 px) op dezelfde plek in de boundingbox van de vechter. Eén
sheet, uniform geschaald en per frame gecentreerd, is dus de juiste kaart:

```
tools/rom_sprite_patch.py bundel extracted/assets/battle/hk_ready/cat_fit_96x96_ready.png \
    --pal 5 --max 512 --dump 1,2,3,4,5 --mapping positie --canvas fit
```

Uitvullen op een vaste canvas (`--canvas 128x144`) moet níét: de hurkende pose is 120×80 px,
de staande 69×96, en uitrekken kneedde de kat plat.

### De bug die hieruit bleek: de PPU-omkering ging verloren
`_boxes()` gaf alleen `(x, y, maat, tegel, palette)` terug, maar de OBJ-slots dragen
`flipH`/`flipV` (zie `sprites.json`). De PPU tekent zo'n doos gespiegeld: de opgeslagen
tegelbytes zijn het spiegelbeeld van wat op scherm staat. Zonder die bits landt elke tegel van
een gespiegelde doos aan de verkeerde kant van de figuur — vandaar de ruis, en vandaar dat
"positie-mapping faalt" hierboven als doodlopend genoteerd stond. Gerepareerd:
`_boxes(dd, pals, flips=True)`, `contenten()` loopt de *display*-volgorde en rekent die terug
naar de opslagindex, en `maak_fit()` monsteret gespiegd zodat de omkering de prent rechtzet.
De fix raakt ook de uitsluiting van tegels die door een andere figuur gebruikt worden.

### Stand van zaken (eerlijk)
De fit-mapping bouwt en houdt alle harde eisen: 207 contenten,
`code_buiten_wijziging_identiek True`, `buiten_de_voorspelde_obj_vakken 0` in álle vijf de
frames, en het blob-budget van 2830 B (7 tegels teruggenomen). De *vorm* is nog niet zuiver:
de sheet is vierkant (96×96) terwijl de figuren 120×80 en 69×96 meten, en schaduw- en
effectboxen delen palette 5 met de vechter. De canonieke build blijft daarom de recolor —
`rom/mmpr-fighting-edition-usa-bundel.sfc` reproduceert byte-exact
(`adecdc7af9432257…`) uit de kale recept, ook ná deze code-wijzigingen.

Volgende stap, indien gewenst: per-figuur-bbox in plaats van een vierkant canvas, en de
schaduw-/effectboxen expliciet buiten de mapping houden.

## Speelbare kit: `tools/rom_patch_ips.py`

De ROM zelf is niet deelbaar (`rom/` staat in `.gitignore`), de **patch** wel. `maak`
schrijft voor elke gebouwde ROM een IPS-bestand naar `patches/` plus een manifest met de
sha256 van basis en doel:

```bash
python3 tools/rom_patch_ips.py zelftest          # 50 testgevallen + 4 echte ROMs
python3 tools/rom_patch_ips.py maak              # patches/*.ips + patches/manifest.json
python3 tools/rom_patch_ips.py lijst
python3 tools/rom_patch_ips.py pas  <basis.sfc> patches/mmpr-fighting-edition-usa-bundel.ips uit.sfc
python3 tools/rom_patch_ips.py controleer <basis.sfc> <patch.ips> <doel.sfc>
```

Gemeten (`patches/manifest.json`, sha256 van de basis `1b85c069…`):

| patch | records | IPS-grootte | gewijzigde bytes | patch + basis == doel |
|---|---|---|---|---|
| `bundel` (canoniek, recolor pal 5) | 79 | 10 547 B | 10 144 | **JA** (`adecdc7a…`) |
| `stream` (8 blob-tegels) | 1 | 2 842 B | 2 829 | **JA** (`92971747…`) |
| `wissel` (rompen ruilen) | 19 | 2 679 B | 2 576 | **JA** (`58c33c07…`) |
| `reskin` (4 tegels, pal 5) | 2 | 178 B | 160 | **JA** (`f6aa5bbb…`) |

Bewijsvoering, geen vertrouwen: `controleer` past de patch toe op een **verse kopie** van de
basis-ROM en vergelijkt sha256 met de ROM waarop de PPU-verificatie draaide. De `zelftest`
dekt lege patchen, eerste/laatste byte, een record van exact 0xFFFF, gaten tot en voorbij
16 B, groei voorbij het einde, en foreign RLE-records (adres 0xFFFFFF loopt door op het
einde van het vorige record) — 50/50 byte-exact.

### Meekleurende inputs: het verificatiekit staat in git

`extracted/*` is genegeerd (het is bulkuitvoer van de extractie), maar zonder de
**framedumps** en de **bronsheet** is geen enkel recept hier draibaar. Daarom zijn de
benodigde bestanden expliciet getrackt (27 bestanden, 908 KB, `git add -f`):

* `extracted/assets/battle/dump{,2,3,4,5}/{vram.bin,cgram.bin,sprites.json,frame.png}` —
  de vijf PPU-states waarop `rom_ppu_snapshot.py` de 15 metingen doet (`load_dump` heeft
  precies deze vier bestanden nodig);
* `extracted/assets/battle/hk_ready/cat_fighter_128x144_ready.png` — de bronsheet
  (128×144 = 16×18 tegels, RGBA) waarmee de bundel is gebouwd.

Controle na een verse checkout: `python3 tools/rom_ppu_snapshot.py --dump dump,dump2,dump3,
dump4,dump5` moet 15 metingen opleveren met `buiten_de_voorspelde_obj_vakken = 0`.

### Toepassen in snes9x / bsnes

```bash
# 1. patchen (of via de frontend: "Apply IPS patch")
python3 tools/rom_patch_ips.py pas mmpr-fighting-edition-usa.sfc \
        patches/mmpr-fighting-edition-usa-bundel.ips HelloKitty.sfc
# 2. HelloKitty.sfc laden in snes9x-rr / bsnes / RetroArch(snes9x-core)
# 3. screenshots: één van de originele ROM, één van HelloKitty.sfc, in dezelfden pose
#    (makkelijkst: savestate, of op een vast input-patroon)
python3 tools/emulator_verifieer.py scherm base.png patch.png
python3 tools/emulator_verifieer.py verwacht      # de 16-18 OBJ-vakken per frame
```

Waarop te letten bij het spelen: de rechtervechter draagt witte vacht met kramoison
accenten in élke pose en in alle frames; de linkervechter, de HUD, de schaduwen en het
terrein moeten er ongewijzigd uitzien; geen flikkering of rek in tussenframes; de specials
(blob 8, runtime-gedecodeerd) moeten meekleuren — dat zijn de acht tegels die niet in de
bank staan en alleen via de container van 2830 B bereikbaar zijn.

## Afnametest voor een echte emulator: `tools/emulator_verifieer.py`

Een emulator heb ik hier niet (zie hierboven), maar de afname-test wel gebouwd en
getest. principe: ik vergelijk géén kleuren (mijn render is de OBJ-laag, een
emulatorframe bevat ook BG en HUD) maar alleen de **verandering**:

> elk pixel dat tussen `base.png` en `patch.png` verandert, moet binnen de
> voorspelde bbox van de aangepaste sprite-tegels vallen.

```bash
python3 tools/emulator_verifieer.py verwacht            # voorspelde bbox'en
python3 tools/emulator_verifieer.py scherm base.png patch.png
python3 tools/emulator_verifieer.py zelftest            # toets is niet-stub
```

Gemeten met `zelftest`: een opzettelijk ingebrachte wijziging op `(200,40)` —
buiten de voorspelde bbox `[36,169,99,185]` — wordt gerapporteerd als
`BUITEEN de voorspelling: 1`, `8x8-vakjes erbuiten: ['tegel 25,5']` en het oordeel
`AFGEKEURD`; twee identieke frames geven `0` pixels verschil en `OK`. De PNG-lezer
is byte-gelijk aan PIL op twee PIL-geschreven bestanden (adaptieve filters) en een
2x opgeschaald frame (512x448) wordt correct teruggebracht naar 256x224.

Bijkomende correcties die dit werk nodig maakte: `MAX_LEN` is **34** niet 37
(5 bits voor `len-3`; de `3..37`-omschrijving in `tools/extract_sprites.py` is onjuist),
en de LoROM-formule is `(bank-0x80)*0x8000 + (addr-0x8000)`.
