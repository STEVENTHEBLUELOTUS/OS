# Island loop 4, first milestone: four cities at a person's scale (V9.14, 2026-12-30)

Code commits `6ca413b`, `76bfa53`, `d6431d3` and `9f1a5c0`, which made the build and its manifest; `2513d88` then repaired the test
runner only, no file of the game. Branch `claude/edon-runner-packager-setup-u9923k`. **On this machine only, not pushed**; the last
push is `26191fd` (12-28). Rollback: tag `baseline-l3c-26191fd`; or `EDON_EXTERIOR=v2`, which gives the old buildings, trees and cars back.

**Result.** The kerb jam at Mayagüez is fixed. Mayagüez first, then Ponce, Old San Juan and Santurce are rebuilt: 7,490 houses,
each from its own footprint, with doors and storeys made for a hero of 1.80 m. All 9 gates of the island pass, the bot
reaches all 6,773 house doors, and the full suite is at 929 passed, 0 failed, 3 skipped of 932.

**Not measured:** the frame rate. This machine draws in software, so only counts are given. **Tablet: NOT RUN. Perfect: 0** until Steven grades.
**Not done:** the parked cars are missing from the new cities (criterion A6), the doors do not open, and there is no car to drive yet.

## 1. Pictures (Godot 4.4.1, the same cameras before and after)

| file | what |
|---|---|
| `before_after_mayaguez.jpg` | the representative block and its quarter, from the street and from the air |
| `before_after_cities.jpg` | Ponce, Old San Juan, Santurce |
| `ring_old_san_juan.jpg` | the wall that stood round Old San Juan since loop 2, and without it |
| `block_godot_blender.jpg` | the block in the game, and its GLB alone in Blender 4.0.2 with the same cameras |

## 2. The kerb jam

Resting against a kerb, the hero overlapped it by a millimetre and took the kerb itself for a ceiling, so the step was refused.
My first fix (`6ca413b`) cured that kerb and made new jams elsewhere; a second worker's gate found them. Neither was ever pushed.

| starts that jam | before (`26191fd`) | first fix (`6ca413b`) | now |
|---|---|---|---|
| Mayagüez's south kerb, 300 starts 1 cm apart | 5 | 0 | 0 |
| 444 kerbs with something close behind the hero | 5 | 99 | 0 |
| 36,000 starts round the four cities' rims | 20 | 49 | 0 |
| the new gate `kerb`, 756 starts | 44 | 103 | 0 |

Failing first: `tests/test_island_kerb_v914.py` gives 2 failed on the old code, 1 on the first fix, 0 now. Cause, runs and the
correction are in `KERB_FIX.txt`. **Ten edge runs in a row on the new cities: 10 of 10 pass**, each with 449 ways in and 451 ways
out crossed, 0 stuck, 8 ways in blocked by a tree trunk. They were run before I changed the entrance gate's script; nothing else in
the final build differs from the one they ran on (section 9).

## 3. The buildings

| | before | now |
|---|---|---|
| doors | 0.35 × 0.55 m, knee-high to the hero | openings 0.86 to 1.03 m wide and 2.00 to 2.71 m high, the light over the door included |
| storeys | 1.47, 1.54 or 1.88 m | 2.20 m or more; the median in each city is 2.77 to 2.92 m |
| facades | ten pictures shared by all houses | 12 kinds of building, 11 kinds of roof, 32 tiles in 55 paints |
| street level | a band of shop fronts | doors of six kinds, steps, porches, balconies, awnings, brows, bars, yards, 670 lamps, 1,766 trees and shrubs (1,086 with a solid trunk) |
| round the city | a bare grey pad with a straight edge | grass, thicket and dirt on 9,783 cells of 4 m, 400 trees, 1,109 bushes |

| | Mayagüez | Ponce | Old San Juan | Santurce |
|---|---|---|---|---|
| houses | 2,101 | 2,352 | 1,232 | 1,805 |
| street doors | 1,951 | 2,174 | 1,088 | 1,560 |
| names on walls | 35 | 17 | 108 | 131 |
| porches / terraces / balconies | 257 / 68 / 456 | 236 / 72 / 543 | 32 / 21 / 340 | 80 / 40 / 226 |
| kinds of building / of roof | 9 / 10 | 8 / 11 | 12 / 10 | 9 / 9 |
| the commonest kind's share | 41% | 40% | 30% | 46% |
| houses that look like their nearest neighbour | 0 | 0 | 5 | 0 |
| triangles: walls and roofs / relief / railings / solid | 139,520 / 209,295 / 6,512 / 52,907 | 151,871 / 233,793 / 6,664 / 56,387 | 89,704 / 197,391 / 4,764 / 31,302 | 141,926 / 166,402 / 4,676 / 50,547 |
| footprint off the map by at most | 4.0 cm | 4.3 cm | 4.4 cm | 4.4 cm |
| houses without any window | 341 | 321 | 264 | 418 |

**Sources.** Footprints, names and streets are OpenStreetMap's (ODbL), roof and ground colours are read from USGS photographs
(public domain), and the 32 facade tiles are drawn by a program (`island_casas_tiles.py`). No photograph, bought or generated
picture is in them. Which kind of house stands where is a rule plus chance with a fixed seed, not a survey. The research
behind the kinds is `FACHADAS.md`: web search only, no page opened, no photograph seen; colours and shares are judgement.

**Heights.** Mayagüez's and Ponce's are placeholders in the map (all but two in each), so the kind of house sets the storeys. In
Old San Juan 852 heights are counts of levels, so a level is a storey one can stand in. Santurce's are kept, 142 of them moved by
1.6 cm (one by 3.2) so that two roofs side by side do not flicker; 374 houses lower than 2.2 m were raised to one storey of 2.75 m.

## 4. Gates on the final build

`qa_nine_gates.json`, `qa_entrances.json`, `qa_kerb.json`; Godot 4.4.1, 0 script errors in all.

| gate | result |
|---|---|
| solids as drawn | PASS: 11,776 rays on 1,500 trees and stones, 0 off |
| roads as laid | PASS: 578,270 rays on 2,682 roads, 0 off |
| ground everywhere | PASS: 4,516,108 rays, 0 missing, 0 off |
| ground round the cities | PASS: 177,000 rays, 0 off |
| walks, no falls / none stuck | PASS: 480 walks, 0 fell, 0 stuck |
| city edges | PASS: in 449, out 451, 0 stuck; 8 ways in blocked by tree trunks |
| swim and back | PASS: 68 swam, 8 waded, 1 sandbar set apart as in loop 3 |
| rescues | PASS: 0 |
| entrances (`casas`) | PASS: 6,773 of 6,773 doors reached and left, 0 fell, 0 thrown, 0 held; 13,546 walks along walls, 0 jammed, 0 fell, 537 with a thing in the way; 20,319 rays at walls, 0 off by more than 1.2 mm; 1,086 trees, 0 off |
| kerbs (`kerb`) | PASS: 756 of 756 |

**The entrance gate failed the first time** on the four cities (`qa_entrances_first_run.json`): 1 jam in 13,546 walks. A lamp pole
8.5 cm wide stood between the gate's three rays, so the gate took it for a jam. I changed the gate, not the city: a walk that ends
early is looked at again with nine rays. That excused too much, as the reviewer showed: a jam in thin air with a lamp a metre
farther on, even a fall. Now only a thing where the walk ended excuses it, such walks are counted apart, and nothing excuses a
fall (`tests/test_island_entradas_v914.py`: 5 failed before, 5 pass now). The numbers above are from the corrected gate.

## 5. The criteria, one by one

They are in `CRITERIA.md`, written before the code. Git cannot prove that order: the file first entered it together with the code
(`76bfa53`, 16:43). What there is: the copies the two workers were given carry the time 10:57 and are byte for byte that file. What
I had to correct is listed at its end.

| | | |
|---|---|---|
| A1 kerb jam | met | section 2; the Mom slice's one failing check (`clip_floors`, 0.5706) is the same as before the change |
| A2 human scale | met | section 3. Heights are of the opening; the leaves alone are 1.96 to 2.16 m on a 2.7 m storey. The narrowest panel as drawn is 0.845 m, 5 mm under, inside the checker's tolerance |
| A3 sound geometry | met | 1,352,518 triangles looked at: none without area, none facing in, no flicker seen, nothing through a neighbour. Two pairs of footprints overlap in the map itself |
| A4 true to the plan | met with changes | all footprints within 4.4 cm, none added; heights as in section 3 |
| A5 variety | met | |
| A6 landmarks and plazas | **not met as written** | names, cathedral and plazas stand. But the old trees and lamps are replaced and **the parked cars are missing**: at the old scale a car was 1.16 m long and 20 cm high. A statue of Colón in Mayagüez and in Old San Juan and a fountain in the Plaza de Armas are new, simple shapes |
| A7 on the ground | met | every wall reaches the plate; what is drawn within reach is solid to 5 cm |
| A8 walkable | met | section 4 |
| A9 budgets | met at the 20 fixed cameras | but 1 of 120 random street views is 0.7% over in triangles (section 6) |
| A10 streaming | met, barely | longest build slice 11.86 ms of 12 allowed, in Sigma's part of the build; mine take 8.24 ms at most |
| A11 rollback | met | `EDON_EXTERIOR=v2` runs the old script, unchanged since `26191fd` |
| A12 no regressions | met | 929 passed, 0 failed, 3 skipped of 932; loop 1's world: stream test 141, slice check 10, interior test 13 checks, all pass |

## 6. Draw calls, triangles, memory

At most 160 draws and 400,000 triangles in a street, 200 and 500,000 from the air. 0 of 20 cameras are over (`cameras.json`).
Counts from software rendering: **not a frame rate, and nothing about a tablet.** Buffers of a city: 17.2 to 22.8 MB of 24 allowed, as
the game keeps them (indices of two bytes). Counted with four bytes, as the checker first did, Ponce's are 25.1 MB and over.

| camera | draws before → now | triangles before → now |
|---|---|---|
| ponce calle (street) | 87 → 72 | 217,728 → 274,783 |
| ponce desde el aire (air) | 71 → 72 | 182,837 → 236,283 |
| borde de mayaguez (street) | 66 → 63 | 248,464 → 301,725 |
| maya calle hotel (street) | 89 → 79 | 275,915 → 343,701 |
| maya catedral (street) | 91 → 79 | 268,105 → 322,087 |
| maya calle farmacia (street) | 89 → 79 | 278,055 → 321,150 |
| maya calle casita (street) | 81 → 74 | 267,673 → 374,779 |
| maya calle plaza (street) | 73 → 68 | 255,935 → 347,769 |
| maya barrio calle (street) | 73 → 73 | 294,067 → 376,904 |
| maya manzana aire (air) | 93 → 74 | 282,465 → 358,070 |
| maya plaza aire (air) | 96 → 74 | 243,959 → 290,213 |
| maya barrio aire (air) | 86 → 75 | 301,926 → 326,767 |
| maya ciudad aire (air) | 75 → 76 | 366,497 → 423,797 |
| ponce calle libre (street) | 103 → 95 | 227,749 → 260,859 |
| ponce aire (air) | 96 → 89 | 240,240 → 325,121 |
| viejo san juan calle (street) | 93 → 81 | 163,484 → 233,656 |
| viejo san juan aire (air) | 97 → 67 | 153,029 → 258,110 |
| santurce calle (street) | 116 → 99 | 261,798 → 229,965 |
| santurce aire (air) | 76 → 74 | 232,415 → 275,191 |
| maya plaza (street) | new view → 83 | new view → 324,520 |

Against before, draws went down in 16 of 19 views (up by 1 in 2), and triangles went up in 18 of 19 (−12% to +69%). Texture memory: +8 to 9 MB with one city loaded, +22 MB with
Old San Juan and Santurce loaded together; buffers +11 to 13 MB and +16 MB. A city builds in 399 to 655 ms of work spread over
frames (the old one took 524 to 781 ms; `slices.json`, three runs alone).

**120 more street views at random places** (96 in Mayagüez, 8 in each other city; `random_views.json`): 47 to 112 draws. **One of
them, in Mayagüez, is over the triangle budget: 402,745, 0.7% too many**, and a second one is 549 under it. The middle one of the 96
draws 300,534. The criterion speaks of the fixed cameras, so I left it; the lever is the distance `near_m`.

## 7. Who checked what

- `island_casas_check.py` was written by a worker who had not seen the generator. Ten checks on the baked files: PASS on all four
  cities (`check_<city>.json`). **I changed it afterwards, and without those changes only Mayagüez would pass**: what the older
  checker says of the other three, and every rule as it is now, is in `CRITERIA.md`.
- Rules taken out or loosened one at a time: 38 of 38 of the generator's and 33 of 33 of the checker's make a test fail
  (`RULES_TAKEN_OUT.txt`).
- The block as a GLB: Khronos validator 0 errors, 0 warnings; Blender 4.0.2 finds the same 1,907 triangles, none without area,
  none against its normal.
- **An independent reviewer read the last change (`d6431d3`) and found twelve things, all of them real.** No fault in a building; most
  were in what I had written about the checker. My list of its changes was wrong in five places; it let a hole in a porch's side
  pass where a lower roof ends; a real 1.65 m could have become 30 m; the entrance gate excused too much (section 4); the
  manifest's `check` said SAME about things it had not been shown; the GLB of a block took some walls of the houses next door (not
  in the block above). Each was reproduced; where code was wrong it was fixed with a test that failed first, and then the whole
  island was built and tested again.
  While fixing I found one more: a wall hanging over the house next door went unseen. None of the four cities has one.

## 8. Faults found on the way

- **Old San Juan stood inside a ring of walls 16.5 m high**, drawn but not solid, in every build since loop 2, and none of my
  earlier reports said so. When the cities were set on the new ground, the depth of the plate's edge kept its old value.
- **The hero was thrown sideways** at walls more than 4,096 m from the world's middle (25 times, up to **0.70 m** in one tick). I
  first reported 2.75 m to Steven; that was the sum of four runs' largest, not one throw. The new cities' solids lie on a grid that
  cures it. The old buildings (`v2`) are not on that grid and still have the fault.
- Railings seen from far were black-and-white noise; they now fade to their mean colour.

## 9. Replay

All of it was built again from the source files, into empty folders, with the commands below (3 min 20 s). Of 313 files 312 came out
the same as in the build before it, on which the ten edge runs were made; the other one is `isla/qa_casas.gd`, the entrance gate's
script, which I had changed. The nine gates, the entrances and the kerbs were then run on the new build. The pictures, camera counts
and loading times are from an earlier build with the same game files, but for that script, one data file only loop 1's scene reads,
and a recorded hash in the head of each city.
`MANIFEST.json` lists every file of the project and of the terrain folder with size and SHA-256, the inputs, the tools' versions and
what is not in the repository. From `edon_studio/map_maker/`; WORLD is Sigma's assembled project, GEO the downloaded maps (their
SHA-256 as of 12-23: `MAPS_SHA256.txt`; check them, a later download may differ):

```
python3 island_terrain.py fetch GEO && python3 island_roads.py fetch GEO && python3 island_roads.py lines GEO
python3 island_terrain.py build GEO TER --island WORLD/island/data/boriken_real.json --anchors anchors_r12.json \
        --photo WORLD/island/textures/naip_island.png --roads GEO/roads.npz        # needs rasterio (here 1.5.2, with numpy 2.5.5)
python3 island_tiles.py TER && python3 island_plants.py kinds TER && python3 island_plants.py scatter TER
python3 island_world.py build WORLD hero.glb OUT --terrain TER --island boriken_seated.json --anchors anchors_r12.json
python3 island_casas_tiles.py TER
python3 island_casas.py bake OUT/project/data TER --tiles mayaguez,ponce,vsj,santurce
python3 island_casas.py rim  OUT/project/data TER --tiles mayaguez,ponce,vsj,santurce
python3 island_world.py refresh OUT --terrain TER
python3 island_world.py run OUT --qa all --samples 480 --jobs 4 --tag all                             # nine gates; then --qa casas, --qa kerb
python3 island_manifest.py check OUT ../../docs/evidence/island_l4/MANIFEST.json --terrain TER --input hero=hero.glb \
        --input anchors=anchors_r12.json --input island=boriken_seated.json --input roads=GEO/roads.npz --input world=WORLD
python3 island_casas_check.py TER mayaguez --scan OUT/project/data/mayaguez_scan.json --anchors OUT/project/data/anchors_isla.json --tiles TER/isla_casas_tiles.json
```

`check` ends with SAME, with the list of what differs, or with what it was not shown. Run it after the first `run`: Godot writes
three files when it imports the hero.

**Two zips for the Council**, not in the repository:

| zip | holds | MB | SHA-256 |
|---|---|---|---|
| `boriken_island_l4_build.zip` | the game, its terrain arrays, the manifest | 253 | `3fb8de6f43cc4578edfc3ae0cceb554a2da7550a9d9eabec5140db0769a33bc3` |
| `boriken_island_l4_inputs.zip` | WORLD, GEO, the anchors, the seated island | 222 | `57e55caaac982824252a8458554e7304b8251c92288f7478f949c5cf1bf1fc9e` |

I unpacked both into empty folders and used them as their READ_ME says. That found two faults of mine:

- The first inputs zip lacked WORLD's `PROVENANCE.json`, and the build stopped at its fourth step. It is in now; from the second
  zip and the hero in the first the island was built again in 3 minutes: 318 things looked at, inputs included, 0 differ.
- Given a relative folder (`run .`), the gates ran, but Godot wrote their report inside the game and the runner said "no report".
  Fixed (`tests/test_island_runner_v914.py`: 6 failed before, 6 pass now). The game from the
  first zip passes the kerb gate (756 of 756), and nothing in it differs from the manifest after that run.

In an Android export the raw files in `isla/ter/` must be named in the export filter, or the island is empty.

## 10. Doubts, and what comes next

- **Frame rate on real hardware: never measured.** More triangles than before; if a phone struggles, `near_m` (90 m) is the first thing to turn.
- Parked cars at the new scale, and the car to drive. PR-10's 23 m cut above Ponce is still there.
- The reviewer did not run the game or look at the pictures, and nobody but me has read the fixes made after the review.
- About one house in six has no window (back houses and walls too close to a neighbour); a few fronts are still blank.
- Kinds and colours are judgement: Steven's eye decides. The city hall of Mayagüez (1926) is missing from the map data; I did not add it.
- The checker looks at a wall every 30 cm: a narrower crack shows only by luck. The generator's own tests look for cracks.
- Beside some roll-up gates there are gaps of 2 to 5 mm.
- Old San Juan stands 150 m and Santurce 190 m from their true places: moved in loops 1 and 3 so that neither lies in the water or in the other.
