# Island loop 3, checkpoint 3: the roads' false crossings and deep cuts (2026-12-28)

Code commit `0d48639` on `claude/edon-runner-packager-setup-u9923k`. Pushed on 12-28, with this report (`ac81796..26191fd`),
after Steven said so. (Corrected on 12-30: it said "local only" here, which was true when it was written.)

**Result.** The false crossings are gone, the 38 m cut is gone, and the walks into the cities no longer jam. Suite: 740
passed, 0 failed, 3 skipped. **Not all gates pass yet** (they do since loop 4: `../island_l4/README.md`): one walk out of Mayaguez jams on a kerb in 2 of 5 runs, so no
single run has passed all 9 gates. The car has not been started.

## 1. False crossings: 7,451 -> 3

`crossings()` took two stretches of the same straight road for a crossing when rounding noise made them look a hair off
parallel. It now counts a crossing only when the two computed points are the same place (within 1 cm).

| | before | after |
|---|---|---|
| crossings found, second pass over the real network | 7,451 | 3 |
| of them a road with itself | 7,435 | 0 |
| merges of roads side by side that followed | 629 | 173 |

The 3 left are joined like any other crossing, and every later pass finds 0. `FALSE_CROSSINGS.txt` is a recount on the
final code: 7,453 -> 3, because the merge rule of section 4 changes its input slightly.

## 2. Deep cuts

**Where the 38 m cut came from:** this checkpoint, not the earlier build. Holding the ring roads level at their cities
(section 3) fixed PR-10 at Ponce's height, and at a motorway's 16% it could not climb back with the hills. It pulled the
roads joined to it down too: 38.4 m under the ground by Adjuntas. Now a road that would run more than 8 m off its hill may
climb more steeply (`steepen()`, up to 27-34% by kind; 119 of 2,682 roads), and only that road.

| | checkpoint 2 | level rings, before the fix | now |
|---|---|---|---|
| deepest cut | 22.5 m | 38.4 m | **23.0 m** |
| highest fill | 21.5 m | 21.5 m | 17.3 m |
| metres of road cut over 5 / 10 / 20 m | 4,268 / 842 / 48 | 6,241 / 2,591 / 1,013 | 3,567 / 423 / 7 |
| metres of road filled over 5 / 10 / 20 m | 5,992 / 1,622 / 54 | 4,996 / 1,126 / 60 | 3,770 / 551 / 0 |

Against checkpoint 2, road cut over 10 m halved, but the single deepest cut is no better: PR-10 coming down to Ponce is a
new cut, the price of the level ring road there. At the old 38.4 m place the deepest cut along that road is now 7.3 m
(`cut_38m_before_after.png`).

### The deepest cuts now (places at least 120 m apart; `cuts_map.png`, `cuts_after.json`)

| # | metres | x, z in the game | latitude, longitude | road | ground / road height | nearest town |
|---|---|---|---|---|---|---|
| 1 | 23.0 | -1136, 1069 | 18.059, -66.6289 | PR-10 (autopista) | 45.7 / 22.7 | Ponce, 329 m |
| 2 | 17.9 | 14, 390 | 18.1612, -66.4478 | PR-151 (primaria) | 135.4 / 117.4 | Villalba, 358 m |
| 3 | 14.6 | -1452, -739 | 18.3314, -66.6788 | PR-10 (autopista) | 61.5 / 46.9 | Utuado, 459 m |
| 4 | 13.7 | -232, 374 | 18.1636, -66.4866 | Carretera al Bosque Estatal (terciaria) | 156.1 / 142.4 | Villalba, 237 m |
| 5 | 12.7 | 52, 274 | 18.1787, -66.4418 | Ruta Panorámica Luis Muñoz Marín (primaria) | 162.2 / 149.5 | Orocovis, 452 m |
| 6 | 10.4 | -1254, 1158 | 18.0455, -66.6475 | Carretera Marueño (terciaria) | 23.3 / 12.9 | Ponce, 310 m |
| 7 | 9.9 | -420, 380 | 18.1627, -66.5161 | Ruta Panorámica Luis Muñoz Marín (primaria) | 169.1 / 159.2 | Villalba, 273 m |
| 8 | 9.7 | 441, 716 | 18.1122, -66.3806 | Carretera Adolfo Junior González Rivas "Hommy" (primaria) | 79.8 / 70.1 | Coamo, 259 m |
| 9 | 9.5 | -570, 681 | 18.1174, -66.5398 | PR-517 (terciaria) | 81.7 / 72.1 | Villalba, 309 m |
| 10 | 9.5 | -1055, 884 | 18.0868, -66.6162 | Carretera La Guardarraya (primaria) | 78.0 / 68.5 | Ponce, 499 m |
| 11 | 8.9 | -1365, 671 | 18.1189, -66.665 | Carretera Ponce - Adjuntas (terciaria) | 118.2 / 109.3 | Adjuntas, 469 m |
| 12 | 8.7 | 2445, 1363 | 18.0146, -66.0649 | PR-752 (terciaria) | 45.6 / 36.9 | Patillas, 325 m |

### The highest fills now

| # | metres | x, z in the game | latitude, longitude | road | ground / road height | nearest town |
|---|---|---|---|---|---|---|
| 1 | 17.3 | -81, 513 | 18.1427, -66.4627 | PR-151 (primaria) | 64.1 / 81.5 | Villalba, 212 m |
| 2 | 14.0 | -1391, -793 | 18.3394, -66.6691 | Carretera Arecibo - Ciales (primaria) | 31.7 / 45.6 | Utuado, 529 m |
| 3 | 13.8 | -188, 444 | 18.1532, -66.4797 | Carretera Vacas (terciaria) | 107.7 / 121.5 | Villalba, 184 m |
| 4 | 12.8 | -205, 600 | 18.1295, -66.4823 | PR-151 (primaria) | 49.4 / 62.2 | Villalba, 65 m |
| 5 | 12.6 | -7, 622 | 18.1263, -66.4512 | PR-5553 (terciaria) | 52.9 / 65.5 | Villalba, 263 m |

### The deepest cuts before the fix (`cuts_before.json`)

| # | metres | x, z in the game | latitude, longitude | road | ground / road height | nearest town |
|---|---|---|---|---|---|---|
| 1 | 38.4 | -1486, 457 | 18.1512, -66.684 | Ruta Panorámica Luis Muñoz Marín (primaria) | 157.5 / 119.1 | Adjuntas, 260 m |
| 2 | 35.6 | -1365, 671 | 18.1189, -66.665 | Carretera Ponce - Adjuntas (terciaria) | 118.2 / 82.6 | Adjuntas, 469 m |
| 3 | 30.0 | -1395, 550 | 18.1371, -66.6697 | PR-10 (autopista) | 129.8 / 99.8 | Adjuntas, 379 m |
| 4 | 26.0 | -1135, 1066 | 18.0594, -66.6289 | PR-10 (autopista) | 45.3 / 19.3 | Ponce, 331 m |
| 5 | 23.4 | -1234, 789 | 18.1012, -66.6443 | PR-10 (autopista) | 78.0 / 54.5 | Peñuelas, 575 m |
| 6 | 22.5 | 60, 292 | 18.176, -66.4405 | Ruta Panorámica Luis Muñoz Marín (primaria) | 160.6 / 138.2 | Villalba, 457 m |

Heights in the game are raised about 3.2 times over its horizontal scale, so 27% here is a real slope of about 8%.

## 3. Walking into the cities

Ring roads dipped up to 2.2 m under their city, so the edge of the city's plate stood there like a wall. `profile(pin=...)`
holds a ring road at its city's level.

| share of the city's rim higher than the hero's 0.36 m step | San Juan | Santurce | Ponce | Mayaguez |
|---|---|---|---|---|
| before | 1.81% | 8.59% | 4.92% | 24.02% |
| now | 0% | 0% | 0% | 0% |

Walks in that jammed: 10 before, 0 now.

## 4. Two smaller fixes

- Roads that bow apart and touch again 40 m on now run as one until they part for good (`_lap`). One junction had been
  laid 0.17 m off its own mesh there.
- The bot now records what holds a stuck hero.

## 5. Gates

Full run on the final build (`QA_REPORT.json`, 46.5 s, 0 script errors): **8 of 9 pass.**

| gate | result |
|---|---|
| roads as laid | PASS: 578,270 rays on 2,682 roads, 0 off, 0 covered, 0 missing |
| ground everywhere | PASS: 4,516,108 rays, 0 missing, 0 off |
| ground round the cities | PASS: 177,000 rays, 0 off |
| solids as drawn | PASS: 11,776 rays on 1,500 trees and stones, 0 off |
| walks, no falls | PASS: 480 walks, 0 fell |
| walks, none stuck | PASS: 0 of 480 |
| **city edges** | **FAIL: in 458 of 458; out 458 of 459, 1 stuck (Mayaguez)** |
| swim and back | PASS: 68 swam, 8 waded, 1 set apart (see below) |
| rescues | PASS: 0 |

- **City edges repeated 5 times on this ground: 3 pass, 2 fail**, always at (-4392.6, 277.4). A strip of Mayaguez's plate
  about 5 m wide has a 14 cm kerb, well under the 36 cm the hero can step. From 12 starts 4 cm apart, 11 cross it and one
  jams (`MAYAGUEZ_JAM.txt`). It has floor and wall contact, but the step-up does not fire. That points at the hero's
  step-up, not the roads; why it does not fire there is not known yet.
- **The swim gate passes because the test changed, not the game.** One shore point failed in every run. It is a sandbar
  whose top is exactly at sea level, so there is no dry land to return to. The bot now counts such points apart
  (`awash`: 1 of 80).

## 6. Tests

From `edon_studio/`:

```
python3 -m pytest -q tests/test_island_roads_v913.py     # 38 passed
python3 -m pytest -q tests/test_island_*.py              # 135 passed
./run_edon.sh test -q                                    # full suite; run here in 4 parallel parts: 740 passed, 0 failed, 3 skipped of 743
cd map_maker && python3 island_world.py run OUT --qa all --samples 480 --jobs 4 --tag all11    # 8 of 9 gates
```

Failing first (`FAILING_FIRST.txt`): the 4 new tests on checkpoint 2's code give 4 failed, 34 passed. Two fail by
behaviour. The other two fail only because the old function has no `pin` argument; their before numbers are the measured
ones in sections 2 and 3.

## 7. Files changed (`cb2e2bf..0d48639`: 4 files, 167 lines added, 13 removed)

- `edon_studio/map_maker/island_roads.py`: `crossings`, `profile(pin=...)`, `steepen`, `_lap`, `part`, `lay`
- `edon_studio/tests/test_island_roads_v913.py`: 4 new tests
- `edon_studio/map_maker/godot/island/qa_bot.gd`, `edon_studio/map_maker/island_play.py`: what holds a stuck hero; `awash`
- With this report: `edon_studio/map_maker/godot/isla/shots.gd` (three camera places), this folder, `ISLAND_LOOP.md`, `CLAUDE.md`

## 8. Pictures (taken on the final build)

`deepest_cut_pr10.jpg` (the 23.0 m cut), `where_the_38m_cut_was.jpg`, `edge_of_mayaguez.jpg` (the ring road and the green
strips of plate, one of which holds the jam), `on_the_motorway.jpg`, `bridge.jpg`.

## 9. Open and next

1. **The jam at Mayaguez**: find why the step-up does not fire, fix it with a test that fails first, then rerun the edge gate
   at least 10 times. The hero's controller is shared, so the Mom slice's play-test has to be rerun too.
2. **PR-10's 23.0 m cut above Ponce**: a tunnel, or a longer way down.
3. **The car (Task #75), not started**: suspension by rays, getting in and out, camera, touch controls, then a bot that drives
   the island end to end. After it: road signs with route numbers, the map and fast travel. Loop 3 closes only with these.
4. Seen in the pictures: medians end square at junctions, bright green plate strips, bare concrete round the cities (loop 4).
5. Not rerun on this ground: whether every town is still joined to the network, and slope changes along the roads.
6. Frame rate on real hardware NOT MEASURED. Tablet NOT RUN. Perfect 0 until graded by a person.
7. **All work since 12-16 exists only in this container** (commits and a bundle beside them) until a push is approved.

Roads: Overture Maps Foundation 2026-12-16.0, (c) OpenStreetMap contributors (ODbL).
