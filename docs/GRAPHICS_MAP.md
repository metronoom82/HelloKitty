# Graphics-map — waar de tiles staan en hoe ze geladen worden

Grondig gemaakt met `tools/map_tile_region.py`
(resultaat: `extracted/graphics_map.json`, contact-sheets in
`extracted/bank_sheets/` — beide gitignored) en de snesrc-disassembly
in `disassembly/snesrc/`.

## ROM-layout (LoROM, verfijnd)

| File-offset | CPU-banken | Grootte | Inhoud |
|---|---|---|---|
| `0x000000-0x07FFFF` | `$80-$8F` | 512 KiB | Code + data-tabellen (snesrc traceerde banken $80,$81,$83,$8F goed) |
| **`0x080000-0x13FFFF`** | **`$90-$A7`** | **768 KiB** | **Ongecomprimeerde 4bpp-planar OBJ/BG-tiles: 24.576 tiles** |
| `0x140000-0x17FFFF` | `$A8-$AF` | 256 KiB | Engine-library + data (o.a. palette-routine `$A8:9056`, via mirror `$28:9056` aangeroepen). Hoge entropie ≠ compressie: het is code+tabellen |

## Tile-alignement bewezen

Bij shift 0 (tile-grens op file-offset % 32) is 49,1% van bytes 16-31
(hoge bitplanes 2/3) nul, tegen 29,6% van bytes 0-15 (planes 0/1).
Bij shift 8/24 is alles symmetrisch (~39%). Alleen shift 0
(tile-alignement) geeft de SNES-plane-asymmetrie — dus elke 32e byte vanaf
`0x080000` begint een tile. Andersom: **sprite-blokken beginnen op
32-byte-grenzen**.

## Per-bank statistieken ($90-$A7, 1024 tiles/bank)

Alle 24 banken zijn homogeen graphics-achtig (7,6-15,5% lege tiles,
794-918 unieke tiles per bank) — geen lege/data-banken ertussen.

| File | CPU | Entropie | Lege tiles % | Uniek |
|---|---|---|---|---|
| 080000 | $90:8000 | 5,229 | 13,5 | 859 |
| 088000 | $91:8000 | 4,989 | 11,0 | 851 |
| 090000 | $92:8000 | 5,050 | 12,0 | 873 |
| 098000 | $93:8000 | 5,427 | 9,3 | 887 |
| 0A0000 | $94:8000 | 4,852 | 14,7 | 836 |
| 0A8000 | $95:8000 | 5,018 | 13,2 | 866 |
| 0B0000 | $96:8000 | 5,604 | 11,5 | 877 |
| 0B8000 | $97:8000 | 5,476 | 12,9 | 868 |
| 0C0000 | $98:8000 | 5,706 | 11,4 | 882 |
| 0C8000 | $99:8000 | 5,559 | 11,4 | 856 |
| 0D0000 | $9A:8000 | 5,397 | 13,6 | 845 |
| 0D8000 | $9B:8000 | 5,676 | 7,6 | 918 |
| 0E0000 | $9C:8000 | 5,180 | 15,5 | 801 |
| 0E8000 | $9D:8000 | 5,019 | 15,4 | 794 |
| 0F0000 | $9E:8000 | 5,214 | 12,0 | 855 |
| 0F8000 | $9F:8000 | 4,833 | 12,6 | 840 |
| 100000 | $A0:8000 | 4,979 | 11,6 | 836 |
| 108000 | $A1:8000 | 4,876 | 12,4 | 866 |
| 110000 | $A2:8000 | 5,445 | 7,6 | 899 |
| 118000 | $A3:8000 | 4,996 | 10,5 | 837 |
| 120000 | $A4:8000 | 4,742 | 13,4 | 857 |
| 128000 | $A5:8000 | 4,692 | 14,7 | 841 |
| 130000 | $A6:8000 | 4,621 | 13,8 | 824 |
| 138000 | $A7:8000 | 5,315 | 13,0 | 874 |

Visueel (32-koloms contact-sheets): alle banken tonen coherente
sprite-fragmenten (robots/Megazords, monsters, klauwen/handen).
In bank `$9C` (file `0xE0000`) vallen in het midden kleine menselijke
figuren op — **mogelijk** de ongemorfde Rangers; niet bevestigd.
Tiles staan in sprite-onderdeel-volgorde in ROM, niet in rasterorde;
de 32-koloms weergave versnippert ze dus bewust.

## DMA-uploadsites in de code (gevonden door map_tile_region.py)

11 clusters met ≥3 DMA/PPU-registers, allemaal in bank $80.
Gedecodeerde parameters (immediates handmatig + snesrc geverifieerd):

| CPU-adres | Rol | Parameters |
|---|---|---|
| `$80:80F0` | WRAM wissen | DMA naar `$2180`, bron bank `$00:$813D` (nul-gebied in ROM), lengtes `$DE00` + opvolgend |
| `$80:87BA` | **OAM-upload** | `$4301=$04` ($2104), bron WRAM `$00:0D00`, lengte `$0220`; daarna **CGRAM-upload**: `$2121=$00`, `$4301=$22`, bron `$00:0900`, lengte `$0200` (volledig palette) |
| `$80:895E` | **Multi-block VRAM-uploader (vestigiaal)** | Blok op WRAM `$7E:2000`: `[lengte][VMADD][data...]` vanaf `+$04`, einde = woord `+$02`; **geen schrijver in ROM** (fix 3 bewezen) — altijd no-op |
| `$80:89CE` | **Generieke single-block uploader** | DP-parameters: `$40`=bronadres, `$42`=bronbank, `$44`=VMADD, `$46`=lengte → `$4302/$4304/$2116/$4305`, start `$420B` |
| `$80:89FD` | **Tabel-uploader** | Verwerkt 8-byte entries ($04C0-area: bron/bank + $04D0-area: VMADD/lengte), roept `$89CE` per entry aan |
| `$80:8A45` | **Chunk-uploader** | WRAM-tabel `$0800`: per entry VMADD (`$0800`), bron (`$0802`), lengte `$0080`, bronbank uit `$0810`; lus over entries |
| `$80:8C6D` (vast) | Upload 1 | VRAM `$6380` ← WRAM `$7E:A800`, lengte `$0100`, poort `$2118` |
| `$80:8C93` (vast) | Upload 2 | VRAM `$7E80` ← WRAM `$7E:A900`, lengte `$0300` |
| `$80:8CBF+` (vast, 3×) | Uploads 3-5 | VRAM `$6800` ← WRAM `$7E:A000` / `$7E:8000` / `$7E:9000`, lengte `$0800`, elk alleen bij vlagbit `$10/$40/$80` in WRAM `$060E` |
| `$80:98AA` | Parameter-upload | VMADD/lengte/bron uit registers+WRAM, poort `$2118` |

Over mode-init (bank00, drie bijna identieke call-sites):
`JSR $87D9, $87B2, $895E` en daarna mode-afhankelijk
(`$87FF/$89CD/$89FD`, resp. `$8C68/$8CBF`) — dat zijn de
laadstappen bij titel/select/vecht-transities.

Belangrijk inzicht: de vaste uploads (3-5) halen uit WRAM-buffers
`$7E:8000/$9000/$A000/$A800/$A900`. Er moet dus een eerdere stap
zijn die ROM-data naar die buffers kopieert/decomprimeert.

## Opgelost: de sprite-blokken zijn gevonden (zie SPRITE_MAP.md)

De eerdere aanname "één grote 24-bit pointertabel" bleek fout.
Sprites worden via **descriptor-modules** in banken `$88-$8B` geladen
(`$00:A750` leest recordlijsten; `$00:A800` bouwt WRAM-descriptors;
`$00:8A39` DMA't 4×128B per record rechtstreeks uit `$90-$A7` naar VRAM).
Census: **966 modules, 6185 records**, 6180 afzonderlijke chunk-starts;
slechts 20 van 6144 128B-eenheden in `$90-$A7` blijven ongerefereerd.
Daarnaast bestaat een **blob-systeem** (`$AF:8000`-tabel, 264 entries,
subtypes ruw/LZ/woord-RLE via dispatcher `$00:$95F8`) dat naar WRAM
`$7F:0000` decomprimeert — o.a. het titel-logo (blob-032, visueel
bevestigd). Alle 264 blobs decoderen exact naar hun header-lengte.

Extractie uitgevoerd (`tools/extract_sprites.py`): manifests +
previews in `extracted/sprites/` en `extracted/blobs/`, register in
`inventory/sprite_inventory.csv`. Volledige mechaniek, open punten
(OAM-montage, module→personage-koppeling, paletten, `$895E`-blokschrijver)
in [`SPRITE_MAP.md`](SPRITE_MAP.md).

## Vervolgstappen (volgorde)

1. ~~Object-systeem tracen~~ — **opgelost** (stap 1 in SPRITE_MAP.md):
   `$00:A57D/$A13B/$A220/$A283`, part-formaat en objectvelden bekend;
   frames samenstellen uit records is de eerstvolgende bouwstap.
2. Module-ids koppelen aan personages/acties via objectinitialisatie.
3. ~~Paletten~~ — mechaniek **opgelost** (stap 2): blender
   `$28:9034/$9056` met `$A8:$9824`/`$916C`; per-mode mapping nog tracen,
   dan previews in kleur.
4. ~~Schrijver van het `$895E`-blok vinden~~ — **bestaat niet** (fix 3
   bewezen); banken `$84-$8E` bleken data, `$82`-dispatcher deels getraceerd.
5. Pas dan sprite-vervanging voorbereiden (per-record patchpad).
