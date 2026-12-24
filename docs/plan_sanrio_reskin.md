# Plan: Sanrio-stijl reskin van de battle — definitief

> **Copyright-werkwijze**: geen merknamen of character-namen in prompts/bestanden.
> We beschrijven *kenmerken* zodat elke generatie een eigen interpretatie wordt
> in die stijl. Doel: **maximaal herkenbaar** zonder exacte kopie.

## Keuzes (bevestigd)

| Vraag | Antwoord |
|---|---|
| Scope | **Alles**: vechters + HUD + achtergrond + menu's |
| Roster | **Wit katje met rode strik** (links, Megazord-rol) vs **zwart-paars capuchon-figuur met doodshoofd-motief** (rechts, Tigerzord-rol) |
| Stijl-marge | **Maximaal herkenbaar** |
| Volgorde | **Alles parallel** |
| Animatie | **Alles wat de game toont** (eerst inventarisatie) |

## Kenmerk-bibliotheken voor prompts (geen namen!)

### Vechter 1 — wit katje (links)
```
kawaii pixel art sprite, chubby white cartoon cat, round face, large red
bow on left ear, black oval eyes, tiny yellow nose, no mouth, whiskers,
white body, flat colors, thick clean outlines,16-bit SNES style,
transparent background, battle stance
```

### Vechter 2 — zwart-paars capuchon-figuur (rechts)
```
kawaii pixel art sprite, mischievous black-and-purple cartoon creature,
purple hood with small skull emblem on front, pointed ears, sassy smirk,
black body, pale face, flat colors, thick clean outlines,16-bit SNES
style, transparent background, battle stance
```

### Algemene stijl-ankers (elk prompt toevoegen)
```
flat cel-shaded colors, max16 colors, chunky pixels, clean black
outlines, cute proportions (big head small body), no gradients,
transparent background, front-facing or3/4 view
```

## Fasen (parallel)

### A — Animatie-inventarisatie (ik)
- [ ] Meerdere fight-dumps op verschillende momenten (pose-frames tellen).
- [ ] Per vechter: welke tile-sets horen bij welke pose (staand/loop/aanval/
      geraakt/special/KO).
- [ ] Output: `docs/anim_frames.md` — frame-tabel met tile-ranges.

### B — Genereren (ik, jij pickt)
- [ ] Vechter1 poses:4–6 kandidaten per pose (staand, aanval, geraakt, loop,
      special, KO).
- [ ] Vechter2 poses: idem.
- [ ] HUD:2 hoofdjes (health-bar portretten) + eventuele naam-balkjes.
- [ ] Menu's: VS-screen figuren, mode-select iconen, fighting-menu decoratie.
- [ ] Achtergrond: arena-panelen in zachte stijl (sterren/hartjes/snoepjes).
- [ ] Elke ronde: contact sheet → jij kiest → ik verwerk.

### C — Conversie-pipeline (ik)
- [ ] `tools/sprite_ingest.py`: image → bounds-crop → ≤16 kleuren →
     8×8-tiles → tile-data (32B) + palet (16 entries) + indexmap.
- [ ] Palet-match aan huidige OBJ-paletten4/5 of nieuwe palet-blokken.
- [ ] Validatie: `battle_swap.render()` op dump5 → match-score + visueel.

### D — Integratie (ik)
- [ ] OBJ per frame: swap-map `pose → tile-range` vullen met nieuwe data.
- [ ] BG: arena-dump, tilemap/tilebase vervangen, `compose()` hergebruiken.
- [ ] Menu's: eigen dumps (bewezen routes) + swaps.
- [ ] Animatie: frames doorlopen met `frame step` + per-frame swap.

### E — Levering (ik)
- [ ] Composieten → `gallery/manifest.json` + `READY_IDS` (direct live).
- [ ] Commits per mijlpaal op `arena/cc985575-hellokitty`.

## Risico's
- **Generatie-filter**: sommige prompts kunnen geweigerd worden; terugval =
  meer generieke omschrijvingen ("round white face", "red ribbon").
- **Animatie-omvang**: "alles wat de game toont" kan10+ frames per vechter
  zijn — inventarisatie (fase A) bepaalt de echte omvang vóór generatie.
- **Palet-conflict**: nieuwe art kan meer kleuren willen dan4bpp (16) toestaat;
  conversie reduceert, jij keurt de reductie goed.
