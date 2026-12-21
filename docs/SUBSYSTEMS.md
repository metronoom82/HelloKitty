# Subsystemen van de game — levende kaart

Vul dit bestand aan naarmate Ghidra/emulator-werk vordert.
Adressen als `CPU $BB:AAAA` (bank:adres) + waar nuttig het file-offset
voor LoROM: `file = ((bank - $80) << 15) + (addr - $8000)` voor ROM-only LoROM.
Voor bank `00-$7F` (system area) geldt een andere mapping — bank 0-code
staat van `$8000` af in file-offset `addr - $8000` (zie ROM_INFO.md).

## Bekend / bevestigd (snesrc-disassembly in `disassembly/snesrc/`)

| Subsystem | Adres | Notities |
|---|---|---|
| Reset/startup | `$00:8000` (file `0x0000`) | `SEI CLD CLC XCE REP #$10`, PPU-registers resetten (`$2100=$80`, `$2106-$212B`, `$2130=$30`, `$2132=$E0`), WRAM `0x2000` bytes wissen, daarna `JSR $80E0` |
| WRAM-clear via DMA | `$00:80E0` | DMA naar `$2180` vanuit nul-gebied bank `$00:$813D`, lengtes `$DE00` (naar `$7E:$2000`) + `$10000` (naar `$7F:$0000`) |
| SPC-start (vermoedelijk) | `JSR $8278`, `JSR $8299` in reset | Daarna schrijft reset naar `$0126/$012C` (SPC-comms in WRAM) |
| NMI-handler | `$00:83BC` | snesrc: native NMI-vector; start met register-save proloog |
| IRQ-handler | `$00:8AC3` | snesrc: native IRQ-vector |
| OAM + CGRAM per-frame upload | `$00:87BA` | OAM: bron WRAM `$00:0D00`, lengte `$0220`, poort `$2104`. CGRAM: bron `$00:0900`, lengte `$0200`, `$2121=$00` |
| Multi-block VRAM-uploader | `$00:895E` | Leest blokken `[lengte][VMADD][data...]` op WRAM `$7E:2000` (instructie-voor-instructie ontleed uit ruwe bytes); **bewezen dat er geen schrijver bestaat** — `[$2002]` wordt nooit ≠0 gezet, routine is een no-op (fix 3, zie SPRITE_MAP.md) |
| Generieke uploader (1 blok) | `$00:89CD` | DP-params `$40` bronadres, `$42` bronbank, `$44` VMADD, `$46` lengte (byte-geverifieerd) |
| Tabel-uploader | `$00:89FD` | Entries in WRAM `$04C0-$04DE` (stride 4, max index $08), vult `$40-$47` en roept `$89CD` aan; tabel gevuld door `$01:$D68F` uit `$E0/$E2/$E4/$E6` |
| Chunk-uploader | `$00:8A39` | WRAM-descriptor-tabel `$0800` (stride `$12`, cursor `$22`): 4 DMA's × 128B per descriptor, bronbank uit `+$10`, VRAM-doel `+$00/+$04/+$08/+$0C`, bronadres `+$02/+$06/+$0A/+$0E` (byte-geverifieerd) |
| Descriptor-lezer (sprites) | `$00:A750` (+ entry `$A83F`, wrapper `$A7F8`) | Leest module-recordlijsten uit banken `$88-$8B` (mirror `$08-$0B`, pointer op `$8002+id`, records `[tileWord, gepakt: srcOff&$FFC0 \| bank&$3F]`, terminator bit15); vult `$E2/$E4/$E6` + cache `$07C0,X` + VRAM-slot uit `$A7B8`-tabel; roept `$A800` aan. Reset: `$00:A73C` |
| Descriptor-vuller | `$00:A800` | Schrijft `$E2/$E4/$E6` (+stappen $100/$200) naar `$0800,X`, cursor `$22 += $12` (byte-geverifieerd) |
| Object-registratie | `$00:A898` | Zoekt vrije slot in WRAM `$1D00/$1E00/$1F01/$1F81` (stride 4) en registreert `$E2/$E4/$E6/$E8/$EA` — vermoedelijk OAM/object-koppeling, nog uit te werken |
| Blob-dispatcher + decoders | `$00:95F8` → `$960F`/`$963F`/`$977B` | Subtype-dispatch via jumptabel `$9609`: 0=ruw naar WRAM-poort, 1=LZ77-achtig, 2=woord-RLE. Loader: `$00:99AE/$99C1` (tabel `$AF:8000`, 3-byte entries, doel `$7F:0000`). Alle 264 blobs byte-gevalideerd gedecodeerd — zie SPRITE_MAP.md |
| Vaste WRAM→VRAM uploads | `$00:8C6D-$8D5D` | `$7E:A800→VRAM $6380` ($100), `$7E:A900→$7E80` ($300), `$7E:A000/$8000/$9000→$6800` ($800, vlag-geselecteerd via `$060E`) — zie GRAPHICS_MAP.md. snesrc desynct hier; handmatige decode is leidend |
| State-dispatcher | bank `$8F` (file `0x78000`) | `JMP ($8039,X)` met `.dw`-jump-tabel ($8091, $8197, $81F5, …) — toegangspoort naar nog niet-getraceerde banken $82-$8E |
| Palette/library-routine | `$A8:9056` (via `$28:9056`) | Kopieert entries uit tabel `$A8:$9824` naar WRAM `$0900,X` (CGRAM-schaduw), teller in `$EC`; vanuit banken $80/$81 talloze keren aangeroepen |
| Mode-init sequenties | bank $80, 3 call-sites | `JSR $87D9/$87B2/$895E` + mode-variant — laadstappen bij transities |
| Debugmenu-strings | file `0xB88B` e.v. | `TEST MODE`, `OBJ TEST`, `SE TEST`, `BGM TEST`, `LEVEL`, `EXIT` |
| Credits | file `0x1F6` | Natsume 1995, program/graphic/sound |

Volledige details + gedecodeerde DMA-parameters: [`GRAPHICS_MAP.md`](GRAPHICS_MAP.md).

## Nog uit te zoeken (in deze volgorde)

- [ ] Jump-tabel bank $8F volgen → routines in banken $82-$8E lokaliseren
- [x] Vulcode gevonden: `$00:A750/$A800` vult `$0800`-descriptors; `$01:$D68F` vult `$04C0`-tabel — exacte sprite-blok-grenzen in SPRITE_MAP.md
- [x] Decompressie gevonden: `$00:$95F8`-dispatch ($960F ruw / $963F LZ / $977B woord-RLE) naar WRAM `$7F:0000`
- [x] **Fix 3**: schrijver van het `$895E`-blok (`$7E:2000`) **bestaat niet** — alle mechanismen uitgesloten, routine is een no-op (zie SPRITE_MAP.md)
- [x] **Stap 1**: object-/OAM-systeem ontleed (`$A57D/$A13B/$A220/$A283`, part-formaat, objectvelden `$1300-$1402`, prioriteitstabel `$A37D`)
- [x] **Stap 2**: paletmechaniek ontleed (`$28:9034/$9056`, `$A8:$9824`, ramps `$A8:$916C`, schaduw `$0900`); per-mode mapping nog open
- [ ] NMI/VBlank exact labelen (OAM-update zit al in `$87BA`, maar de NMI-aanroepketen nog niet volledig)
- [ ] Game-state machine: titel → select → gevecht → Megazord/eindscherm (jump-tabel-indexen zijn de states)
- [ ] Character-koppeling: modules zijn gevonden (966×), maar per-vechter namen/paletten volgen uit object-systeem-trace (`$00:A898`, `$1D00`-tabellen)
- [ ] Animatie/OAM-partlijsten per frame
- [ ] Pad-input (`$4218/$4219`, latched `$4016`)
- [ ] SPC700: upload-code + driver (aparte processor, lage prioriteit)
- [ ] Muziek/SFX-tabellen in banken $A8-$AF (hoge-entropie regio `0x140000+`) en banken $82-$8E
