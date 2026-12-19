# V9.10.2: street life kept on the plates, exterior v2, enterable interiors, a locomotion test (local commit, not pushed)

2026-12-19. Steven's 12-19 assignment to Ezra: perfect the Map Maker (characters, buildings, interiors, exteriors), test
the rigged walk / run / jump / ride / swim clips, verify the upgrades with evidence. Base: V9.10.1 (6e85fce, a local
commit, not pushed; the remote is at ac81796). This commit is local too: nothing is pushed without Steven's explicit OK.

Labels: **VERIFIED** = measured here, with the log or file in this folder; **REPORTED** = someone else's number, not
checked here; **NOT RUN**; **MISSING** = the file is not in this container. Missing files are named, never invented.
The plan and model shown in Steven's UI are recorded in the chat report, not here, because model names stay out of
committed files. They cannot be checked from inside the container: REPORTED.

## 0. Summary

| Item | Result | Label |
|---|---|---|
| Full test suite | **495 passed** in 194 s (V9.10.1: 460; 35 new tests) | VERIFIED `logs/pytest_full.txt` |
| Street life on the plates | **0 permanently missing** of 7,932 roads, 960 trees, 321 cars, 227 lamps. Viejo San Juan keeps 240 of 240 trees and 2,541 of 2,541 road segments; V9.10.1 kept 48 and 1,808. **New look defect:** the plates now reach out of every city along its roads as green strips, some of them over the sea (section 2) | VERIFIED, every stream run; the look is for Steven to grade |
| Streamer work, worst frame (4 ms slices) | development run: exterior v2 **15.64 ms** (6 frames over 8 ms), Sigma's exterior **11.45 ms** (8), V9.10.1 re-run in the same session **15.77 ms** (8). End-to-end run: v2 13.48 ms (15), Sigma's exterior 16.71 ms (10). The run-to-run noise is larger than the differences | VERIFIED; streamer script time, not whole frames, not a tablet |
| Sliced builds = one-call builds | 4 of 4 tiles identical, exterior included | VERIFIED `logs/slice_check_final.log` |
| Exterior v2 | every wall faces out; no wall smeared across atlas cells; 0 roofs facing down; one door per building on the wall nearest a road; OSM signs; collision | VERIFIED counts + renders |
| Interiors | Ponce's Parque de Bombas entered and left: 0 overlaps, 0 camera clipping, both moves at full black, upper floor reached, at most 0.9% near-white | VERIFIED `logs/interior_test_final.log` |
| Locomotion, Sigma's playtest hero | jump PASS; Jog PASS; walk and sprint FAIL on foot slide; ride and swim FAIL where the playtest places the hero and **PASS** once it is placed as the test says; 12/12 transitions | VERIFIED |
| Locomotion, 32 of Steven's 76 game builds | Jog and Jump PASS 32/32; walk and sprint foot slide FAIL 32/32; 384/384 transitions | VERIFIED |
| AgentGPT's Meshy clips (walk / run / jump / ride / swim) | not in this container | MISSING; their numbers REPORTED |
| Sigma's 138 animals | 138 repaired copies, Khronos 0 errors 0 warnings on each, drawn geometry identical | VERIFIED |

## 1. What changed

| File | Change |
|---|---|
| `edon_studio/map_maker/plate_trim.py` | `load_street()`, `Plate(street=...)`: the plate also covers every street item (each item's hull grown by `STREET_MARGIN` 0.5 scan units); `StreetDumpRefused` for a dump that does not match the scan. `street=None` gives the V9.10.1 plate. |
| `edon_studio/map_maker/boriken_anchors.py` | `--street DUMP_DIR` (the Python `anchors(street_dir=None)` default gives V9.10.1). |
| `edon_studio/map_maker/assemble_world.py` | `anchors PROJECT ANCHORS`: puts new anchors into a built project and records whether they carry street blocks (a rollback to the first pass's anchors is recorded as such). The new scripts are copied in. |
| `edon_studio/map_maker/godot/world.gd` | `--street-dump DIR`, `--exterior sigma\|v2` (default v2), `--interior-test TILE`, the retention line, the three longest slices per build with their step names. |
| `edon_studio/map_maker/godot/scan_tile_node.gd` | Step labels on every slice. One mesh read-back per slice, cached for the exterior. Plate tests in steps of 256 vertices. Plate mesh in surfaces of at most 24,576 vertices. Sigma's scan-file parse gets a slice of its own. Sigma's `scan_tile_sliced` text is untouched: the copy check passes (`sliced copy ok true`). |
| `edon_studio/map_maker/godot/tile_streamer.gd` | `exterior` (`"sigma"` is the default and the rollback; `"v2"`). The exterior script is compiled at setup, not inside the first build. |
| `edon_studio/map_maker/godot/exterior_v2.gd` (new) | Exterior v2 (section 4). |
| `edon_studio/map_maker/godot/interior_cell.gd` (new) | Interior cell builder and `InteriorPortal` (section 5). |
| `edon_studio/map_maker/godot/interior_test.gd` (new) | The walk-in test (section 5). |
| `edon_studio/map_maker/run_world.sh` | Two-pass plates, stream tests with v2 and with Sigma's exterior, the slice check, the interior test. |
| `edon_studio/acceptance/locomotion_test.py`, `locomotion_gates.json` (new) | The locomotion test, gates v2 (v1 kept in the file) (section 6). |
| `edon_studio/acceptance/glb_normal_repair.py` (new) | Per-asset repair or quarantine of GLB copies (section 8). |
| Tests (new) | `test_plate_street_v9102.py` (8), `test_locomotion_v9102.py` (12), `test_glb_normal_repair_v9102.py` (6), `test_map_godot_v9102.py` (9: script pins; the 6 that pin `scan_tile_node.gd`, `world.gd` and `tile_streamer.gd` fail on V9.10.1's copies). |

Sigma's files are not edited. The playtest fixes in section 6 are proposals for Sigma.

## 2. Street life kept (the Viejo San Juan tradeoff)

V9.10.1 trimmed each plate to 3.0 scan units around the buildings and dropped any street item not wholly on it.
Viejo San Juan kept 48 of 240 trees and 1,808 of 2,541 road segments (71%).

V9.10.2 builds the plates in two passes (`run_world.sh`):
1. Godot builds every tile with V9.10.1's anchors and writes out each road, tree, car and lamp vertex that Sigma's
   `scan_tile()` placed (`world.gd --street-dump DIR`: float32 files; SHA-256 values in `measurements/street_dump.json`).
2. `boriken_anchors.py --street DIR` adds the ground under every item to the plate (each item's hull, grown by 0.5
   scan units). `assemble_world.py anchors` puts the new anchors into the project, and `verify` passes.

The trim itself is unchanged, so retention is measured, not assumed. Per tile, kept of built:

| Tile | V9.10.1 roads | Now | V9.10.1 trees | Now | Cars now (V9.10.1) | Lamps now (V9.10.1) | Plate share of round 5's slab | Pieces | Plate triangles |
|---|---|---|---|---|---|---|---|---|---|
| Viejo San Juan | 1,808 of 2,541 | **2,541 of 2,541** | 48 of 240 | **240 of 240** | 55 of 55 (40) | 40 of 40 (29) | 22.7% → 28.3% | 4 → 76 | 19,396 → 25,406 |
| Santurce | 2,129 of 2,791 | **2,791 of 2,791** | 133 of 240 | **240 of 240** | 74 of 74 (60) | 55 of 55 (45) | 45.6% → 53.3% | 1 → 4 | 30,158 → 35,758 |
| Ponce | 475 of 805 | **805 of 805** | 227 of 240 | **240 of 240** | 99 of 99 (81) | 69 of 69 (54) | 48.8% → 56.2% | 1 → 1 | 31,908 → 38,492 |
| Mayagüez | 1,261 of 1,795 | **1,795 of 1,795** | 147 of 240 | **240 of 240** | 93 of 93 (75) | 63 of 63 (45) | 46.2% → 57.2% | 3 → 2 | 30,390 → 39,834 |

- 0 building vertices fall outside the plate on every tile.
- On Viejo San Juan, 2 of 31,536 street points fell between the distance field's samples: 2 plate corners were raised to
  cover them. 0 points are off the plate (`measurements/anchors_street_summary.json`).
- The island gives way under the larger plates. Instances hidden while a tile is shown: Mayagüez 247 (V9.10.1: 169),
  Ponce 333 (236), Viejo San Juan 19 (0), Santurce 167 (146). They are restored exactly when the tile hides
  (stream test checks).

**New look defect (for Steven to grade).** Sigma's scan tiles carry roads that run out of town, past the city
blocks. At quarter scale on the round-2 island, several of those roads land on the island's sea: south of Ponce,
south-west of Santurce, west of Mayagüez and east of Viejo San Juan. Keeping them means the plate follows them, so every
city now has green strips of ground reaching out along its roads, some over the water.
- Same cameras, V9.10.1 vs V9.10.2: `visual/tiles_v9101_vs_v9102.jpg`. Ponce up close: `visual/w06_ponce_tile_v9102.jpg`.
- Plates from above: `visual/plates_street_preview.jpg` (light = V9.10.1 plate, dark = added for street life, yellow =
  street vertices).
- The street-level camera (`visual/w10_ponce_street_v9102.jpg`) has them out of view.

Three ways forward, for Steven to choose:
1. Keep the strips. Every street item is kept, and the city edges look like this.
2. Clip at the island's coast. Keep street items over the island's land; count the ones over its sea as dropped by
   geography, reported separately from trimming. Not built yet.
3. Roll back to V9.10.1's plates, which keep 48 of 240 trees in Viejo San Juan. In a world built by `run_world.sh`:
   `python3 -I map_maker/assemble_world.py anchors OUT/project OUT/anchors.json` (the first pass's anchors; the
   provenance records the swap and the old file's SHA-256).

**AgentGPT's flag, streamed-out vs permanently missing.** The stream test reports the two separately.
- *Permanently missing* = trimmed and never shown. It is 0 of every kind on every tile, in all 12 V9.10.2 stream runs
  here (v2, Sigma's exterior, one-frame builds, the end-to-end run).
- *Streamed out* = tiles not shown at a stop. They are freed whole and come back whole when shown (the `at` lines in
  each log).

## 3. Frame budget

**What the number is.** "Streamer work" is the time the streamer's own code spends in one frame. It is measured on
this container's software renderer (llvmpipe, under xvfb).
- It is **not** whole-frame time. Whole frames here take a median of about 150 ms because the GPU is software, and the
  frame-part lines in the logs cannot separate the parts on llvmpipe.
- Nothing here measures a tablet: **NOT RUN**. AgentGPT's flag (12.43 ms is not tablet frame time) is right.

**Noise.** Timing varies widely between runs on this machine. The same slice (the start of Sigma's `scan_tile()`,
which parses the scan file in one call) measured 7.0 to 16.7 ms across runs.

| Run (same machine, 12-19) | Exterior | Worst frame | Frames over 8 ms | Frames | Checks |
|---|---|---|---|---|---|
| V9.10.1's project, re-run today | Sigma's | 15.77 ms | 8 | 701 | 107 PASS |
| V9.10.2 | v2 | **15.64 ms** | **6** | 1,149 | 124 PASS |
| V9.10.2 | Sigma's (streamer default, rollback) | **11.45 ms** | 8 | 820 | 124 PASS |
| V9.10.1 as recorded on 12-17 | Sigma's | 12.43 ms | 10 | | |

**Where the time goes.** In the final v2 run, every slice longer than 7.5 ms is inside Sigma's `scan_tile()`, which
the copy rule keeps whole: `scan_tile_sliced()` is Sigma's text plus 12 yield lines. The longest listed slice in
V9.10.2's own steps is 6.96 ms (Mayagüez, exterior walls mesh to collision). Each build line in the logs names its
three longest slices; every unlisted slice is shorter than its build's third (at most 7.49 ms).

How exterior v2 went from 40 ms to the V9.10.1 level (logs in `logs/`, in order):

| Log | Worst frame | Frames over 8 ms | What changed |
|---|---|---|---|
| `stream_test_v2_before_chunking.log` | 40.15 ms | 34 | whole-plate collision shapes |
| `stream_test_v2_chunked_unlabelled.log` | 18.66 ms | 18 | collision in 4,096-face shapes |
| `stream_test_v2_labelled_before_fixes.log` | 17.26 ms | 18 | step labels on every slice (no fix): trim slices of 16-17 ms (six mesh read-backs in one slice; tree tests on plate-edge cells), the first exterior script compile 17.19 ms |
| `stream_test_v2_fix1_readbacks.log` | 17.76 ms | 15 | one read-back per slice, cached for the exterior |
| `stream_test_v2_fix2_test_step.log` | 15.79 ms | 8 | plate tests in steps of 256 vertices |
| `stream_test_v2_final.log` | **15.64 ms** | **6** | exterior script compiled at setup, 2,048-face shapes, signs added between checks, plate surfaces of at most 24,576 vertices, the scan-file parse in a slice of its own |

The Sigma-exterior path went 16.66 → 12.57 → 11.45 ms over the same fixes (`stream_test_sigma_exterior_*.log`).

**The end-to-end run** (`run_world.sh` from scratch in a freshly restarted container, `logs/run_world_end_to_end/`)
measured the same code again:

| Stream test | Worst frame | Frames over 8 ms | Frames | Checks |
|---|---|---|---|---|
| v2 | 13.48 ms | 15 | 1,433 | 124 PASS |
| Sigma's exterior | 16.71 ms | 10 | 1,056 | 124 PASS |
| one-frame builds (`--slice-ms 0`, v2) | 1,475.60 ms | | 257 | PASS |

- Sigma's exterior path ran at 11.45 ms in one run and 16.71 ms in the other. Its two worst slices here (16.37 and
  16.66 ms) are again the start of Sigma's `scan_tile()`. One run's worst frame says little about the code on this
  machine.
- One slice of V9.10.2's own reached 10.53 ms in this run: Santurce, from the exterior's parse into its buildings loop.
  The road-point hash and the first 16 buildings run with no yield between them. A yield inside the road-hash loop is
  the next fix; it is not made here.
- One-frame builds now include the exterior pass: 1,475.60 ms, against V9.10.1's 863.59 ms. That is the cost the
  slicing spreads over frames.

## 4. Exterior v2 (`exterior_v2.gd`)

These are measured on round 5's own formulas.
- A wall quad faces outward only when its footprint winds with a positive area. Sigma's scan files wind 37-43% of
  footprints the other way (Viejo San Juan, Ponce, Mayagüez), so those walls show their insides.
- u and v wrap inside one atlas cell per quad. A wall that crosses a cell edge is smeared into a one-column stripe, and
  a wall taller than a cell is squeezed.

V9.10.2 runs a post-pass over the tile that Sigma's code built. Sigma's text and files are unchanged. The pass:
- walks every footprint with a positive area;
- cuts each wall wherever it crosses a whole cell, so every piece samples one cell, unwrapped and unsqueezed;
- flips roofs that face down;
- places one door per building on the wall nearest a road, with OSM-name signs over the doors of named buildings;
- adds collision for walls, roofs and the plate, in chunks.

| Tile | Buildings | Footprints rewound | Sigma's quads smeared | Buildings squeezed | v2 wall quads | Roofs facing down | Doors (on the road side) | Signs | Collision faces + plate faces (shapes) |
|---|---|---|---|---|---|---|---|---|---|
| Viejo San Juan | 1,232 | 453 | 2,133 of 8,112 | 197 | 13,334 | 0 | 1,230 (1,230) | 107 | 32,316 + 25,406 (29) |
| Santurce | 1,805 | 102 | 3,173 of 13,322 | 217 | 20,888 | 0 | 1,803 (1,803) | 131 | 51,488 + 35,758 (44) |
| Ponce | 2,352 | 901 | 3,552 of 11,413 | 582 | 19,593 | 0 | 2,345 (2,345) | 17 | 45,895 + 38,492 (43) |
| Mayagüez | 2,101 | 902 | 3,151 of 10,358 | 540 | 17,899 | 0 | 2,096 (2,096) | 34 | 41,954 + 39,834 (41) |

**Visual.**
- `visual/ponce_street_v9101_vs_v2.jpg` (same camera, V9.10.1 left, v2 right).
- `visual/ponce_box_zoom.jpg`: V9.10.1's tall building is one stretched light-blue face; in v2 the same roofline has
  whole window rows, shutters and a door.
- `visual/ponce_mid_crop.jpg`.

**Not done.**
- Parapets.
- Building LOD: doors and signs have visibility ranges (160 / 120 units); walls have none yet.
- Materials are Sigma's atlas cells: there are no new textures.
- The door is 0.9 × 0.5 units (3.6 × 2.0 m), about twice the hero's height.

## 5. Interiors (`interior_cell.gd`, `interior_test.gd`)

**The cell.** A building's interior is a cell built 200 units below its door: two storeys of 0.75 units (3.0 m), 4.15 ×
4.0 units. It holds:
- a tiled ground floor, a plank upper floor, plaster walls, baseboards and 5 windows;
- 17 stairs (riser 0.044 units = 17.6 cm, tread 0.07 = 28 cm, 32.2°) with a rail on 11 posts and a hidden ramp collider;
- a counter, a rug, a table and chairs, a plant, a bed and a shelf of books;
- 18 colliders and 5 lights, the ceiling lamps hanging on cords;
- procedural textures with mipmaps and NEAREST filtering (the PS2 look; mipmaps checked, Sigma's rule).

**The transition.** `InteriorPortal` fades to black, moves the body, swaps the camera's environment while black, and
fades in. The room has its own light: on the first run the island's sky light and glow blew out 36% of the upstairs
render to white (`visual/interior_first_run_sheet.jpg`).

**The test** (`world.gd --interior-test ponce --shots`). A capsule walker (radius 0.09, height 0.44 units = 1.76 m)
walks to the door of building 1, Parque de Bombas. It goes in, crosses the ground floor, climbs to the upper floor,
walks back down and out. The 19 checks:
- a door with free ground in front;
- 0 physics frames overlapping static geometry;
- 0 frames with the camera inside geometry;
- exactly 2 moves, both at fade alpha 1.0;
- the environment swapped in, then back;
- upper floor reached;
- walk finished, no waypoint timeouts;
- at least 3 lights;
- every texture mipmapped;
- no overview camera inside geometry;
- each of the 6 inside shots at most 2% near-white.

| Result | Value |
|---|---|
| Checks | **19 PASS** (2,096 frames) |
| Overlaps / camera inside | 0 / 0 |
| Moves | 2, both at alpha 1.0, environment "interior" then "world" |
| Highest point | 0.752 (upper floor 0.75) |
| Near-white share per inside shot | 0.0076, 0.0090, 0.0017 at 1920×1080; 0 at 390×844 |

**Visual.** `visual/interior_final_sheet.jpg`: the door, downstairs, upstairs (fixed camera and follow camera), back
outside, each at desktop (1920×1080) and phone width (390×844).

**Scope.**
- Only this one building is wired. The cell and the portal are generic, but the streamer does not yet put a portal on
  every door: that is the next step.
- The walker is a capsule, not the hero.
- Seen in the renders: outside the door, the street is the NAIP aerial photo magnified, and it reads as blue water
  (defect 7).

## 6. Locomotion test (walk, run, jump, ride, swim)

`acceptance/locomotion_test.py` samples every clip the glTF way and measures it against `locomotion_gates.json` (v2):
- loop: end pose against start pose, at most 5°;
- root motion: hips travel at most 3% of the height when the clip is in place;
- foot slide: stance foot speed minus ground speed, 95th percentile at most 20% of the speed;
- jump: hips excursion and airborne time;
- ride: seat gap and sink, from rays down onto the mount's triangles; feet against the mount's lowest surface;
- swim: head above water, share of the body under water, and the root height that would pass;
- transitions: Godot-style crossfades from 8 phases.

`--fix` appends corrected copies of looping clips that fail the loop or root-motion gates. The originals are kept for
rollback. A fix that bends any joint more than 20° is refused, and so is one without a loopable window covering at
least 50% of the clip. In both cases the clip must be regenerated.

### 6.1 Sigma's playtest hero

Input: Sigma's playtest hero (SHA-256 b16822f959c560be…, 65 joints, 43 clips, 1.802 m) and its car,
`car_004_convertible.glb`. The placements are the playtest's own numbers from its `main.gd`:
- car at x 2.8, y 0.02, yawed 90°;
- driver at y −0.02 (line 293);
- swimmer at y 0.30 (line 298);
- sea surface at y −0.05 (the top of the sea box on line 180).

| Clip | Length | Result | Measured |
|---|---|---|---|
| Walk_Loop | 1.33 s | **FAIL** foot slide | loop 0.0°, in place; slide p95 1.063 m/s against a ground speed of 0.985 (108%, gate 20%). 54% of the skid is at touchdown, 44% at lift-off, 2% mid-stance; 6.7 cm skid per contact; feet sink 1.4-2.5 cm into the floor |
| Walk_Formal_Loop | 1.33 s | **FAIL** foot slide | 104% of speed, 6.7 cm per contact, the same pattern |
| Jog_Fwd_Loop | 0.92 s | PASS | loop 3.1°, slide 13% of speed |
| Sprint_Loop | 0.67 s | **FAIL** foot slide | 83% of speed, 20 cm per contact, 31% mid-stance |
| Jump_Start | 1.33 s | PASS | hips excursion 0.354 m, airborne 0.62 s |
| Jump_Loop | 2.50 s | PASS | loops (0.0°) |
| Jump_Land | 1.25 s | PASS | (one-shot; slide and travel are reported only) |
| Driving_Loop (ride) | 1.67 s | **FAIL** at the playtest's placement → **PASS** placed | loops, in place. At y −0.02 the hips sit 0.355 m below the seat surface and the feet poke out under the car in every frame. Raised to y 0.335: seat gap 2.5 cm, sink 0.2 mm, feet inside |
| Swim_Fwd_Loop | 1.33 s | **FAIL** at the playtest's placement → **PASS** placed | loops, in place. At y 0.30 only 4.9% of the body is in the water. At y 0.01: 60.8% under, head above water in every frame |
| Swim_Idle_Loop | 3.33 s | PASS (both placements) | 30.2% under at y 0.30; 39.9% at y 0.01 |
| Transitions | | **12 of 12 PASS** | idle ↔ walk, walk ↔ run, walk ↔ jump, run ↔ jump, jump start → loop → land, swim idle ↔ swim |

- No clip failed the loop or root-motion gates, so `--fix` had nothing to correct (`fixes {}`).
- The corrected placements are two numbers in Sigma's playtest `main.gd`: driver y −0.02 → 0.335, swimmer y 0.30 → 0.01.
  They are proposals: Sigma's files are not edited (`logs/locomotion_hero_placed.log`,
  `scripts/run_hero_placed.sh`).
- The ride result comes from rays and was not looked at in a render.

### 6.2 Steven's game builds (32 of 76 in this container)

The builds are named by SHA-256 prefix only (`measurements/locomotion_game_builds.json`): 65 joints and 43 clips each,
heights 0.99-1.93 m. They use the same placements as the hero.

| Clip | Result | Failing check |
|---|---|---|
| Walk_Loop, Walk_Formal_Loop, Sprint_Loop | FAIL 32 | foot slide |
| Jog_Fwd_Loop, Jump_Start, Jump_Loop, Jump_Land | PASS 32 | |
| Driving_Loop | FAIL 32 | mount: a fixed placement cannot fit heights from 0.99 to 1.93 m. For 22 builds the rider must rise 0.28-0.44 m; for 10 no seat surface lies under the hips |
| Swim_Fwd_Loop | FAIL 32 | waterline: the passing root height ranges from −0.04 to 0.93 m; 6 builds have no root height between −1.5 and +1.5 m that passes |
| Swim_Idle_Loop | PASS 6, FAIL 26 | waterline |
| Transitions | 384 of 384 PASS | |

Ride and swim need placement by the character's own hips: a seat socket on each mount and a waterline from each
character's height. A fixed offset per scene cannot work for this cast.

### 6.3 AgentGPT's Meshy clips: MISSING, numbers REPORTED

AgentGPT reports a Meshy SmartRig biped:
- 66 joints, 102,902 triangles, 96,340 weighted vertices, finger joints 30/30;
- walk 1.033 s and run 0.633 s, continuous at the ends;
- jump 1.867 s, hips excursion about 0.804 m;
- ride 3.967 s, 79.660° end mismatch and 7.631 m of travel (bicycle pedalling);
- swim 4.500 s, 43.907° mismatch, 1.971 m of travel;
- 8/8 crossfades in Godot 4.8.

None of these files are in this container, so none of these numbers are checked here. What the test would do with
them: ride and swim fail the loop gate (5°) and the in-place gate. The bounded fix refuses any correction over 20°, so
it corrects them only if a loopable window covering at least 50% of the clip exists. Otherwise they must be
regenerated. Files needed:
- `edon-meshy-qa-evidence-2026-12-19.zip`;
- the rig-walk, run-jump and ride-swim zips, or the five clip GLBs on one skeleton with the rigged character GLB;
- a mount model for ride, with a seat socket if one exists.

To run them, put the GLBs in one folder and run:

    python3 -I acceptance/locomotion_test.py RIG.glb walk.glb run.glb jump.glb ride.glb swim.glb --out meshy.json \
      --clip walk=walk.glb --clip run=run.glb --clip jump=jump.glb --clip ride=ride.glb --clip swim=swim.glb \
      --mount MOUNT.glb --mount-xf=... --rider-xf=... --water-y=... --swim-xf=... --fix meshy_fixed.glb

Add `--joint hips=Hips` and the other `--joint` options if the SmartRig names differ.

## 7. Characters in the map (Sigma's playtest hero)

| Check | Result | Label |
|---|---|---|
| White triangles | 0 of 4,075 (1024² texture, 6.4% gutter) | VERIFIED `measurements/hero_white_tris.json` |
| Forearm / hand census | PASS (forearm 36 / 39, hand chain 84 / 80; gate 3) | VERIFIED |
| Finger weights | 28 of 30 non-leaf finger joints carry weight; `pinky_03_l` and `pinky_03_r` carry none; 91 / 85 vertices on the fingers | VERIFIED `measurements/hero_finger_census.json` |
| Back, shoulders and arms over 9 locomotion clips | see below | VERIFIED `logs/hero_fluidity.log` |
| Gated weight repair | **refused** at radius 0.04, 0.06 and 0.09: each made a clip worse (Walk_Loop inverted triangles 58 → 65; Sprint collapsed 16 → 19); nothing written | VERIFIED `logs/hero_fluidity_fix.log` |
| Godot import | `animation/fps=30`, default optimizer. CLAUDE.md requires 60 with the optimizer off: the defaults are lossy, up to 3.4 cm | VERIFIED (the playtest's `.import`) |
| LOD | `meshes/generate_lods=true` (Godot builds LODs at import); levels and distances not measured | NOT RUN |
| Collision | the test capsule is 1.76 m against the hero's 1.802 m; a capsule fitted to the hero is not measured | NOT RUN |

**Fluidity findings.**
- Left shoulder: folds 8 triangles; pinches to 0.32 of its rest thickness; a crease opens 178.7°. Its left and right
  weights differ by 0.23 at the 95th percentile.
- Upper arms: fold 12 (left) and 3 (right) triangles; 32 / 30 hard weight edges.
- Elbows and forearms pinch to 0.27-0.39 of their rest thickness.
- Back: 40 hard weight edges.
- Clip curves: bones change length by up to 87.1% within a clip, and 12 quaternion sign flips occur in 4 clips.

A weight-only repair does not fix this hero. It needs the rig rebuilt with the V9.8 pipeline (heat re-aim, smooth top-4).

## 8. Sigma's 138 animals (`glb_normal_repair.py`)

AgentGPT flagged the animals as a release blocker: repair or quarantine each asset.
- **138 of 138 REPAIRED** as copies; Sigma's originals are untouched.
- Each copy passes Khronos with 0 errors and 0 warnings.
- 104,868 zero-area triangles were dropped: 678,253 → 573,385 triangles.
- The 272,220 zero-length normals sat on vertices that only those triangles used. They were set to a unit vector, so
  no drawn normal is non-unit now.
- `same_drawn_geometry` holds on 138 of 138: every drawn triangle is kept, with the same positions.

Results are in `measurements/animal_repair_report.json`, which has the in/out SHA-256 per asset. The copies are not
committed because they are Sigma's assets. They are in the session scratchpad
(`/tmp/claude-0/s/416001900130/scratchpad/animals_fix/out`, 138 GLBs, 121 MB) until Steven says where they go.

## 9. Against AgentGPT's flags (the 26-gate register itself is not in this container)

| AgentGPT's flag | Status here |
|---|---|
| Streamed-out vs permanently missing (48/240 trees, 71% roads) | Answered: 0 permanently missing on every tile; streamed-out tiles come back whole (section 2). VERIFIED |
| 12.43 ms is not tablet frame time | Agreed: it is streamer script time. The same-session numbers are 15.64 (v2) / 11.45 (Sigma's exterior) / 15.77 (V9.10.1). The tablet is NOT RUN |
| 138 animals: repair or quarantine per asset | 138 repaired copies, Khronos 0/0 each; not yet put into Sigma's project. VERIFIED |
| Reproducible commit, full test logs, UAL65 mapping | Local commit + `logs/pytest_full.txt` (495) + `run_world.sh` run end to end (`logs/run_world_end_to_end/`) + `scripts/`. **UAL65 ↔ SmartRig mapping not done**: it needs AgentGPT's rig GLB (66 joints) |
| Ride / swim loop and root-motion correction | In the test (`--fix`, bounded at 20°). AgentGPT's clips are MISSING here. Sigma's hero: ride and swim pass once placed (section 6.1) |

The register has 26 gates with 0 of 26 reviewed (AgentGPT, REPORTED). Mark each gate against the sections above once
the register is shared.

## 10. Remaining defects, ranked

1. **Road strips around the cities** (new in V9.10.2): the plates follow every scan road out of town, some over the
   sea. Steven picks keep / clip at the coast / roll back (section 2).
2. **Hero arms, shoulders and back deform badly:** folds, pinches, a 179° crease. The weight-only repair is refused, so
   the rig must be rebuilt (V9.8 pipeline).
3. **Walk and sprint foot slide**, on the hero and on all 32 builds. Walk skids at touchdown and lift-off; sprint also
   skids mid-stance. This needs foot locking (IK) at runtime or re-keyed clips.
4. **Ride and swim placement.** The playtest numbers are wrong for its own hero (fix: driver y 0.335, swimmer y 0.01).
   For the cast, mounts need seat sockets and the waterline must come from each character's hips.
5. **Worst streamer frame** is Sigma's scan-file parse (7-16.7 ms across runs), which the copy rule keeps in one call.
   A worker-thread parse in Sigma's code would remove it. In the end-to-end run, one exterior slice of V9.10.2's own
   reached 10.53 ms (Santurce; no yield in the road-hash loop).
6. **Interiors are wired for one test building**, not for every door yet.
7. **The street-level ground** (the NAIP photo magnified) reads as blue water next to the door.
8. **Hero import** uses animation fps 30 (lossy); LOD levels and a fitted capsule are not measured.
9. **Exterior:** no parapets, no wall LOD; the door is about twice the hero's height. The hero's pinky tips are
   unweighted.
10. **AgentGPT's Meshy clips are missing**, and so are the UAL65 ↔ SmartRig mapping and the 26-gate register.

## 11. Needs

- **From AgentGPT:**
  - the zips: `edon-meshy-qa-evidence-2026-12-19.zip`, rig-walk, run-jump, ride-swim, or the rigged character GLB plus the five clip GLBs;
  - the mount it used for ride;
  - the 26-gate register, readable here.
- **From Sigma:**
  - OK to change the two placement numbers in the playtest `main.gd`;
  - a worker-thread parse in `scan_tile()`, or OK to parse outside Sigma's text;
  - a seat socket on the mounts.
- **From Steven:**
  - a choice on the road strips (keep, clip at the coast, or roll back; `visual/tiles_v9101_vs_v9102.jpg`);
  - a look at the interior sheet;
  - where the 138 repaired animals go;
  - the push OK when ready.

## 12. Reproduce

Run from `edon_studio/` with Godot 4.4.1 (headless, plus xvfb for the multimesh runs):

    bash map_maker/run_world.sh ROUND5_PROJECT ROUND2_PROJECT OUT_DIR GODOT_BIN   # both passes, stream tests, slice check, interior test, shots
    python3 -m pytest -q tests             # 495 passed

**VERIFIED once, end to end:** `run_world.sh` from Sigma's round-5 and round-2 projects in a new output folder.
It exited 0 after 30 min 34 s on this container (4 cores, llvmpipe); logs are in `logs/run_world_end_to_end/`.
- Every step passed: street dump, `anchors --street`, verify (83 textures, 0 problems), both stream tests (124/124
  each), the one-frame stream test, the slice check at a yield on every slice point (10/10), the interior test (19/19)
  and 11 renders.
- The street anchors it made are byte-identical to the evidence copy (SHA-256 c589e1282a42c742…).
- The interior's near-white numbers repeat exactly. The Ponce street render and the interior renders are
  byte-identical to the development run's. The two tile overviews differ in 1.4% of their pixels, by at most 10 of 255.

The evidence run scripts are in `scripts/`. They use this session's scratch paths, and the game-builds folder is
`$GAME_BUILDS_DIR`. Data: (c) OpenStreetMap contributors (ODbL); USGS 3DEP/NAIP public domain; no Google data.
