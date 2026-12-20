# V9.10.2: street life kept on the plates, road strips clipped at water, exterior v2 with parapets and human-size doors, enterable interiors, a locomotion test, the hero's capsule and LOD, the UAL65 ↔ SmartRig map (local commits, not pushed)

2026-12-19. Steven's 12-19 assignment to Ezra: perfect the Map Maker (characters, buildings, interiors, exteriors), test
the rigged walk / run / jump / ride / swim clips, verify the upgrades with evidence. Base: V9.10.1 (6e85fce, a local
commit, not pushed; the remote is at ac81796). First pass: 0ef053a + 759382a. Steven's decision on the road strips
(12-19): clip them at the island's coast and at water generally (section 2.1, its own commit on 759382a). Then, in
Steven's order: the hero's LOD and collision capsule (section 7), the exterior close-out (section 4) and the UAL65 ↔
SmartRig joint map (section 6.4), in a commit of their own. Every commit here is local: nothing is pushed without
Steven's explicit OK.

Labels: **VERIFIED** = measured here, with the log or file in this folder; **REPORTED** = someone else's number, not
checked here; **NOT RUN**; **MISSING** = the file is not in this container. Missing files are named, never invented.
The plan and model shown in Steven's UI are recorded in the chat report, not here, because model names stay out of
committed files. They cannot be checked from inside the container: REPORTED.

## 0. Summary

| Item | Result | Label |
|---|---|---|
| Full test suite | **525 passed** in 149 s in a clean worktree holding exactly the close-out commit's files; 504 on the clip commit's; first pass 495; V9.10.1 460 (65 new tests) | VERIFIED `logs/pytest_full_closeout.txt`, `pytest_full_clip.txt`, `pytest_full.txt` |
| Street life on the plates | **0 permanently missing** of 7,932 roads, 960 trees, 321 cars, 227 lamps. Viejo San Juan keeps 240 of 240 trees (V9.10.1: 48) | VERIFIED, every stream run |
| Road strips into the sea (first-pass defect, Steven 12-19: clip) | **clipped**: items whose plate growth past the city photo lies over the island's water are left off and listed by the anchors: 720 of 7,932 roads, 0 of 960 trees, 20 of 321 cars, 17 of 227 lamps. Green plate over water past the photo: 30,334 → 12,316 sq units (V9.10.1: 12,149), 99.1% of what the first pass added. Viejo San Juan keeps 2,310 of 2,541 roads (V9.10.1: 1,808) | VERIFIED: end-to-end run, stream tests 140/140 (the close-out's final run 141/141, the same items left off); the look is for Steven to grade (`visual/tiles_v9102_vs_clip.jpg`) |
| Streamer work, worst frame (4 ms slices) | development run: exterior v2 **15.64 ms** (6 frames over 8 ms), Sigma's exterior **11.45 ms** (8), V9.10.1 re-run in the same session **15.77 ms** (8). End-to-end run: v2 13.48 ms (15), Sigma's exterior 16.71 ms (10). With the clip, end to end: v2 15.33 ms (16), Sigma's exterior 11.59 ms (7). The close-out's runs (parapets, the photo re-registered), development: v2 10.07 ms (8) and, the final run, **9.48 ms** (4). The run-to-run noise is larger than the differences | VERIFIED; streamer script time, not whole frames, not a tablet |
| Sliced builds = one-call builds | 4 of 4 tiles identical, exterior included | VERIFIED `logs/slice_check_final.log` |
| Exterior v2 | every wall faces out; no wall smeared across atlas cells; 0 roofs facing down; one door per building on the wall nearest a road; OSM signs; collision | VERIFIED counts + renders |
| Exterior close-out | doors 1.4 × 2.2 m (were 2.0 × 3.6 m; the hero is 1.80 m); a parapet on every roof edge (172,676 triangles over the 4 tiles, 1.2 times the walls'); the parapets in the walls' own material, on the plain top strip of each wall's atlas cell (a band in the tint alone read as a pale rim on every roof, in two runs); stream test 141/141 (streamer work at most 9.48 ms, 4 frames over 8 ms), slice check 10/10, interior test 19/19; the exterior's own slices at most 5.80 ms among each build's longest three. Wall LOD **not done**: spec in section 4 | VERIFIED `logs/closeout_final/` (earlier runs: `logs/closeout_first_run/`, `logs/closeout_second_run/`); the look is for Steven to grade (`visual/parapets_w10.jpg`) |
| The island's photo (found in the close-out) | Sigma's builder maps the USGS photo onto the box it asked for (lat 17.86-18.54), but the export kept square pixels and covers lat 17.75-18.65, so the coasts' land was drawn as sea. `world.gd` now draws it where the export put it (default; `--island-texture as-built` = round 2): dry ground drawn in the water colour 267,785 → 2,144 of 1,232,433 samples (21.73% → 0.17%); street items drawn over painted water: lamps 1,741 → 11, buildings 583 → 3, road points 5,580 → 24. The relief is squeezed the same way and is **not** fixed (Sigma's builder) | VERIFIED `measurements/photo_registration.txt` (GeoTIFF tags, section 2.2); the look is for Steven to grade (`visual/photo_tiles_as_built_vs_export.jpg`) |
| The hero in the map: LOD and collision | LOD 4,075 → 2,066 → 1,039 → 521 triangles, first switch at 60-70 m (desktop) and 50-60 m (phone); the playtest camera (5.8-11.5 m) always draws all 4,075, above the role budget. Fitted capsule radius 0.430 m, height 1.802 m; the interior walker's 0.36 m holds the trunk in idle, walk and jog only | VERIFIED `measurements/hero_lod_probe.json`, `hero_capsule.json` |
| UAL65 ↔ SmartRig joint map | 64 MATCH, 1 UNMATCHED (`root`), 2 EXTRA (`HeadTop_End`, `headfront`), 0 AMBIGUOUS; the contacts the test picks are AgentGPT's refs | names REPORTED (relay); GLB checks NOT RUN (section 6.4) |
| Interiors | Ponce's Parque de Bombas entered and left: 0 overlaps, 0 camera clipping, both moves at full black, upper floor reached, at most 0.9% near-white; the same in the close-out's final run | VERIFIED `logs/interior_test_final.log`, `logs/closeout_final/interior_test.log` |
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
| **Road-strip clip (Steven 12-19)** | |
| `edon_studio/map_maker/island_water.py` (new) | The round-2 island's water, as Godot draws it: sea (the terrain's own triangles under the sea plane, and everything off the coast rings), the 14 lakes (28-sided discs), the 22 rivers (ribbons). `IslandRefused` for terrain that is not the 230 x 96 grid. |
| `edon_studio/map_maker/boriken_anchors.py` | `--water-clip past-quad\|all\|off` with `--street` (CLI default past-quad; the Python `anchors(water_clip="off")` default = the first pass). The plate grows only for the items kept; the anchors list every item Godot will leave off, with its reasons. |
| `edon_studio/map_maker/plate_trim.py` | `load_street()` also returns each item's vertices; `street_subset()` (the kept items, dump order). |
| `edon_studio/map_maker/godot/scan_tile_node.gd`, `world.gd` | The trim records which items it dropped; the stream test checks them against the anchors' list (16 more checks: 140) and the slice check compares them; the retention line counts "left off over water" apart from "permanently missing". |
| `edon_studio/map_maker/assemble_world.py`, `run_world.sh` | The provenance label names the clip mode; `run_world.sh` uses the clip (default). |
| `tests/test_water_clip_v9102.py` (new, 9) | Drawn triangles, coast, lakes and rivers on a small island; refusal; the modes; an anchors run that clips a road into a lake; the CLI default; the GDScript pins. On 759382a's code (with only `island_water.py` added) 6 fail and 3 pass (the 3 test the new module itself). |
| **Characters, exterior close-out, joint map (Steven 12-19)** | |
| `edon_studio/acceptance/capsule_fit.py` (new) | A collision capsule fitted to a skinned character over its locomotion clips. Parts by dominant joint (arms, legs, trunk); the axis is the centre of the smallest circle holding the trunk seen from above, at rest and in every frame; the height is the rest extent. `--compare NAME=R,H` checks given capsules, `--scale` gives world units (section 7). |
| `edon_studio/acceptance/godot/lod_probe.gd` (new) | Lists the LOD levels Godot built per mesh surface, renders the scene at set distances and viewport sizes, and checks every drawn triangle count against Godot's own LOD rule (section 7). |
| `edon_studio/acceptance/rig_map.py` (new) + `ual65_template_joints.json` | UAL65 ↔ SmartRig joint map by explicit rules, never by skin index or fuzzy matching. With both rigs as GLBs it checks parents, sides, segment lengths and vertex influences; with a names list those checks are NOT RUN. Names the locomotion landmarks and gives the `--joint` options (section 6.4). |
| `edon_studio/map_maker/godot/exterior_v2.gd` | Doors 1.4 × 2.2 m (the interior cell's door); a parapet on every roof edge, in the walls' own material (the plain top strip of each wall's atlas cell); yields in the road-hash loop and every 8 buildings (section 4). |
| `edon_studio/map_maker/godot/interior_test.gd` | The door portal takes the door's own size. |
| Tests (new) | `test_capsule_fit_v9102.py` (6), `test_rig_map_v9102.py` (6), `test_exterior_closeout_v9102.py` (4; all 4 fail on the first pass's scripts). |
| **The island's photo (found checking the clip)** | |
| `edon_studio/map_maker/island_texture.py` (new) | `export_extent()` (the extent a square-pixel export of a box covers), `uv_transform()` (uv1 scale and offset from the asked box to that extent), `geotiff_extent()` (a GeoTIFF's extent from its tags) (section 2.2). |
| `edon_studio/map_maker/godot/world.gd` | `--island-texture export\|as-built` (default export): the island's photo drawn over the USGS export's extent; the `ISLAND_PHOTO` line; the stream test fails if the photo's material is not found. |
| `tests/test_island_photo_v9102.py` (new, 5) | The widening for the NAIP and 3DEP sizes, the uv transform, the GeoTIFF reader, the world's default. All 5 fail on the clip commit's code. |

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

**Road strips (the first pass's look defect).** Sigma's scan tiles carry roads that run out of town, past the city
blocks. At quarter scale on the round-2 island, several of those roads land on the island's sea: south of Ponce,
south-west of Santurce, west of Mayagüez and east of Viejo San Juan. The first pass grew the plate under every one of
them, so every city had green strips of ground reaching out along its roads, some over the water
(`visual/tiles_v9101_vs_v9102.jpg`, `visual/plates_street_preview.jpg`). Steven's decision (12-19): clip them at the
island's coast, and at water generally. Keeping every street item was the win; green strips running into the sea are a
defect, not a tradeoff to keep.

### 2.1 The road strips clipped at water

**The island's water** (`map_maker/island_water.py`) is read from the round-2 island's own data, as Godot draws it:
- sea: where the terrain's drawn triangles lie under the sea plane (y 3.5). The terrain is a 230 x 96 grid; each cell
  is split along one diagonal. Everything off the 8 coast rings also counts as sea. The beach ribbons count as land;
- lakes: the 14 lakes, each a 28-sided disc;
- rivers: the 22 rivers, each a ribbon.

The module refuses terrain that is not that grid.

**The clip** (`boriken_anchors.py --street DUMP --water-clip past-quad`, the default whenever `--street` is given):
- an item needs growth when any of its vertices lies off the V9.10.1 plate;
- it is left off when a sample point that needs growth lies past the city photo and over the island's water. Sample
  points are its vertices plus a point every 0.25 scan units along its outline. Inside the photo quad nothing is
  clipped: there the plate shows the city's own photo, whose coastline is finer than the island's;
- the plate grows for the kept items only;
- the anchors list every item Godot will leave off, by kind and by index in the dump, with its reasons (sea, off the
  coast, lake, river);
- the stream test fails on any item left off that is not on that list, and on any listed item that is kept.

`--water-clip all` (clip at water anywhere off the V9.10.1 plate) would put Viejo San Juan's trees back at 69 of 240,
so it is not used. `--water-clip off` rebuilds the first pass.

**Kept and left off** (the end-to-end run, `logs/run_world_end_to_end_clip/`; per-tile blocks with every index left
off in `measurements/anchors_clip_summary.json`; the stream test measures the same counts item by item):

| Tile | Roads kept of built | Trees | Cars | Lamps | Left off over water (reasons overlap) |
|---|---|---|---|---|---|
| Viejo San Juan | 2,310 of 2,541 | 240 of 240 | 48 of 55 | 34 of 40 | 231 roads, 7 cars, 6 lamps (sea) |
| Santurce | 2,388 of 2,791 | 240 of 240 | 67 of 74 | 50 of 55 | 403 roads (sea 357, lake 51), 7 cars, 5 lamps |
| Ponce | 791 of 805 | 240 of 240 | 98 of 99 | 69 of 69 | 14 roads (sea 6, river 8), 1 car |
| Mayagüez | 1,723 of 1,795 | 240 of 240 | 88 of 93 | 57 of 63 | 72 roads (sea 68, river 3), 5 cars, 6 lamps |

- In total: 960 of 960 trees, 7,212 of 7,932 roads, 301 of 321 cars, 210 of 227 lamps are kept.
- Permanently missing (trimmed and not on the water list): 0 of every kind, in the development run and in all three
  stream tests of the end-to-end run.
- Viejo San Juan, against V9.10.1's tradeoff: trees 48 → 240 of 240, roads 1,808 → 2,310 of 2,541.
- 8 clipped items sit on the plate anyway, inside other growth: Viejo San Juan 2 roads, Santurce 5 roads, Mayagüez 1
  car. Godot keeps them, and the anchors' list leaves them out.

**Green plate over the island's water, past the photo** (square world units; `measurements/clip_green_over_water.txt`):

| Tile | V9.10.1 | First pass | Clip |
|---|---|---|---|
| Viejo San Juan | 1,474 | 5,956 | 1,488 |
| Santurce | 7,760 | 16,729 | 7,806 |
| Ponce | 219 | 607 | 226 |
| Mayagüez | 2,696 | 7,042 | 2,796 |
| **Total** | **12,149** | **30,334** | **12,316** |

- The clip removes 18,018 of the 18,185 square units the first pass added over water (99.1%).
- What is left is V9.10.1's own plate around buildings on the coast (3.0 scan units around each building), plus 167
  square units along item outlines.
- Green past the photo over land is unchanged (46,994 → 46,373): roads that leave town over the island's land keep
  their strip.

**Plates** (first pass → clip):

| Tile | Triangles | Pieces | Area (sq world units) |
|---|---|---|---|
| Viejo San Juan | 25,406 → 22,928 | 76 → 78 | 70,944.5 → 66,257.4 |
| Santurce | 35,758 → 31,970 | 4 → 4 | 106,082.5 → 96,732.8 |
| Ponce | 38,492 → 38,202 | 1 → 3 | 111,932.0 → 111,363.2 |
| Mayagüez | 39,834 → 37,736 | 2 → 5 | 113,880.6 → 109,400.3 |

Some roads cross water and come back onto land. The clip cuts them at the water, and the part on land stays on a
piece of plate of its own (`measurements/clip_detached_pieces.txt`: kept items on pieces that do not touch the
V9.10.1 plate):
- Ponce: 4 roads and 1 car on 2 pieces (first pass: none);
- Mayagüez: 6 roads and 1 car (first pass: none; 1 tree on a detached piece in both);
- Viejo San Juan: 1 road and 1 car (first pass: 27 roads and 1 lamp). Its detached tree pieces inside the photo were
  already in the first pass (112 trees; 113 with the clip);
- Santurce: 8 trees in both.

**Visual.**
- `visual/watermap_clip.jpg`, top-down per tile. Tan = land; blue = sea; cyan = lakes and rivers; light green = the
  V9.10.1 plate; dark green = growth kept; red = growth clipped; red dots = items left off; white frame = the photo
  quad.
- `visual/tiles_v9102_vs_clip.jpg`: Godot renders from the same cameras, first pass on the left and clip on the right
  (both end-to-end runs).
- `visual/w10_w11_v9102_vs_clip.jpg`: the Ponce street view (byte-identical before and after) and Mayagüez from the
  east. The green strips there run over the island's land, so they stay.

**AgentGPT's flag, streamed-out vs permanently missing.** The stream test reports the two separately.
- *Permanently missing* = trimmed and never shown. It is 0 of every kind on every tile, in all 12 V9.10.2 stream runs
  here (v2, Sigma's exterior, one-frame builds, the end-to-end run).
- *Streamed out* = tiles not shown at a stop. They are freed whole and come back whole when shown (the `at` lines in
  each log).

### 2.2 The island's photo, drawn where the export put it

**What the clip left looking wrong.** After the clip, the Ponce render still showed green strips running into blue
south of the city, and so did the island without the tile, with the island's own lamps standing in the blue. The
island's data has dry land there: terrain height 12.0, inside the OSM coast, so `island_water.py` kept those strips.
The blue is the island's photo: its NAIP texture paints that land as sea.

**Cause, in Sigma's real-island builder** (`build_boriken_real.py`, read here, not edited). It asks the USGS National
Map ImageServers for the box lon -67.32..-65.52, lat 17.86..18.54 at 2048 x 1024 (NAIP Plus, the photo) and
512 x 256 (3DEP, the heights), and maps each image onto that box: terrain uvs `(i / 229, j / 95)`, heights sampled
with `bbox [-67.32, 17.86, -65.52, 18.54]`. The box's aspect is 2.65 and the images are 2:1, so the export kept square
pixels and widened the latitude about the centre, to 17.75..18.65:
- the 3DEP GeoTIFF's own tags say so: tiepoint (-67.32, 18.65), 0.003515625 degrees per pixel, 512 x 256
  (`measurements/photo_registration.txt`; raw file SHA-256 f4f7f97de0d522c6…);
- the NAIP PNG carries no tags. Drawn over the same extent, its coast lands on the OSM coast at all four tiles: Old
  San Juan's islet, the Condado lagoon, Ponce's shore and Mayagüez (`visual/photo_coast_as_built_vs_export.jpg`; the
  yellow line is the OSM coast, the green frame the plate).

So the photo was drawn squeezed north-south by 0.68 / 0.90 about lat 18.20. Its coast lies up to about 6 km inland of
the OSM coast on the north and south shores; the west and east ends barely move. The island's land mask, roads,
rivers, cities and the tile anchors all use OSM positions, so the geometry's coast is right; the photo is what is off
(and the relief, below).

**Measured** (`scripts/photo_registration.py`: every texel centre of the as-built mapping, 2,097,152 samples, of which
1,232,433 are on dry land, i.e. `island_water` mask 0; "a water colour" = the photo's no-data fill or blue over red
by 60 and over green by 30):

| | As built | Re-registered |
|---|---|---|
| Dry land drawn with a water colour | 267,785 texels (21.7%) | 2,144 (0.17%) |
| ... of which the photo's no-data fill | 209,603 (17.0%) | 21 |
| Sigma's lamps on dry land drawn as water (of 3,942) | 1,741 | 11 |
| Sigma's buildings (of 7,737) | 583 | 3 |
| Sigma's trees (of 4,466) | 244 | 4 |
| OSM road points (of 12,991) | 5,580 | 24 |
| City labels (of 72) | 25 | 0 |
| Clip plates: green past the photo over drawn water (sq world units) | 28,008 | 12,323 |

- Per tile, green past the photo over drawn water with the clip: Viejo San Juan 2,208 → 1,495, Santurce
  10,548 → 7,807, Ponce 12,457 → 226, Mayagüez 2,796 → 2,796.
- Re-registered, drawn water and the island's water agree: 12,323 against the 12,316 of section 2.1. V9.10.1's
  plates: 22,033 → 12,150; the first pass: 46,400 → 30,341.

**The fix, in our world only** (`world.gd --island-texture export`, the default; `--island-texture as-built` draws
round 2's photo as before and is the rollback). Once the island is built, the terrain's material gets uv1 scale
(1, 0.755556) and offset (0, 0.122222), which is `island_texture.uv_transform()` from the asked box to the export's
extent. Sigma's files and the island data are unchanged. Every world run prints an `ISLAND_PHOTO` line, and the
stream test fails if the photo's material is not found.

**The rollback, checked in Godot.** The close-out's final run rendered the 11 shots twice, re-registered and
`--island-texture as-built` (`logs/closeout_final/shots_export.log`, `shots_asbuilt.log`). Its as-built views of the
island without a tile (w01, w03, w05, w07, w09) against the first close-out run's, which drew round 2's photo before
`island_photo()` existed: every pixel on land is identical. The pixels that differ are on the open sea (30,578 to
1,011,797 a view, at most 22 of 255), whose shader in Sigma's `boriken_island.gd` moves with `TIME`, plus a cloud and
a beach umbrella over it (559 and 44 pixels 2 px or more from the sea, at most 1 of 255). Re-registered against as
built, the same views differ in 33-75% of their pixels, by up to 255.

**Why not clip at the painted sea instead.** Under the blue the strips lie on the island's land, like Sigma's own
roads and lamps. Clipping there would leave off most of the growth at Viejo San Juan, Santurce and Ponce (as built,
the photo paints all of Viejo San Juan's and Santurce's surroundings as sea), the opposite of keeping every street item.

**Not fixed: the relief.** The heights come from the 3DEP image read over the asked box too, so the relief is squeezed
the same way, towards lat 18.20: a summit at lat 18.30 is drawn at 18.276 and one at 18.40 at 18.352, about 160 and
320 units from where the photo now shows them (the island's 0.06 scale). The coast is unaffected because the land
mask is OSM's. Fixing the heights moves the ground under Sigma's buildings, trees and
lamps, which were placed on them, so it belongs in Sigma's builder: take each export's extent from its tags (or ask for
a 2:1 box) for the photo, the heights and `naip_land()`, the check that kept building clusters on the photo's land.
That is a proposal for Sigma.

**Visual.**
- `visual/photo_coast_as_built_vs_export.jpg`: the photo at each tile, as built (top) and over the export's extent
  (bottom), with the OSM coast.
- `visual/photo_vs_coast.png`: the whole island; red = dry land drawn with a water colour, as built (left) and
  re-registered (right).
- `visual/photo_tiles_as_built_vs_export.jpg`: Godot, same cameras, each tile in place, as built (left) and
  re-registered (right).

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

**With the road-strip clip.** The development run (`logs/stream_test_v2_clip_dev.log`) and the end-to-end run
(`logs/run_world_end_to_end_clip/`), same machine, same day:

| Stream test | Worst frame | Frames over 8 ms | Frames | Checks |
|---|---|---|---|---|
| development, v2 | 17.45 ms | 9 | 1,377 | 140 PASS |
| end to end, v2 | 15.33 ms | 16 | 1,344 | 140 PASS |
| end to end, Sigma's exterior | 11.59 ms | 7 | 930 | 140 PASS |
| end to end, one-frame builds (`--slice-ms 0`, v2) | 1,298.55 ms | | 257 | PASS |

- Every worst frame in these runs is the start of Sigma's `scan_tile()` (its scan-file parse, 9.5 to 17.4 ms across
  these builds), with one exception. Viejo San Juan's exterior slice, from its parse into its buildings loop, took
  12.15 ms: the road-hash loop has no yield, as the first pass already showed (10.53 ms).
- The clip itself adds no work in Godot. The trim does the same plate tests on a smaller plate, and the drop list is
  read once per tile.
- The checks went from 124 to 140: per tile and kind, the items the trim dropped are counted against built minus kept.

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

**Close-out (Steven 12-19)**, run on a copy of the clip's development project with `exterior_v2.gd`,
`interior_test.gd` and `world.gd` replaced by this commit's (`logs/closeout_final/`, `scripts/run_closeout_final.sh`;
the first close-out run, with lighter parapets and round 2's photo: `logs/closeout_first_run/`,
`scripts/run_closeout_first_run.sh`; the second, with darkened parapets: `logs/closeout_second_run/`,
`scripts/run_closeout_second_run.sh`):
- **Doors** are 0.35 × 0.55 units (1.4 × 2.2 m), the interior cell's own door. The first pass had 0.5 × 0.9
  (2.0 × 3.6 m). The hero is 1.80 m, so the door is 1.22 times its height. On a low building the door is at most 0.8
  of the wall's height, as before. The portal in front of the door now takes the door's size.
- **Parapets** on every roof edge: Sigma's scan tiles roof every footprint flat, so each roof gets a 1.0 m band
  continuing the wall and a 0.2 m cap, mitred at the corners, both drawn on both sides. They have no collision: nobody
  walks the roofs.
- **The parapets' colour is the wall's.** The band uses the walls' own material (Sigma's atlas times the building's
  tint) and samples the plain top strip of the wall's own atlas cell. That strip is rows 10-24 of each 512-pixel cell:
  plain wall in all 10 cells (standard deviation at most 9.2 of 255, its stucco), and the windows start at row 29 or
  lower. The cap is the same colour darkened 30%, a coping line. Two earlier colourings used the tint alone, which is
  not the wall's colour (the wall's colour comes from the atlas), and both read as a pale rim on every roof from a
  distance: the first close-out run drew the band lighter than the tint, the second darkened it 15%.
  `visual/parapets_w10.jpg` shows the clip's run (no parapets) and all three.

| Tile | Wall edges | Parapet triangles | v2 wall triangles | Doors |
|---|---|---|---|---|
| Viejo San Juan | 8,112 | 32,448 | 26,668 | 1,230 |
| Santurce | 13,322 | 53,144 | 41,776 | 1,803 |
| Ponce | 11,413 | 45,652 | 39,186 | 2,345 |
| Mayagüez | 10,358 | 41,432 | 35,798 | 2,096 |

- That is 4 triangles per wall edge; Santurce's 36 zero-length edges get none. The parapets add 1.16-1.27 times the
  walls' own triangles: 172,676 over the four tiles, 32-53 thousand per shown tile. That cost is measured on
  llvmpipe only; a tablet is NOT RUN.
- **Yields** in the road-hash loop (every 256 roads) and every 8 buildings (was 16).
- **Checks:** stream test 141/141 PASS (1,055 frames, streamer work at most 9.48 ms, 4 frames over 8 ms; the second
  close-out run 1,048 frames, 10.07 ms, 8; the first 140/140, 1,380 frames, 17.29 ms, 8); slice check 10/10, all four
  tiles identical with one more child each (the parapet mesh); interior test 19/19 (2,050 frames, 0 overlaps, 0 camera
  inside, both moves at full black; its renders byte-identical to the second run's except the two back-outside views,
  which show the parapets).
- **Frame work.** Among each build's three longest slices, the exterior's own reach at most 5.80 ms (Santurce, from
  the exterior's parse into its buildings loop; Mayagüez's collision chunks 5.72 ms). They reached 5.19 ms in the
  second close-out run and 6.05 ms in the first; in the clip's runs 8.86 ms (development, Mayagüez's buildings loop) and
  12.15 ms (end to end, Viejo San Juan's parse into its buildings, through the loop without a yield). In the final run
  every longer slice is inside Sigma's `scan_tile()` (5.87-9.40 ms), runs from the texture preload into it
  (6.18-8.51 ms) or from it into the plate trim's read (6.03 ms, Viejo San Juan). In the first close-out run they were
  Sigma's parse (10.2-17.2 ms), its other slices (up to 10.17 ms) or one island swap list (7.71 ms).

**Wall LOD: not done in this pass.** The walls are built at run time as a triangle soup (6 vertices a quad, none
shared) and have no visibility range. Godot builds LODs only at import (`meshes/generate_lods`), never for a mesh made
at run time, and a soup has no shared edges to collapse. The spec for the next pass:
1. cut the walls and parapets into chunks of 32 × 32 units (128 m) per tile, one mesh each, so each chunk switches on
   its own;
2. give each chunk a far version: every building as one prism (each footprint edge a single quad from base to roof,
   no atlas cuts, no parapet, coloured with its atlas cell's mean), about k quads per k-edge footprint;
3. hand over with visibility ranges: near chunk `visibility_range_end` 120 units, far chunk `visibility_range_begin`
   120, both with a 10-unit margin and fade;
4. gates: the stream test's worst frame and frames over 8 ms no higher than this run's; triangles drawn at the
   overview cameras lower (`get_render_info`, as `lod_probe.gd` reads them); the slice check still identical.

Materials are still Sigma's atlas cells: there are no new textures.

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

SmartRig's Mixamo names are found without `--joint` options (section 6.4).

### 6.4 UAL65 ↔ SmartRig joint map (`acceptance/rig_map.py`): names REPORTED, checks NOT RUN

AgentGPT relayed the SmartRig skin order, 00-65, through Steven (`measurements/smartrig_relay_66.txt`). It reported
the list as identical across its six GLBs: 66 joints, rig `SmartRigArmature`, rig GLB `meshy-cda9f2ed.glb`. The GLB is
not in this container, so the names are REPORTED. The UAL65 side is `acceptance/ual65_template_joints.json`: 65 names,
their order and nearest-joint parents, read from two UAL65 rigs that agree on all of them (Sigma's playtest hero and
one game build, by SHA-256). The production template GLB itself is not in this container.

Result (`measurements/ual65_smartrig_map.md`, `.json`): **64 MATCH, 1 UNMATCHED, 2 EXTRA, 0 AMBIGUOUS.**
- **Not one extra joint but two**, and one missing: 66 − 65 = 1 is the net.
  - `root` (UAL65) has no SmartRig joint. The retarget makes it from Hips projected on the floor.
  - `mixamorig:HeadTop_End` (06) is a leaf marker; UAL65 has no head leaf.
  - `headfront` (07) has no UAL65 counterpart, as AgentGPT expected. It stays in the source skin (no delete, no
    renumbering, inverse bind matrices and weights untouched) and is left out of the deformation map.
- Fingers map by name, never by skin index. SmartRig lists the left hand's fingers Thumb, Pinky, Index, Middle, Ring
  and the right hand's Thumb, Pinky, Index, Ring, Middle; UAL65 orders them index, middle, pinky, ring, thumb.
- The ten finger-4 endpoints and both Toe_End joints map to UAL65's leaf joints. They are markers on both sides: bone
  aim and length only, no weights expected.
- Contacts. The landmarks the locomotion test picks by itself on these names are exactly AgentGPT's contact refs:
  hips = 00 Hips (seat, saddle, swim body), head = 05 Head (waterline), hands = 11 / 35 (handlebars), feet = 58 / 63
  (pedals). The test also uses the toes (59 / 64 ToeBase) and the thighs (56 / 61 UpLeg).
- NOT RUN until the rig GLB is here: parents, sides, segment lengths against UAL65's, and the vertex influences
  (AgentGPT's "finger deform joints 30/30, the ten finger-4 endpoints unweighted" is REPORTED).

**Markers against true defects, on the hero** (`measurements/rig_map_hero_self.json`, the hero mapped onto itself
from its GLB: 65 MATCH, 0 parent or side failures):
- 12 joints carry no vertex. 9 are finger leaf markers, as expected, and `root` is the floor root.
- `pinky_03_l` and `pinky_03_r` are true deform joints with no weight. They are the hero's 28/30, a real defect, not
  markers.
- Three leaf joints do carry weight: `thumb_04_leaf_r` (4 vertices) and `ball_leaf_l` / `ball_leaf_r` (44 each).
  Their 387 channels in the 43 clips are all constant, so they move only with their parents and nothing visible
  follows from it. A weight on a marker is still a rigging slip.

## 7. Characters in the map (Sigma's playtest hero)

| Check | Result | Label |
|---|---|---|
| White triangles | 0 of 4,075 (1024² texture, 6.4% gutter) | VERIFIED `measurements/hero_white_tris.json` |
| Forearm / hand census | PASS (forearm 36 / 39, hand chain 84 / 80; gate 3) | VERIFIED |
| Finger weights | 28 of 30 non-leaf finger joints carry weight; `pinky_03_l` and `pinky_03_r` carry none; 91 / 85 vertices on the fingers | VERIFIED `measurements/hero_finger_census.json` |
| Back, shoulders and arms over 9 locomotion clips | see below | VERIFIED `logs/hero_fluidity.log` |
| Gated weight repair | **refused** at radius 0.04, 0.06 and 0.09: each made a clip worse (Walk_Loop inverted triangles 58 → 65; Sprint collapsed 16 → 19); nothing written | VERIFIED `logs/hero_fluidity_fix.log` |
| Godot import | `animation/fps=30`, default optimizer. CLAUDE.md requires 60 with the optimizer off: the defaults are lossy, up to 3.4 cm | VERIFIED (the playtest's `.import`) |
| LOD | Godot builds 3 levels at import: 4,075 → 2,066 → 1,039 → 521 triangles. Desktop (1920×1080) switches at 60-70 m and 80-90 m; phone width (390×844) at 50-60, 60-70 and 250-300 m. The playtest camera (5.8-11.5 m) always draws the full 4,075, above the 1,200-2,400 role budget | VERIFIED `measurements/hero_lod_probe.json` (every drawn count equals Godot's rule) |
| Collision | fitted capsule radius **0.430 m**, height **1.802 m**, centred at (−0.027, 0.901, 0.105) m; in the map (× 0.25) 0.1075 × 0.4505 units. The interior walker (0.36 × 1.76 m) holds the trunk in idle, walk and jog only. The playtest gives the hero no collision shape | VERIFIED `measurements/hero_capsule.json` |

**Fluidity findings.**
- Left shoulder: folds 8 triangles; pinches to 0.32 of its rest thickness; a crease opens 178.7°. Its left and right
  weights differ by 0.23 at the 95th percentile.
- Upper arms: fold 12 (left) and 3 (right) triangles; 32 / 30 hard weight edges.
- Elbows and forearms pinch to 0.27-0.39 of their rest thickness.
- Back: 40 hard weight edges.
- Clip curves: bones change length by up to 87.1% within a clip, and 12 quaternion sign flips occur in 4 clips.

A weight-only repair does not fix this hero. It needs the rig rebuilt with the V9.8 pipeline (heat re-aim, smooth top-4).

**LOD** (`acceptance/godot/lod_probe.gd`, Godot 4.4.1 Compatibility on llvmpipe). The hero GLB is imported with the
playtest's own `.import` (`meshes/generate_lods=true`) in a bare project. A camera at the hero's mid-height (0.9 m,
vertical field of view 55°) renders it at 36 distances from 0.5 to 300 m, in two viewports.

| Level | Triangles | Edge length | Desktop 1920×1080: drawn from | Phone 390×844: drawn from |
|---|---|---|---|---|
| 0 | 4,075 | | | |
| 1 | 2,066 | 0.0622 | 60-70 m (rule 64.5 m) | 50-60 m (rule 50.4 m) |
| 2 | 1,039 | 0.0800 | 80-90 m (rule 83.0 m) | 60-70 m (rule 64.9 m) |
| 3 | 521 | 0.3481 | not by 300 m (rule 361 m) | 250-300 m (rule 282 m) |

- Every rendered count (72 of 72) equals Godot's rule: a level is drawn when its edge length, seen from the camera,
  is at most one pixel (`mesh_lod_threshold` 1.0). The "rule" distances are that formula's arithmetic for these
  viewports.
- The playtest's follow camera is 5.8-11.5 m from the hero, so the hero always draws all 4,075 triangles. That is
  above the role budget (1,200-2,400); LOD 1 (2,066) is within it. The budget needs a decimated build (Fix #11), not
  Godot's distance LOD.
- The import prints `ERROR: Parameter "t" is null` (a texture on the dummy renderer, `logs/hero_lod_import.log`); it
  exits 0 and the LODs are built.

**Collision capsule** (`acceptance/capsule_fit.py`, over the rest pose and 7 clips: idle, walk, jog, sprint, jump
start, loop and land; 323 frames at 30 fps). Each vertex belongs to the part of its strongest joint: trunk 939,
legs 494, arms 360. The capsule must hold the trunk; swinging arms and legs may leave it.

| Pose or clip | Frames | Trunk radius about the fixed axis (max / p95) | Whole body (max / p95) | Height (min-max) |
|---|---|---|---|---|
| rest | 1 | 0.288 / 0.253 | 0.372 / 0.312 | 1.802 |
| Idle_Loop | 76 | 0.317 / 0.266 | 0.532 / 0.450 | 1.758-1.771 |
| Walk_Loop | 41 | 0.317 / 0.232 | 0.625 / 0.514 | 1.745-1.797 |
| Jog_Fwd_Loop | 29 | 0.342 / 0.287 | 0.962 / 0.849 | 1.488-1.608 |
| Sprint_Loop | 21 | **0.430** / 0.386 | 0.871 / 0.784 | 1.433-1.632 |
| Jump_Start | 41 | **0.430** / 0.341 | 0.565 / 0.463 | 1.256-1.894 |
| Jump_Loop | 76 | 0.361 / 0.270 | 0.476 / 0.374 | 1.773-1.828 |
| Jump_Land | 39 | 0.406 / 0.332 | 0.556 / 0.456 | 1.124-1.773 |

- Fitted: `CapsuleShape3D` radius 0.4301 m, height 1.8020 m (caps included), at (−0.0274, 0.9010, 0.1046) m. In the
  map: radius 0.1075, height 0.4505 units. The axis sits 10.5 cm forward of the origin because sprint and the jump
  start lean the trunk forward.
- Jump_Start carries 8.3 cm of hips travel (more than 3% of the height), so its linear travel is removed before the
  fit.
- The interior walker (radius 0.36 m, height 1.76 m): its height is within 5% (−2.3%), but its radius is 0.84 of the
  fitted one. It holds the trunk in idle, walk and jog (≤ 0.342 m), not in sprint, jump start, loop or land. For a
  walker that only walks, 0.36 is enough; a hero that sprints and jumps needs 0.43 (or 0.39, the p95 over all frames,
  if a few frames may clip).
- Sigma's playtest has no collision shape on the hero, so nothing there can be compared.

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
The originals are Sigma's `godot_project/animals/<name>.glb` (each copy is named `godot_project__animals__<name>.glb`).
The scratchpad can be cleared, but the copies can be rebuilt: `glb_normal_repair.py` on the originals, checked against
the out SHA-256 values in the report (re-run on 3 of the 138: byte-identical).

Destination options, for Steven to choose:
1. **A versioned folder beside Sigma's** (fits Sigma's rule, "duplicate/versioned candidates with rollback"):
   `godot_project/animals_v9102/<name>.glb`. Sigma's scenes point at it only when Sigma switches; the rollback is the
   old path. Needs Sigma's OK.
2. **In place in Sigma's project:** the copies replace `godot_project/animals/<name>.glb` (same names, Godot
   re-imports them), and the originals move to `godot_project/animals_original/`. Needs Sigma's OK.
3. **Outside git:** one zip (about 121 MB) with `report.json`, as a release asset or in Drive.
4. **In this repository:** only on Steven's call. It would put 121 MB of Sigma's assets into a public repository.

## 9. Against AgentGPT's flags (the 26-gate register itself is not in this container)

| AgentGPT's flag | Status here |
|---|---|
| Streamed-out vs permanently missing (48/240 trees, 71% roads) | Answered: 0 permanently missing on every tile; streamed-out tiles come back whole (section 2). VERIFIED |
| 12.43 ms is not tablet frame time | Agreed: it is streamer script time. The same-session numbers are 15.64 (v2) / 11.45 (Sigma's exterior) / 15.77 (V9.10.1). The tablet is NOT RUN |
| 138 animals: repair or quarantine per asset | 138 repaired copies, Khronos 0/0 each; not yet put into Sigma's project. VERIFIED |
| Reproducible commit, full test logs, UAL65 mapping | Local commits + `logs/pytest_full.txt` (495) and `logs/pytest_full_clip.txt` (504) and `logs/pytest_full_closeout.txt` (525) + `run_world.sh` run end to end, before and with the clip (`logs/run_world_end_to_end/`, `logs/run_world_end_to_end_clip/`) + `scripts/`. UAL65 ↔ SmartRig map done from the relayed names: 64 MATCH, 1 UNMATCHED (root), 2 EXTRA (HeadTop_End, headfront), 0 AMBIGUOUS (section 6.4); its GLB checks wait for `meshy-cda9f2ed.glb` |
| Ride / swim loop and root-motion correction | In the test (`--fix`, bounded at 20°). AgentGPT's clips are MISSING here. Sigma's hero: ride and swim pass once placed (section 6.1) |

Register revision 7 (AgentGPT, relayed by Steven, REPORTED): of 26 gates, 6 scoped passes, 12 partial, 3 failed or
flagged, 5 pending. The register itself is not in this container; mark each gate against the sections above once it
is shared.

## 10. Remaining defects, ranked

1. **Road strips**: clipped at water (section 2.1), and the island's photo now drawn where the export put it (section
   2.2), so the strips that stay run over land that looks like land. Left for Steven's visual grade: those strips are
   roads over the island's land, outside the city photo (green grass); V9.10.1's own plate around coastal buildings is
   still over the island's water (12,149 sq units), as before the first pass. Ponce and Mayagüez each have a road piece
   cut off by water (10 roads, 2 cars).
2. **The island's relief is squeezed north-south** (Sigma's real-island builder reads its 3DEP heights over the asked
   box, not the export's): relief sits about 160 units off its photo at lat 18.30 and 320 at 18.40, more towards the
   coasts, now that the photo is placed right. The fix moves the ground under Sigma's placed buildings, trees and
   lamps, so it is Sigma's (section 2.2).
3. **Hero arms, shoulders and back deform badly:** folds, pinches, a 179° crease. The weight-only repair is refused, so
   the rig must be rebuilt (V9.8 pipeline).
4. **Walk and sprint foot slide**, on the hero and on all 32 builds. Walk skids at touchdown and lift-off; sprint also
   skids mid-stance. This needs foot locking (IK) at runtime or re-keyed clips.
5. **Ride and swim placement.** The playtest numbers are wrong for its own hero (fix: driver y 0.335, swimmer y 0.01).
   For the cast, mounts need seat sockets and the waterline must come from each character's hips.
6. **Worst streamer frame** is Sigma's scan-file parse (7-17.4 ms across runs), which the copy rule keeps in one call.
   A worker-thread parse in Sigma's code would remove it. The exterior's own slices reached 10.53 and 12.15 ms in the
   end-to-end runs (no yield in the road-hash loop); with the close-out's yields they are at most 5.80 ms among each
   build's longest three in the final run, 6.05 ms in the first (section 4).
7. **Interiors are wired for one test building**, not for every door yet.
8. **The street-level ground** (the NAIP photo magnified) reads as blue water next to the door.
9. **The hero in the map** (section 7): the import uses animation fps 30 (lossy); the playtest camera always draws
   LOD 0, 4,075 triangles, above the role budget; the playtest gives the hero no collision shape (fitted: radius
   0.43 m, height 1.80 m), and the interior walker's 0.36 m radius holds the trunk only through idle, walk and jog.
10. **Exterior:** parapets (in the walls' own material) and 1.4 x 2.2 m doors are in (section 4); the parapets' look is
    for Steven to grade (`visual/parapets_w10.jpg`). The walls have no LOD yet (spec in section 4), and
    until they do the parapets add 1.2 times the walls' triangles. The hero's `pinky_03` joints carry no weight (a
    true deform defect), and three of its leaf markers carry weight (section 6.4).
11. **AgentGPT's Meshy rig and clips are missing.** The joint map is done from the relayed names (section 6.4); its
    parent, side, segment and weight checks wait for the rig GLB. The ride mount is neither named nor here (the
    contact refs point to a bicycle). The register is not readable here.

## 11. Needs

- **From AgentGPT:**
  - the rig GLB `meshy-cda9f2ed.glb`, for the joint map's checks;
  - the zips: `edon-meshy-qa-evidence-2026-12-19.zip`, rig-walk, run-jump, ride-swim, or the five clip GLBs;
  - the mount it used for ride (the bicycle model), with the rider's placement on it;
  - the 26-gate register (revision 7), readable here.
- **From Sigma:**
  - OK to change the two placement numbers in the playtest `main.gd`;
  - a worker-thread parse in `scan_tile()`, or OK to parse outside Sigma's text;
  - a seat socket on the mounts;
  - the real-island builder fixed for the export's extent (photo, heights, `naip_land()`), or OK for Ezra to rebuild
    the island data with it (section 2.2); until then the world re-registers the photo only.
- **From Steven:**
  - a grade of the clipped road strips with the island photo re-registered (`visual/photo_tiles_as_built_vs_export.jpg`,
    `visual/tiles_v9102_vs_clip.jpg`, `visual/watermap_clip.jpg`);
  - a grade of the parapets (`visual/parapets_w10.jpg`) and a look at the interior sheet;
  - where the 138 repaired animals go;
  - the push OK when ready.

## 12. Reproduce

Run from `edon_studio/` with Godot 4.4.1 (headless, plus xvfb for the multimesh runs):

    bash map_maker/run_world.sh ROUND5_PROJECT ROUND2_PROJECT OUT_DIR GODOT_BIN   # both passes, stream tests, slice check, interior test, shots
    python3 -m pytest -q tests             # 525 passed (the clip commit: 504; the first pass: 495)

**VERIFIED once, end to end:** `run_world.sh` from Sigma's round-5 and round-2 projects in a new output folder.
It exited 0 after 30 min 34 s on this container (4 cores, llvmpipe); logs are in `logs/run_world_end_to_end/`.
- Every step passed: street dump, `anchors --street`, verify (83 textures, 0 problems), both stream tests (124/124
  each), the one-frame stream test, the slice check at a yield on every slice point (10/10), the interior test (19/19)
  and 11 renders.
- The street anchors it made are byte-identical to the evidence copy (SHA-256 c589e1282a42c742…).
- The interior's near-white numbers repeat exactly. The Ponce street render and the interior renders are
  byte-identical to the development run's. The two tile overviews differ in 1.4% of their pixels, by at most 10 of 255.

**VERIFIED again with the clip** (the same command and code as the clip commit, a new output folder,
`logs/run_world_end_to_end_clip/`). It exited 0 after 28 min 32 s.
- Every step passed: street dump, `anchors --street` with the clip (the default), verify (83 textures, 0 problems),
  both stream tests (140/140 each), the one-frame stream test, the slice check (10/10), the interior test (19/19) and
  11 renders.
- Its clipped anchors are byte-identical to the development run's (SHA-256 0b2f6aba5d3c78ea…). Its street dump and
  V9.10.1 anchors are byte-identical to the first end-to-end run's (`street_dump.json` 4be537d706d2f315…, `anchors.json`
  077c1119310da909…).
- The Ponce street render and 9 of the 10 interior renders are byte-identical to the first end-to-end run's. The
  phone-width door render moved by less than a pixel: this walk-in ran 2,093 frames against 2,084 and left the building
  one frame earlier, because physics steps follow real frame time here. The tile views change where the clip removed
  plate.

**The close-out was run on the clip's development project, not end to end** (`scripts/run_closeout_final.sh`,
`logs/closeout_final/`). Its six map scripts (`exterior_v2.gd`, `interior_cell.gd`, `interior_test.gd`,
`scan_tile_node.gd`, `tile_streamer.gd`, `world.gd`) are byte-identical to this commit's; `run_world.sh` copies the same
files, so the steps that differ end to end (street dump, anchors, verify) are the clip commit's, unchanged.
- The shots with `--island-texture as-built` first (to see the parapets' colour early), then stream test 141/141,
  slice check 10/10, interior test 19/19 and the shots re-registered (the default).
- Interior renders: byte-identical to the second close-out run's except the two back-outside views, whose top rows
  show the parapets. Against the first run, the 1920 × 1080 door render and both downstairs renders are byte-identical
  too; the phone-width door render and the upstairs renders differ where the walker stood when the shot was taken,
  and the follow views by the camera that follows it (physics steps follow real frame time, as above).

The clip's measurement scripts (run with `python3 -I`; MAP_MAKER = `edon_studio/map_maker`):

    scripts/clip_analyse.py MAP_MAKER boriken_real.json ROUND5_DATA STREET_DUMP      # growth over water per kind, anywhere vs past the photo
    scripts/clip_green_over_water.py MAP_MAKER boriken_real.json ANCHORS...          # measurements/clip_green_over_water.txt
    scripts/clip_pieces.py MAP_MAKER V9101_ANCHORS STREET_ANCHORS STREET_DUMP        # measurements/clip_detached_pieces.txt
    scripts/clip_watermap.py MAP_MAKER boriken_real.json V9101_ANCHORS FIRST_PASS_ANCHORS OUT.jpg CLIPPED_ANCHORS STREET_DUMP
    scripts/clip_anchors_summary.py ANCHORS LABEL OUT.json                           # measurements/anchors_clip_summary.json
    scripts/tiles_clip_ab.py BEFORE_RENDERS AFTER_RENDERS OUT.jpg                    # visual/tiles_v9102_vs_clip.jpg

The island photo (section 2.2; DEM_TIF = Sigma's `raw/usgs_elev_3DEPElevation.tif` from the real-island package):

    scripts/photo_registration.py MAP_MAKER boriken_real.json naip_island.png DEM_TIF ANCHORS...   # measurements/photo_registration.txt
    scripts/photo_vs_coast.py MAP_MAKER boriken_real.json naip_island.png OUT.png                # visual/photo_vs_coast.png
    scripts/photo_crops.py MAP_MAKER boriken_real.json naip_island.png ANCHORS OUT.jpg            # visual/photo_coast_as_built_vs_export.jpg

The character tools (run from `edon_studio/`; `scripts/run_hero_capsule_lod_map.sh` has the exact runs):

    python3 -I acceptance/capsule_fit.py HERO.glb --out capsule.json --compare interior_walker=0.36,1.76 --scale 0.25
    GODOT --path LOD_PROJECT --script res://lod_probe.gd -- --scene res://HERO.glb --out res://lod_probe.json   # under xvfb
    python3 -I acceptance/rig_map.py acceptance/ual65_template_joints.json SMARTRIG.glb --out map.json --md map.md

With AgentGPT's rig GLB as the second argument of the last command, the parent, side, segment and weight checks run
too (exit 3 on an AMBIGUOUS row or a failed parent or side check).

The evidence run scripts are in `scripts/`. They use this session's scratch paths, and the game-builds folder is
`$GAME_BUILDS_DIR`. Data: (c) OpenStreetMap contributors (ODbL); USGS 3DEP/NAIP public domain; no Google data.
