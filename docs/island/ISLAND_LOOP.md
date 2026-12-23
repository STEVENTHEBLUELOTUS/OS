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
2. State: the repo (local commits; never pushed since 12-16) + bundles in the scratchpad `backup/`. If the container was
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
- Next: draw it (terrain, water, plants) and make it solid in Godot (`godot/island/`), then the same QA on it.
