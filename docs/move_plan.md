# Move-plan: kat & schaduw (lore-gebaseerd)

Bron: Sanrio-lore (prompt van gebruiker, aangepast — geen namen in prompts).
Doel: alle154 poses per character, moves gekoppeld aan lore.

## Lore-kernpunten

**Wit katje (kat):**
- Bakt appeltaart, speelt piano, droomt van pianiste/dichteres
- Tweelingzus, vriendelijk, houdt van koekjes
- Kleuren: wit, rood (strik), goud
- Vibe: hartjes, muziek, zoetheid, vriendschap

**Zwart-paars capuchon (schaduw):**
- Leidt een bikerbende (5 leden), dagboek-schrijver
- Stoer uiterlijk, meisjesachtig van binnen
- Favoriete kleur zwart, favoriete eten lente-ui
- Vibe: schedel, motor, pagina's, rook, donker-maar-grappig

## Move-set per character (lore → game-move)

| Game-move | Kat (effect) | Schaduw (effect) |
|---|---|---|
| STAND | staand, vriendelijk | staand, coole pose |
| WALK | lopen (rechtop) | lopen (biker-attitude) |
| PUNCH | poot-slag | claw-slag |
| KICK | hop-trap | schop |
| BLOCK | vriendelijkheidsschild | rook-wolk |
| HIT | geraakt, schattig | geraakt, stoer |
| KO | valt om, slaapt | verdwijnt in rook |
| ATTACK2 | snelle tweede slag | snelle duw |
| EFFECT | hartjes + sparkles | donkere vonken |
| ATTACKLOOP | rennende aanval | biker-dash |
| MOVERIGHT | lopen naar rechts | lopen naar rechts |
| NEUTRAL | neutraal wachten | neutraal wachten |
| SPECIAL | liefde-stralen | schaduw-schok |
| SPECIAL2 | hartjes-burst | donkere energie-burst |

## Speciale moves (uit lore-prompt)

| Kat | Effect | Schaduw | Effect |
|---|---|---|---|
| Appeltaart-worp | taart als projectiel | Schedel-bash | kopstoot met schedel-accent |
| Piano-toon | muzikale projectiel | Biker-dash | snelle motor-rush |
| Strik-draai | draaiende strik-aanval | Dagboek-scherf | papier als projectiel |
| "Zoete vriendschap" (super) | hartjes-regen, genezing | "De Bende" (super) | schaduw-combo met bende |

## Pose-batches (sheets van8)

Per character154 poses ÷8 =19 sheets. Batches:

**Batch1 — kern (al deels aanwezig):** STAND, WALK, PUNCH, KICK, BLOCK, HIT, KO, SPECIAL
**Batch2 — speciale moves:** APPLETART/SCHEDEL, PIANO/BIKER, RIBBON/DIARY, HEART-RAIN/BENDE, + variants
**Batch3+ — overige poses uit de154 clusters:** zwaard-swing, energy, shield, jump, crouch, throw, etc.

## Sprite-specs
- Hoogte:48px (tile-aligned, deelbaar door8)
- Palet kat: wit(232), rood(176/232,40/24), goud(255,210,50), zwart outline(16)
- Palet schaduw: zwart(10), paars(58/30/42,16,48), lila(138/154,58/74,208/255), wit accent
- DMCA: wel een mond, andere details dan trade-dress (geen exacte strik-op-één-oor-combinatie)

## v2 — repareerronde (2026-12-26)

**Bug gevonden via QA**: alle raster-cellsprites waren 48×48.volledig ondoorzichtig.
Twee oorzaken:
1. `bg_remove` zocht een witte achtergrond; de AI-sheets hebben een **donkere gradiënt**
   (luma 0–90, niet vlak zwart), dus de kleurstreng-flood liet alles staan.
2. Daardoor bleef de cel-mat als dekkend zwart vierkant over in het tile.

**Fix** (`tools/sprite_convert.py`):
- `border_dark()`: fractie neutraal-donkere randpixels (pure zwart telt nu mee, `sat=0` bij `mx=0`)
- donkere flood in twee trappen: strict (luma<95, sat<0.30), dann lax (luma<140, sat<0.18)
- `flood_holes()`: ingesloten achtergrondzakken tussen ledematen mee keyen
- outline-behoud: donkere transparante pixels direct naast de art terugzetten (1 px)
- falback: als er <3% of >92% dekkend overblijft, oude passes 1/2 (wit) doen hun werk
- `did_dark`-guard: passes 1/2 overslaan na geslaagde donkere key (anders eet pass 1
  de witte vacht op, want die zaait vanuit transparante pixels)

**Fix** (`tools/sheet_slice.py`): vaste inset van 2% i.p.v. `peel_frame` (pellen schoof
door tot in de gloed waardoor `detect_bg` faalde), kwaliteitstoets: cel met <8%
transparantie wordt als "te vol" gerapporteerd i.p.v. stil geaccepteerd.

**Resultaat**: 64/64 v2-cellen bruikbaar, alle tiles écht transparant (≥25%).

### v2-promptrecept ( Werkt, gebruik dit vervolgends)
> `16-bit pixel art fighting game sprite sheet, strict 4x2 grid, 8 equal cells, plain
> solid black background, thin black gutters. Same character in every cell, identical
> design: <vaste karakterbeschrijving>. Character fully visible head to feet, centered,
> filling about 65 percent of its cell. <8 genummerde poses>. Crisp flat pixel colors,
> hard edges, no glow filling cell, no text, no labels.`

Belangrijkste toevoegingen t.o.v. v1: **"identical design"**, **"filling about 65 percent"**,
**"no glow filling cell"** en voor de schaduw een **lichte rand** (`thin light violet outline
around the whole silhouette`) — zonder die rand lust de donkere keyer het karakter zelf.

### Stand
`inventory/moveset.json`: kat 48 posities (core/attack/special/air/hurt/story),
schaduw 32 (core/attack/special/hurt). Open: schaduw story + effect-projectielen voor beide.
Zwakste batch: `k2vc` (story) — figuren te klein in de cel, later met 75%-vulling opnieuw.
