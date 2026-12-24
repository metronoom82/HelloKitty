# Animatie-inventarisatie battle-vechters

Bron: `extracted/assets/battle/animscan/` (14 dumps, fight-route met input-cyclus
a/right/left/b/up, `poses.json` = geaggregeerd).

## Overzicht

| | waarde |
|---|---|
| Unieke pose-signatures | **11** (van 14 dumps; f00=f13, f06=f08, f11=f12) |
| Unieke tiles links-vechter | **54** (tile 4..450) |
| Unieke tiles rechts-vechter | **29** (tile 192..386) |
| Actieve sprites per frame | 19–36 |

## Pose-tabel (signature → frames → tile-bereik)

| Sig | Frames | Links-kern | Rechts-kern | Waarschijnlijke pose |
|---|---|---|---|---|
| 0389566d | f00, f13 | 4,8,12 + 64,68,72 | 192,196,200,202,204,206 | standaard/staand |
| 683ee334 | f01 | 4,8,12,64,102 | 192..206,232,234 | aanval (a) |
| b7863c9c | f02 | 4,6,8,12,36,38,44,46 | 296,320 | effect/special (rechts deels weg) |
| 216d5821 | f03 | 4,40,42,46,64,68,74,76 | 192..206,232,256,384 | bewegen rechts |
| 2c04c36d | f04 | 4,8,12,64,68,72,384,386 | 192..232,234,256 | neutraal met UI |
| eefd693e | f05 | 4,8,12,64 | 192..206,232,234 | bewegen links (weinig tiles) |
| 675a5d78 | f06, f08 | 4,6,8,12,36,38,44,46 | 256 | aanval-loop (rechts grotendeels weg) |
| a195f76b | f07 | 4,8,10,12,14,42,44,46 | 192..206,232,234 | dubbel-a (aanval) |
| e4c66c82 | f09 | 4,6,8,12,36,38,44,46 | — | speciaal (b): rechts geparked |
| 0f5114c3 | f10 | 4,6,8,12,36,38,44,46 | — | speciaal-vervolg |
| b923923d | f11, f12 | 4,8,12,14,64,66,96,98 | 192..206,236,238,258 | omhoog/verdediging |

## Tile-groepen voor swap-planning

- **Links-vechter-kern (staand)**: tiles 4,8,12 (romp 32×32) + 64,68,72 (ledematen)
- **Links aanval-variant**: 36,38,44,46 / 40,42,46 / 42,44,46
- **Rechts-vechter-kern**: 192,196 (romp 32×32) + 200..206 (romp) + 232..236 (ledematen)
- **Rechts special**: 256, 296, 320
- **UI/scoresprites** (niet vechter): 384, 386, 450 — blijven ongemoeid tenzij HUD ook in scope

## Volgende stap

Per pose: referentie-frame crop → AI-generatie in die pose → conversie naar
tile-data → `battle_swap.set_tile_data` per tile-groep → render → match-check.
