# Island loop 1: ground under every step (V9.11.1, closed 2026-12-23; local commits, not pushed)

The whole round-2 island is walkable: everything that is drawn is solid where it is drawn, the four scan cities stream in
and out round the hero, and a bot tests it. It is not pretty yet (`on_foot.jpg`, `from_the_air.jpg`): the ground is one
blurred photo, trees are plain balls, props are giant. That is what loop 2 replaces.

## Verified (measured on build p3; `QA_REPORT.json`, one combined run, 82 s, 0 script errors)

| gate | result |
|---|---|
| ground everywhere | 43510 rays, 0 missing, 0 off by more than 0.05 m (max 0.000) |
| ground round the cities | 6,048 rays, 0 missing, 0 off |
| solids as drawn | 1,500 of 19,327 things, 6,000 rays: 5,113 agree, 0 off (the rest met something nearer) |
| walks | 480 jogs: 0 fell, 0 stuck |
| city edges | in 378, out 408: 0 fell, 0 stuck (347 starts had no free spot, 125 lay at sea) |
| swimming | 74 of 74 shore points out and back (6 skipped) |
| rescues | 0 |

Regressions of the streamer in its old "anchor" mode: STREAM_TEST 141 checks, INTERIOR_TEST 13, SLICE_CHECK 10, all PASS
(`REGRESSION.txt`). Full suite with Godot: 655 passed, 0 failed, 3 skipped (`SUITE.txt`).

## Fixed, each shown failing first

- **837 buildings stood in the air and 405 were sunk** in the round-2 data; 1,303 stood on the
  highways, lamps in the lanes and in the sea. `island_seat.py` sets everything on the ground, off the roads and out of
  the water (`seat_report.json`, `FAILING_FIRST_audit.txt`).
- **5,607 of 7,917 buildings were solid up to 7.4 m from where they are drawn**: round 2 turns a box and then sizes it
  along the world's axes, which shears it. Squared up at load (`FAILING_FIRST_solids.txt`: 1,295 of 6,000 rays off before).
- **Shapes added to, or switched back on in, a physics body already in the world never became solid** in Godot 4.4.1:
  a building stayed walk-through after its city unloaded (`FAILING_FIRST_ground.txt`, 6 old bugs against the 22 checks).
- **The ground dropped 2.6 m under the hero** where the Old San Juan and Santurce plates overlapped and swapped:
  Santurce moved 60 m east and 180 m south (`boriken_anchors.py --offset`), wholly on land and clear of the other.
- **The 1 m step at every city's rim**: a sloped bank joins plate and ground.

## Open (what loop 1 does not claim)

- Roads: 31% of the road length floats and 78% is buried somewhere across its width; 50 of 77 towns are on the network.
- The ground is a 50 m grid: everything under about 60 m of real elevation is one flat shelf 8.5 m above the sea.
- Production 0: nobody but the bot has played it. Tablet NOT RUN. Perfect 0 until Steven grades.

Files: `map_maker/island_play.py`, `island_seat.py`, `island_audit.py`, `godot/island/`, tests `test_island_*_v9111.py`.
