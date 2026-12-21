# Disassembly — gegenereerd met snesrc (niet met de hand bewerkt)

## Tool & commando's

Bron: **snesrc** (SNES Recompiler, parasyte/snesrc, GPL) — bouwt hier in de
sandbox met `make CFLAGS="-O2 -std=gnu89 -fgnu89-inline -w"`
(het `-std=gnu89 -fgnu89-inline` is nodig omdat moderne GCC anders de
C89-`inline`-functies niet linkt).

Gedraaid op een kopie van de ROM (`rom/mmpr-fighting-edition-usa.sfc`,
gitignored):

```bash
snesrc -l -fbrk -fcop rom/mmpr-fighting-edition-usa.sfc <output-dir>
# gerekend: ~8 seconden, Errors: 29, Warnings: 48
```

Ghidra kon niet gebruikt worden: de gebruiker kan niets installeren en de
release-downloads (Ghidra/JDK via `release-assets.githubusercontent.com`)
worden door de sandbox-proxy geblokkeerd. snes2asm is ook geprobeerd en
**verworpen**: die disassemblede lineair élke bank als code, inclusief de
tile-banken $90-$A7 (gibberish). Zie `docs/DECOMPILE_PLAN.md`.

## Bestanden

| Bestand | Inhoud |
|---|---|
| `bank00.asm` | CPU-bank $80 (mirror $00), o.a. reset `$00:8000`, DMA-routines, mode-init |
| `bank01.asm` | CPU-bank $81 |
| `bank02.asm` | Klein stukje getraceerde code (68 regels) |
| `bank03.asm` | CPU-bank $83 |
| `bank15.asm` | CPU-bank $8F, o.a. state-dispatcher met jump-tabel `JMP ($8039,X)` |
| `bank40.asm` | Deel van CPU-bank $A8 (file `0x140000`), via mirror `$28:8xxx` aangeroepen, o.a. palette-routine op `$A8:9056` |
| `pass1.log` | snesrc-werklog met errors/warnings (desync-plekken) |

Adresnotatie in snesrc-output: branches/jumps staan als `$BBAAAA`
(bank:adres, bijv. `$808065`, `$8F802B`, `$A89077`), JSR-doelen meestal
als `$AAAA` binnen dezelfde bank.

## Bekende beperkingen (lees vóór gebruik)

- Alleen de hierboven genoemde banken zijn getraceerd. Code in banken
  $82-$8E en $A9-$AF die alleen via indirecte sprongen
  (`JMP (tabel,X)`, zie bank15) of pointer-tabellen wordt bereikt,
  ontbreekt grotendeels. Dat is de volgende stap.
- Rond `$00:8C68-$8D5D` desynct snesrc (`COP #$43`-artefacten); de echte
  instructies staan handmatig uitgeschreven in `docs/GRAPHICS_MAP.md`.
- De eerste routines in `bank40.asm` (ASL-sled) zijn vrijwel zeker
  **data die als code is getraceerd** — niet vertrouwen.
- Vectoren volgens snesrc: native NMI `$0083BC`, IRQ `$008AC3`;
  emulation RESET `$008000`. (Native RESET staat als `$00EAEF` gemarkeerd,
  maar de daadwerkelijke boot verloopt via emulation-RESET `$8000`.)
