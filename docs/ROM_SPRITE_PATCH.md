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

Substantieel restpunt: van de 15 niet-bank-contenten zijn er **6** alleen op
mis-uitgelijnde offsets in kaartdata terug te vinden en **1** in het geheel niet.
Die zijn niet bereikbaar zonder kaartdata te wijzigen, dus buiten "alleen sprites".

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
| `-stream` | 157 / 8 | **8** | **986** | `[36,169,99,185]` | **0** |
| `-reskin` | 157 / 8 | 4 | 204 | `[122,102,153,109]` | **0** |

Beeld: `extracted/assets/battle/rom_ppu_bewijs.png` (bron vs patched, bbox geel).

Kruisframe — `python3 tools/rom_ppu_snapshot.py --dump dump3` (ook `dump4`), gemeten:

| frame | ROM | tegels | OBJ-pixels | bbox | buiten de bbox |
|---|---|---|---|---|---|
| dump1 | `-stream` | 8 | 986 | `[36,169,99,185]` | **0** |
| dump3 | `-stream` | 9 | 733 | `[0,150,46,166]` | **0** |
| dump4 | `-stream` | 9 | 781 | `[0,80,128,166]` | **0** |
| dump3 / dump4 | `-reskin` | 0 | 0 | — | **0** |

Twee dingen vallen hieruit te lezen. Eerst: `buiten_de_bbox_ongewijzigd` is in élk frame
**0**, dus de patch laat geen losse pixels buiten de aangepaste tegels achter. Tweede, en
belangrijker: in dump3/dump4 ligt de verandering aan de linkerrand (`x=0..46`), niet op de
linkervechter. Een deel van de 12 tegels hoort dus bij een **andere** OBJ in die frames —
nog steeds sprite-data (blob 8/15/37 uploaden naar het OBJ-gebied), maar niet per se het
karakter dat we wilden reskinen. Voor een patch die gegarandeerd alleen de linkervechter
raakt: beperk tot de 8 dump1-tegels uit blob 8 (zonder `--elke-offset`, zonder extra
`--dump`), want die zijn in het eigen frame als palette-4-vechter gemeten.

Belangrijke nuance die het-meet ook laat zien: de acht stream-tegels van `-stream`
(`0x0180`-`0x0183`, `0x0190`-`0x0193`) worden in dit frame door **24** OBJ-slots
gedeeld — de laagste rij tegels van de linkervechter (palette 4, `y=169/170`) en
een 32-px-sprite op `x=160 y=224` met palette 1 die **buiten dit beeld** valt.
Tegels zijn gedeeld, dat is hoe de PPU werkt. Dit is het soort bij-effect dat
alleen door een emulatorrun over meerdere frames uitgesloten wordt, en staat hier
expliciet als open punt.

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
