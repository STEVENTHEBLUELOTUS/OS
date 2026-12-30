# Island loop: one seamless, playable island (Steven, 12-23; until January 6, 2027)

Steven's directive (12-23): "Work continuously until January 6, 2027 improving Edon / the game. Hill-loop nonstop …
one seamless whole-island experience — a full playable map of the entire island, not disconnected fragments." In order:
(1) seamless traversal of the whole island (no gaps, dead zones, broken transitions); (2) complete playable coverage
(terrain, textures, landmarks, collision); (3) richer, responsive gameplay across the island; (4) detailed, smooth
characters and animation; (5) continuous play-testing, fixing and re-verifying. Keep durable notes; report milestones,
evidence and gaps.

Standing rules (unchanged): no push, no spending, perfect 0 until Steven grades, tablet NOT RUN until run on one, every
number from bytes or a run (labels VERIFIED / REPORTED / NOT RUN / MISSING), every fix with a test that failed first,
Sigma's files copied and never edited.

## How a loop runs

Build -> QA (traversal bot over the whole island, play-tests, stream test) -> fix with a failing-first test -> re-run
the same QA -> full suite -> local commit + bundle -> this file updated (scoreboard row, log, next loop). A loop closes
with the numbers it measured, not with claims.

## Resume here (a fresh session, or after a usage limit)

1. Read this file's last log entry ("Next").
2. State: the repo (pushed up to `26191fd` on 12-28; later commits are local until Steven says so) + bundles in the scratchpad `backup/`. If the container was
   recycled, unpushed work is only in a bundle if one was kept elsewhere: say so before rebuilding anything.
3. Inputs: Sigma's projects (round 2 island, round 5 scan tiles, the Mom map) and the hero GLB live in the scratchpad
   (`maps/`, `mom_slice/`), not in the repo; Godot 4.4.1 in `godot/`.
4. The playable island is built, not stored (from `edon_studio/`, WORLD = the assembled world project, HERO = the hero GLB):
   - `python3 map_maker/island_seat.py WORLD/island/data/boriken_real.json seated.json --report seat_report.json`
     (everything set on the ground, off the highways and out of the water);
   - `python3 map_maker/boriken_anchors.py ... --offset santurce=60,180 --out anchors.json` made from `seated.json`
     (both San Juan cities on land and clear of each other);
   - `python3 map_maker/island_play.py build WORLD HERO OUT --island seated.json --anchors anchors.json`;
   - `python3 map_maker/island_play.py run OUT --godot GODOT --qa all --samples 480 --jobs 3 --tag qa` (the traversal QA, about
     10 minutes, parts side by side), `verify OUT/runs/qa/REPORT.json`, `shots OUT --godot GODOT`.
   The new world (loop 2 on), from the same inputs:
   - `python3 map_maker/island_terrain.py fetch GEO` (77 MB) and `build GEO TER --island boriken_real.json --anchors
     anchors.json --photo naip_island.png` (needs rasterio), `island_tiles.py TER`, `island_plants.py kinds TER`,
     `island_plants.py scatter TER`;
   - `python3 map_maker/island_world.py build WORLD HERO OUT --terrain TER --island seated.json --anchors anchors.json`, then
     `run OUT --qa all --samples 480 --jobs 4` (97 s) and `shots OUT --tag NAME`; `refresh OUT --terrain TER` after a change.
   With roads and the rebuilt cities (loops 3 and 4) the whole chain, 3.5 minutes here, is in
   `docs/evidence/island_l4/README.md`, section 9; `island_manifest.py check` says whether a build is the one that was tested.
   QA needs a screen (xvfb): Godot's `--headless` keeps no instance data, so nothing would be solid.

## Plan (loops in order; each may split)

| loop | goal | done when |
|---|---|---|
| L1 | Ground under every step: a playable island whose collision is the drawn ground (terrain, plates under the streamed cities), the hero and camera on it, and a traversal QA bot over every land cell | QA covers 100% of land cells; 0 falls through the ground; every plate edge crossed on foot; defects listed by cell |
| L2 | Terrain detail and textures (moved before the roads on 12-23): free public elevation and land cover at higher resolution, terrain painted by surface with original tiling textures (mipmapped) | no untextured land; heights re-sampled with the source credited; frame budget held |
| L3 | Roads you can use: ribbons laid on the terrain with collision, a drivable vehicle, the towns off the network joined, map + fast travel | roads floating/buried 0% within tolerance; every town reachable by road; a car crosses the island end to end in the QA |
| L4 | Landmarks and districts: forts, falls, lakes, rivers to swim, beaches; Mom's barrio and the El Roble yard on the island | each has collision and is reached by the QA |
| L5 | Gameplay across the island: errands between towns, footstep sounds per surface, street life, parkour tiers, day cycle | a bot plays an errand that crosses two towns |
| L6 | Characters and animation: the hero's cross-leg weights (proposal), sprint foot lock, more clips, NPC variety | measured fluidity and foot-slide gates; Steven's eye |

## Scoreboard

| loop | closed (UTC) | traversal QA (land cells tested / ok; falls; stuck; edges crossed) | roads floating / buried (% of samples) | towns on the road network | land empty of content (250 m cells) | walkable land / reachable (foot + swim) | full suite | commit |
|---|---|---|---|---|---|---|---|---|
| baseline (12-23) | | no collision on the terrain: not playable | 31.1 / 78.0 | 50 of 77 | 6.6% | 99.1% / 98.5% | 608 passed, 5 skipped | V9.10.5 |
| L1 | 12-23 | 43,510 ground rays 0 missing; 480 walks 0 fell 0 stuck; city edges 786 crossed, 0 fell; swim 74 of 74 | 31.1 / 78.0 (L3) | 50 of 77 (L3) | 6.6% | 98.0% / 98.5% | 655 passed, 3 skipped | 40ce22d + close-out |
| L2 | 12-23 | 4,508,452 ground rays (every triangle) 0 missing 0 off; 480 walks 0 fell 0 stuck; city edges 1,255 crossed, 0 stuck; swim 74 + 5 waded of 79 | none yet (L3) | none yet (L3) | plants everywhere; buildings only in 4 cities (L4) | 100% / 97.99% on foot, 100% with swimming | 688 passed, 3 skipped | 044e756 + close-out |
| L3 (checkpoint 3; open: the car) | | 4,516,108 ground rays 0 off; 480 walks 0 fell 0 stuck; city edges 916 of 917 crossed, 1 stuck in 2 of 5 runs; swim 68 + 8 waded | 0 / 0 (578,270 rays) | not recounted | as L2 | as L2, not recounted | 740 passed, 3 skipped | 0d48639, pushed 12-28 |
| L4 (first milestone: architecture) | 12-30 | the same rays and walks, 0 off, 0 fell, 0 stuck; city edges 900 crossed, 8 blocked by trees, 0 stuck; 6,773 of 6,773 house doors reached; swim 68 + 8 waded | 0 / 0 (578,270 rays) | not recounted | as L2; the 7,490 houses of the four cities rebuilt | as L2, not recounted | 929 passed, 3 skipped | 9f1a5c0, 2513d88 + reports, local |

Baseline from `map_maker/island_audit.py` on Sigma's round-2 island data (30.99 km² of land at 0.06 scale, heights
x3.2, a 230 x 96 terrain grid of ~50 m cells): the drawn island has no collision; the 116 km of highways are drawn under
the ground at 78% of their samples and over a gap at 31% (max 24 m) because they follow point heights and the terrain
is 50 m coarse; the network splits into 3 parts; 1,307 of 7,917 buildings and 2,741 of 4,134 street lamps stand on a
highway; many trees and buildings float or sink. The four scan-tile cities cover 1.24% of the land.

## Log

### L1 (started 12-23 21:10 UTC)
- Plan: collision built from the exact triangles the island draws, in chunks; the same "give way" under a shown city tile
  that the drawn island already does, applied to collision; plate collision for the tiles; the Mom slice's hero, camera
  and controls; the traversal bot (`--island-qa`).
- Closed 12-23: 8 of 8 gates in one combined run (`docs/evidence/island_l1/README.md`). What it showed: the diorama can be
  walked, but its ground, trees and props cannot be made good at walking height, and its heights are not the island's.
- Change of plan: the terrain (was L3) comes before the roads (was L2), because roads, buildings and trees all stand on it.

### L2 (started 12-23 22:40 UTC): the real ground
- `island_terrain.py`: 4 m grid of Puerto Rico, Vieques and Culebra from USGS 3DEP and ESA WorldCover (77 MB, free): coast,
  beaches, 83 lakes, 79 rivers traced from the elevation, level pads for the cities and 54 towns, a surface per cell;
  99.5% of the land under 46 degrees. Builds in 13 s from cached sources.
- Closed 12-23: 8 of 8 gates in one run on the new ground (`docs/evidence/island_l2/README.md`). 13 ground tiles, 21 plants,
  sea, 125 rivers, 92 lakes, sky; the hero's step-up rebuilt; loop 1's scene and the streamer's tests still pass.

### L3 (started 12-23 23:10 UTC): roads and a car
- Source fetched: every road segment of Puerto Rico (295,439) from Overture Maps 2026-12-16 (OpenStreetMap, ODbL), 43 MB by
  range requests. At 0.06 scale the motorway-to-tertiary lines are 596 km with both carriageways: parallel lines merge.
- Plan: `island_roads.py` turns the lines into one network at game scale (merged carriageways, junctions, every town
  joined), lays it on the terrain clear of rivers and lakes, grades the ground to it, bridges the rivers, and paints it in
  the ground shader so the road is the ground that is solid; then lane markings, guard rails and route signs; a car with
  its own physics, enter and exit; the map and fast travel. Also from loop 2: rivers seen from the air, plate rims.
- QA: every town reached by road; a car crosses the island end to end; the ground gates again.
- Checkpoint 1 (12-23, local commit): the network is in the ground (`island_terrain.py build ... --roads roads.npz`). 2,002
  junctions, 2,840 roads, 363.2 km (motorway 37.4, primary 91.4, tertiary 234.5); a ring road round each scan city; roads
  that would leave the ground by over 5 m climb in hairpins (205); 0 crossings without a junction; steepest 15.7 / 23.7 /
  30.4%; ground over a pavement at 0 of 457,200 samples (1 m apart); 349 bridges, 10.2 km. Walkable 100%, on foot 97.99%.
  A bug of loop 2 found on the way: the cities' pads lay 5 m off their plates (half a give-way cell); now read from the
  plate's own outline (`docs/evidence/island_l3/pad_shift_failing_first.txt`). Old San Juan is moved 150 m north so San Juan
  bay opens to the sea; the cities' long street tails are left off (`--strip-reach 12`): the island's roads run there now.
- Checkpoint 2 (12-24, cb2e2bf): the roads as built things: pavement, gravel, bridges, rails, junctions, markings, route
  numbers and names; every station checked by rays.
- Checkpoint 3 (12-28, 0d48639; `docs/evidence/island_l3/README.md`): false crossings 7,451 -> 3; ring roads level with their
  cities (walks in: 10 stuck -> 0); the 38 m cut that caused is gone (deepest now 23.0 m, PR-10 above Ponce; 423 m of road
  cut over 10 m, 842 at checkpoint 2). 740 tests pass. 8 of 9 gates: one walk out of Mayaguez jams on a 14 cm kerb in 2 of
  5 runs, at (-4392.6, 277.4).
- Next: that jam (the hero's step-up does not fire; `MAYAGUEZ_JAM.txt`), then the car, road signs, the map and fast travel.
  (The jam is gone since loop 4; the rest is still open.)

### L4, first milestone (12-30): the kerb jam, then the four cities' buildings
Steven's assignment of 12-30 (through Lumen): fix the jam failing-first, then one architecture pass: a representative block of
Mayaguez in detail, then the same rules over the cities where every check holds. Criteria frozen before any code
(`docs/evidence/island_l4/CRITERIA.md`), three helpers with files of their own, reviewed before their work was taken in.
- The jam: resting against a kerb, the hero took the kerb itself for a ceiling. The first fix cured that kerb and made new jams
  where something stands close behind; the second one holds at every start tried (`KERB_FIX.txt`).
- The scale: the old facades had doors 0.35 x 0.55 m and storeys of 1.5 m beside a hero of 1.80 m. Every house is generated
  again from its own footprint: 12 kinds of building, 11 kinds of roof, doors of a person's size (they do not open yet), porches, balconies,
  awnings, yards, trees and lamps; the bare pads round the cities are green.
- Found on the way: solid corners must lie on the grid a float32 keeps far from the world's middle (the hero was thrown
  sideways, up to 0.70 m in one tick); Old San Juan had stood inside a ring of walls 16.5 m high since loop 2.
- An independent reviewer read the work and found twelve things, all real, none in a building; most were in what was written
  about the checker. Corrected in `9f1a5c0`; the list is at the end of `CRITERIA.md`.
- Closed 12-30: 9 of 9 gates, 6,773 of 6,773 doors, 756 of 756 kerbs, ten edge runs in a row; built again from its sources, the
  same files came out (`docs/evidence/island_l4/README.md`). Not met: parked cars (criterion A6). 1 of 120 random street views is
  0.7% over the triangle budget; the 20 fixed ones are inside it.
- Two zips for the Council, tried out from empty folders: that found a missing file in the first one and a fault in the test
  runner with relative folders (fixed). From the zips the island is built again without a difference.
- Next: parked cars at the new scale and the car to drive (Task L3); the frame rate on a real phone or PC (never measured: this
  machine draws in software); PR-10's 23 m cut above Ponce; the city hall of Mayaguez, missing from the scan; the blank walls.
