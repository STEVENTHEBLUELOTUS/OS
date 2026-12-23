# Island loop 2: the real ground (V9.12, closed 2026-12-23; local commits, not pushed)

The island is now Puerto Rico's own ground: real elevation and land cover on a 4 m grid of the main island, Vieques and
Culebra, with its rivers, reservoirs, beaches, sea, sky and plants, drawn in detail and solid under every step. The four
scan cities stand on level pads in it. `on_foot.jpg`, `from_the_air.jpg`: 12 places, taken by `isla/shots.gd`.

## Verified (one combined run on the final build, `QA_REPORT.json`, 97 s, 0 script errors)

| gate | result |
|---|---|
| ground everywhere | every triangle of the land and the shallows: 4,508,452 rays, 0 missing, 0 off (loop 1: 43,510 rays) |
| ground round the cities | 180,000 rays, 0 missing, 0 off |
| solids as drawn | 1,500 trees and stones, 11,800 rays, 0 off (worst 5 mm), 0 off the ground |
| walks | 480 jogs all over the island: 0 fell, 0 stuck |
| city edges | in 626, out 629: 0 fell, 0 stuck |
| swimming | 79 shore points: 74 out and back, 5 flats too shallow to swim (waded), 0 failed |
| rescues | 0 |

- **Ground** (`TERRAIN_BEFORE_AFTER.txt`): 2,001,149 land cells of 4 m; 100% under the 46 degrees the hero climbs (99.52% in
  the first version), 97.99% joined on foot, 100% with swimming (the rest is Vieques, Culebra and the cays). 92 lakes,
  125 rivers (0 rising steps, 0 of 18,544 points too deep, 64 of 37,088 water edges end in the air, 11,962 before).
- **Plants**: 754,195 on the island (333,266 trees of 21 kinds), one byte per cell; Python and Godot place each one the same.
- **Suite**: 688 passed, 0 failed, 3 skipped (`SUITE.txt`). **Regressions**: loop 1's scene 8 of 8 gates; STREAM_TEST 141,
  INTERIOR_TEST 13, SLICE_CHECK 10 checks, all PASS (`REGRESSION.txt`).

## Fixed, each shown failing first (`FAILING_FIRST.txt`)

- The hero stuck on kerbs: 119 of 672 tries before, 0 after (the step-up now lifts, goes forward and lands, and the drawn
  body eases over the step).
- 15 real reservoirs (Caonillas, La Plata, Dos Bocas and others) taken for rivers: raising the land had tilted them by up to 7.6 m.
- Ledges nobody can climb: 9,626 cells steeper than 46 degrees, now 0.
- Rivers hanging over their banks, tributaries ending in the air above the river they join, rivers that stopped short of
  the beach.
- Bushes between the camera and the hero hid the hero: leaves in the way now open up.

## Built

`island_terrain.py` (heights, coast, lakes, rivers, pads, surfaces, waves), `island_tiles.py` (13 seamless ground tiles,
original, procedural), `island_plants.py` (21 plants modelled in code + their scatter), `island_world.py` (build, refresh,
run, shots), `godot/isla/` (ground in 6 levels of detail whose near triangles are the physics triangles, water, plants,
sky, QA, shots). Tests: `test_island_{terrain,plants,world,isla}_v912.py` (31).

Sources: USGS 3DEP 1 arc-second (public domain); ESA WorldCover 2021 v200 (CC-BY 4.0: credit in `terrain.json`); towns:
OpenStreetMap contributors (ODbL). Heights are not to scale: the land's broad shape is raised 3.2 times and its detail 1.6
times over the 0.06 horizontal scale, as in round 2, so mountains read as mountains.

## Open (what loop 2 does not claim)

- **Roads: none yet** in this world (loop 3). **Towns: only the four scan cities have buildings** (loop 4).
- From the air, distant rivers show as white slivers and the city plates have bright green rims. The scan cities' photo
  ground is blurry up close.
- Old San Juan's plate closes the mouth of San Juan bay.
- The hero: pale specks on the texture's edges, the sprint slower than the jog (loop 6).
- Frame rate on real hardware NOT MEASURED (this machine draws in software). Tablet NOT RUN. Production 0: nobody but the bot
  has played it. Perfect 0 until Steven grades.
