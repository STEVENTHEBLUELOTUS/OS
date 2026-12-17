# V9.10: the map maker at Boriken anchors, the pack intake, and where training stands (2026-12-16)

**Pushed 12-16** (commits 85bd058 + ac81796, with Steven's approval; it was local only when written). **Tablet NOT
RUN.** The renders here are for Steven's visual grade, which governs; nothing in this folder is a visual sign-off.

Focus, as Sigma corrected it on 12-16 (relayed by Steven): **(1) the map maker, (2) training all the neural networks
on the Ip-Man_Sensei corpus.** Characters and the texture re-bake are parked; the re-bake's finished state is recorded
in `../v910_council_pack/PARKED.md`, with no further work on it.

Labels: VERIFIED (measured from bytes here), ARITHMETIC ONLY (a sum or ratio of stated numbers), UNVERIFIED (no bytes
here), NOT RUN.

## 1. The ten zips: what arrived, where, and what is in them

Zips **06-10 arrived** (uploaded 12-16, 09:09-09:10). Zips **01-05 have not arrived.** Measured with
`edon_studio/pack_intake.py` (section 7) on the five files: `measurements/intake_zips_06_10.json`,
`logs/intake_zips_06_10.log`.

| Zip | Location | Bytes (Sigma's size) | SHA-256 | What it holds (measured) |
|---|---|---|---|---|
| 01 | not received | (43.9 MB) | | Sigma's list: Sofia 4,300 build, elders, UAL65 template, QA overlay, garment library, lady anatomy, ANSWERS, MANIFEST_SHA256.json |
| 02 | not received | (17.5 MB) | | Sigma's list: big3 4,300, IPMAN/ViewSkit PINO grade zips, chaos rows, WeightNet/garment npz, training code + notebook, 64-row samples |
| 03 | not received | (90.1 MB) | | Sigma's list: GPU data enmd_bodies76 (split) |
| 04 | not received | (52.4 MB) | | Sigma's list: enmd_full (split) + map/anim |
| 05 | not received | (70.6 MB) | | Sigma's list: characters 76, parts 1-3 |
| 06 | `/mnt/user-data/uploads/a2ce85df-2b2d-4414-b2f9-a03b7486aa6f/Zip 06.zip` | 76,444,674 (76.4 MB) | 2921d0b41070… | characters 76 parts 4-6 (16 + 14 + 2 GLBs), EZRA76_FINGER_SAMPLE, IDENTITY_FIX_GRADE, the 76's manifest and verify report |
| 07 | `/mnt/user-data/uploads/b8f8329a-2f82-447b-87c1-8a1ba9d1ae97/Zip 07.zip` | 73,892,693 (73.9 MB) | c4331a6b2d89… | MAP_MAKER_BORIKEN_REAL (2 parts), ROUND2 (2 parts) and BORIKEN (macro): all MATCH |
| 08 | `/mnt/user-data/uploads/12ccf2a5-9820-446a-bb02-fb29948a71f7/Zip 08.zip` | 98,038,436 (98.0 MB) | 94318d1a6512… | VC_SA_GRAPHICS5 (round 5, 4 parts): MATCH; its report |
| 09 | `/mnt/user-data/uploads/cf8a6664-27a8-4e82-92d6-f5f60be62158/Zip 09.zip` | 88,961,191 (89.0 MB) | cf462d804db2… | VEHICLES, ANIMALS_BORIKEN_WILDLIFE, VC_SA_GRAPHICS2 (3 parts): all MATCH |
| 10 | `/mnt/user-data/uploads/5198e702-b46e-464c-8396-e02343059e16/Zip 10.zip` | 97,586,751 (97.6 MB) | bd7d5bcad2d1… | COUNCIL_HANDOFF_V2, LADY_ANATOMY, LADY_ORION_PACK, MAP_MAKER_MOM, BORIKEN_PLAYTEST (2 parts, MATCH), 4 reports |

Full SHA-256 values and every member are in the JSON. Per inner zip, the JSON also counts files and bytes by
extension (`contents`).

- Every member's CRC is good in all five zips, and each zip's size matches the size Sigma gave to 0.1 MB (VERIFIED).
- 17 inner files, rejoined from their parts or copied: **8 MATCH** Sigma's handoff-v2 `MANIFEST_SHA256.json` by
  SHA-256 and size, **0 MISMATCH**. 9 are not listed in that manifest: the character parts, finger sample, identity
  fix, handoff v2 itself, the two lady zips and the Mom map. No key-named member; no zip inside an inner zip.
- **No training files in zips 06-10** (VERIFIED from bytes): 0 .npz/.npy, 0 safetensors and 0 pickle checkpoints in
  any inner zip. By Sigma's list the corpus is in zips 02-04.

Manifest zips that did not arrive (the intake names them): 11 files, 939,166,821 bytes.

| File | Bytes | SHA-256 | Where Sigma put it |
|---|---|---|---|
| GPU_DATA_V2.zip | 155,353,651 | 77706d36c676529a9de0cb559c16dfa94a90758bceb69b9e69dbedd2f445fea5 | zips 03-04 (split): the training data |
| IPMAN_PINO_2026-12-16_GRADE.zip | 17,750 | d977dfd4831bcb03… | zip 02 |
| VIEWSKIT_PINO_2026-12-16_GRADE.zip | 49,401 | 32cea0bf93d28443… | zip 02 |
| MAP_MAKER_ROUND8 / 9 / 10 / 11 (2026-12-15) | 150,193,840 / 137,971,878 / 155,786,942 / 111,358,507 | 8a2ad413… / 2956f6da… / 2b542c85… / 0b494bd8… | none of the ten zips |
| VC_SA_GRAPHICS / 3 / 4 (2026-12-16) | 49,770,900 / 67,958,578 / 110,685,984 | 7c6234fb… / 7fc620bc… / f7728707… | none of the ten zips |
| ORION_ARCH_2026-12-15_GRADE.zip | 19,390 | 0b832e00… | none of the ten zips |

The map maker as built needs none of the last eight: round 2 carries the round-11 tile, and graphics 5 is the latest
graphics round. Sigma to confirm they are superseded.

ARITHMETIC ONLY: zips 03 + 04 as Sigma described them come to 142.5 MB, less than GPU_DATA_V2.zip's 155.35 MB. They
can hold it only if the outer zips compress it (npz files saved without compression do compress) or if they hold part
of it. The intake's SHA-256 match will settle it.

## 2. "Map tiles 7,490": VERIFIED, and it counts buildings, not tiles

7,490 is the number of buildings in Sigma's four round-5 scan tiles: Viejo San Juan 1,232 + Santurce 1,805 + Ponce
2,352 + Mayagüez 2,101 (from the scan JSON bytes). Sigma's Godot run prints the same, and it reproduces here:
`VC_SA5_TEST PASS vsj=[1232, 459] santurce=[1805, 480] ponce=[2352, 149] mayaguez=[2101, 268] scan_buildings=7490
scan_roads=1356` (`logs/round5_reproduction.log`). So: **4 tiles, 7,490 buildings, 1,356 roads.**

That PASS line is a plain `print` with no condition (`scripts/main.gd:456` of round 5; `atlas_cells=10` in it is a
literal), so nothing in round 5 can fail it. The counts were checked against the scan bytes, not taken from it.

## 3. "Training V9 at 262.5M": ARITHMETIC ONLY, UNVERIFIED

The figure is Sigma's sum in handoff v2 `reports/training_v9_2026-12-16_REPORT.md`: "Total best-8 params:
262,543,798 (~3.3% of 8B)", from the Kaggle notebook's Version 9 output (`metrics_v8_merged.json`, `out_v8/`,
`out_v8b/`, `out_v8c/`; fp16 checkpoints). Neither the metrics nor a checkpoint is here: they are not in zips 06-10,
kaggle.com is not on this session's network allowlist, and there is no GPU (4 CPU cores).

- Its own arithmetic holds: 262,543,798 / 8,000,000,000 = 3.28%, and the v8 total of 356,423,478 / 8 nets = 44.55M
  per net, matching "~44-45.6M params/net".
- The checkpoints cannot be in the pack: 262,543,798 fp16 parameters are 525,087,596 bytes, more than zips 01-05
  together (274.5 MB by Sigma's sizes).
- The checks that will verify it once the bytes are here are fixed in section 7.

## 4. Map maker: Sigma's scan tiles at their Boriken anchors, streamed

Sigma's round 5 ended with "Still 0.25-scale dioramas side by side, not streamed 1:1 cities placed at Boriken-map
anchors … Next: place tiles at Boriken anchors + streaming swap". V9.10 builds that, without changing Sigma's files:
the round-5 and round-2 projects are inputs only, and every copy is namespaced.

**Inputs, checked first.** Round 5 (zip 08, VC_SA_GRAPHICS5) rerun here: 8 of 8 renders byte-identical to the
renders Sigma shipped (`measurements/round5_reproduction_compare.json`). Round 2 (zip 07, ROUND2) is the island. Both
projects' game textures generate mipmaps (section 6).

**Tools** (`edon_studio/map_maker/`):
- `boriken_anchors.py ISLAND_JSON SCAN_DIR OUT.json [--tile-scale 0.25]`: places each scan tile at its city on the
  island with Sigma's own projection (it reproduces all 77 island cities, worst 0.05 units) and reads the island
  ground there. For each footprint it lists the island buildings, trees, rocks and lamps centred in it, which of them
  stand above the tile floor (hidden while the tile is shown), the terrain vertices under it, and whether it covers
  the round-11 inset. It also finds tiles that overlap (exclusive pairs) and the largest scale at which they would
  not. Exit 3 when the island and the scans do not fit together.
- `godot/tile_streamer.gd` + `godot/scan_tile_node.gd`: each tile goes UNLOADED → LOADED (built, one per frame,
  inside the load radius) → SHOWN (inside the show radius) → LOADED (beyond 1.1 × the show radius) → freed (beyond
  the unload radius). While a tile is shown, the island under it gives way:
  - multimesh instances over the footprint and above its floor are shrunk to nothing;
  - merged terrain and road meshes are swapped for lowered copies (vertices under the footprint drop to the floor
    and feather back up over 100 units);
  - other meshes and labels over it are hidden;
  - the round-11 inset hides when its plane overlaps the footprint.

  Leaving restores the island exactly (the original buffers and mesh objects; the test compares them). Exclusive
  tiles swap within one frame.
- `godot/world.gd`: loads the island and the anchors; `--stream-test` flies a scripted route, `--shots` renders.
- `assemble_world.py build ROUND5 ROUND2 ANCHORS OUT` and `verify OUT`: copies both projects into one, namespacing
  the island's script and imports (paths only, each rewrite undo-checked). It refuses anchors computed from other
  files (SHA-256 of the inputs), any texture import without mipmaps and uid collisions. It writes PROVENANCE.json
  (`measurements/world_provenance.json`; scratch paths shown as `$SCRATCH`).
- `mipmap_audit.py PROJECT [--skip DIR ...] [--json R] [--fix-copy OUT]`: section 6.
- `run_world.sh ROUND5_PROJECT ROUND2_PROJECT OUT_DIR GODOT_BIN`: the whole chain; exit 0 only when every step
  passes.

**Run** (Godot 4.4.1 official, xvfb + Mesa llvmpipe, GL Compatibility; 4 min 13 s end to end):

| Step | Result |
|---|---|
| anchors | 77 cities reproduced (worst 0.05 units); 4 tiles placed (table below) |
| assemble | 179 files, 25 rewritten (island paths only), 59 round-5 + 24 island textures, every import with mipmaps |
| Godot import (headless) | 0 errors |
| verify | PASS, 83 textures, 0 problems |
| mipmap audit | 83 of 83 |
| stream test | **STREAM_TEST PASS checks=70 frames=257** |
| renders | 11 at 1920×1080 (`visual/world_streaming_sheet.jpg`) |

Tile placement (`measurements/anchors.json`, `logs/world_anchors.log`):

| Tile | Island anchor (x, z) | Ground | Footprint at 0.25 | Island instances centred over it | Of those, above its floor (hidden while shown) | Round-11 inset |
|---|---|---|---|---|---|---|
| Viejo San Juan | 2126.58, −1632.46 | 9.34 | 525.25 × 476.75 | 71 lamps | 71 lamps | hidden |
| Santurce | 2412.24, −1499.74 | 12.0 | 472.5 × 421.5 | 220 lamps | 220 lamps | hidden |
| Ponce | −1053.77, 1380.29 | 12.0 | 472.5 × 421.5 | 145 buildings, 16 trees, 250 lamps | 129 buildings, 16 trees, 250 lamps | |
| Mayagüez | −4392.82, 119.45 | 13.07 | 472.5 × 421.5 | 184 buildings, 24 trees, 39 lamps | 180 buildings, 24 trees, 39 lamps | |

The stream test (`logs/world_stream_test.log`) flies: island centre → just inside Mayagüez's load radius (loaded,
island untouched) → Mayagüez → Ponce → Viejo San Juan → Santurce → island centre. At every stop it checks:
- each tile's state;
- that the island instances hidden equal the anchors' list;
- poke-through 0 (no island instance, vertex or node above the floor inside a shown tile);
- that the tile built its scan's buildings and roads (for example Mayagüez [2101, 268]);
- the inset's visibility and the tile's position.

At the end it checks that the island is restored exactly, the inset is visible, no tile is left, two overlapping
tiles were never shown together, loads equal frees, and the Viejo San Juan → Santurce swap happened in one frame
(frame 184).

Build time per tile on this CPU renderer, as [tile ms, swap lists ms]: Viejo San Juan [375, 26], Santurce [215, 23],
Ponce [514, 22] and [451, 22], Mayagüez [385, 20]. That is a 215-514 ms main-thread hitch per build here; the tablet
is not measured.

Rerun stability: the same chain run twice gives the same renders except the animated sea. In every render 99.83-100%
of the changed pixels are sea-coloured in both runs, the largest difference is 18 of 255, and the Ponce street view
is identical (`measurements/render_rerun_compare.json`).

**What Steven will see, and the open items** (from the renders; his grade governs):
1. **Scale.** At 0.25 the Viejo San Juan and Santurce tiles overlap (67,461.8 square units; anchors 315 units apart),
   so they are an exclusive pair: one is shown at a time, swapping in one frame. They would sit side by side only at
   0.1432 or smaller. Decision for Steven and Sigma: keep 0.25 with the swap, or go to 0.143 or below.
2. **The hybrid-scale edge.** Island-scale buildings stand next to the 0.25 tile (w11): the tiles are a quarter of
   real size, the island's buildings are not.
3. **Base slabs.** Each tile's round-5 base slab shows as a flat plate around it: light blue over the sea at Viejo
   San Juan and Santurce, green at Ponce and Mayagüez (w02, w04, w06, w08). Trimming it to land is open.
4. **Terrain cut at Mayagüez.** Island terrain under the footprint reaches 52.6; it is lowered to the tile floor
   (12.57) and feathers back over 100 units.
5. 4 Mayagüez and 16 Ponce island buildings lie entirely below the tile floor. They stay as they are (out of sight
   under the tile) and are not counted as hidden.
6. **The 215-514 ms build hitch** (above). Building off the main thread or in slices comes before the tablet run.

## 5. Sigma's Mom map (zip 10): every claim verified, and one finding

MAP_MAKER_MOM_GRADE.zip (SHA-256 17bb67b72d79fad8…, 145 files, CRC OK). I read the code before running it (stdlib +
PIL; it writes only in its own folder and a temporary OBJ) and ran it on a copy.
- Unit tests: **11 of 11** pass when discovered (`python3 -I -m unittest discover -s tests`). Run as a script the
  file runs only 5, because `unittest.main()` comes before three of its four test classes (`logs/mom_unittests.log`).
  Run them by discovery.
- `probe_mom.py`: PROBE PASS checks=67 fails=0. `probe_stairs_roofs.py`: PROBE PASS checks=53 fails=0.
- Godot 4.4.1: MAP_TEST PASS checks=36 fails=0 for the block and for the city.

**Finding: all 54 texture imports have `mipmaps/generate=false`** (`measurements/mipmap_audit_mom.json`), while its
loader asks for `TEXTURE_FILTER_LINEAR_WITH_MIPMAPS`, so distant roofs and paving shimmer. This is the "default-false
trap" Sigma's rules name.
- A copy with only those 54 lines changed (`mipmap_audit.py --fix-copy`) imports cleanly and passes MAP_TEST 36/36
  for the block and the city.
- It renders smoother: 13-31% of pixels change, and the high-frequency energy (mean |Laplacian|) drops 16-35% (city
  aerial 30.9 → 20.0; `measurements/mom_mipmap_compare.json`, `visual/mom_mipmaps_before_after.jpg`).
- The same inputs rendered twice change 0.0% (`measurements/mom_rerun_check.json`), so the difference is the
  mipmaps alone.

Sigma's original is untouched; the fix is Sigma's to take (one line per import, or a reimport with mipmaps on).

BORIKEN_PLAYTEST (zip 10): rejoined from 2 parts, MATCH, 169 files, 46 of 46 texture imports with mipmaps
(`measurements/mipmap_audit_playtest.json`). Its "BORIKEN_PLAYTEST PASS buildings=14 vehicles=15 animals=16" is
Sigma's claim; not rerun here.

## 6. Mipmap audit of every map project

| Project | Texture imports that generate mipmaps |
|---|---|
| V9.10 world (assembled) | 83 / 83 |
| Round 5, VC_SA_GRAPHICS5 | 59 / 59 game textures. Its 18 other imports are Sigma's screenshots in `godot_project/renders`, skipped (59 / 77 without the skip) |
| Round 2, BORIKEN_ROUND2 | 24 / 24 |
| BORIKEN_REAL | 2 / 2 |
| Playtest | 46 / 46 |
| Mom map, as shipped | **0 / 54** |
| Mom map, fixed copy | 54 / 54 |

Files: `measurements/mipmap_audit_*.json`, `logs/mipmap_audit_*.log`. `--skip` paths are relative to the project
folder given.

## 7. Training lane: ready, blocked, and the checks set in advance

**Ready:** `edon_studio/pack_intake.py OUT_DIR ZIP [ZIP ...] [--manifest MANIFEST_SHA256.json ...]` takes zips 01-05
the moment they arrive.
- It checks every member's CRC and names every damaged member.
- It rejoins `NAME.part_aa, _ab, …` across all the zips given (a split file may straddle two zips) and copies whole
  inner zips.
- It matches each inner file against the manifests (including a `MANIFEST_SHA256.json` inside a zip): MATCH,
  MISMATCH, NOT IN MANIFEST or UNREADABLE. It names the missing parts and the manifest zips that never arrived.
- It lists training files without loading them: .npz/.npy from their headers (object arrays flagged), safetensors
  from their JSON header (parameters by dtype), and torch/pickle checkpoints by size and storage bytes. Nothing is
  ever unpickled.
- Key-named members are never read, extracted or named.

On zips 06-10 it takes 3 s (warm cache).

**Blocked**, each with what unblocks it:
- **The corpus:** zips 01-05 (GPU_DATA_V2.zip, the chaos rows, WeightNet/garment npz, the PINO grade zips).
- **The checkpoints and metrics:** the Kaggle Version 9 output (`metrics_v8_merged.json` and the per-net bests in
  out_v8/out_v8b/out_v8c and v6b/v7b), about 525 MB at fp16. This needs a separate download, or kaggle.com allowed in
  this environment with a Kaggle API key saved as a network secret.
- **Training itself:** a GPU. Eight residual MLPs of about 44.5M parameters each are not a real job for 4 CPU cores.
  Training continues on Kaggle, on Steven's quota: check the quota before any commit, and never start a duplicate
  commit.

**Checks fixed now, before the bytes arrive** (nothing is trained or claimed until they hold):
1. GPU_DATA_V2.zip: SHA-256 77706d36c676529a9de0cb559c16dfa94a90758bceb69b9e69dbedd2f445fea5 and 155,353,651 bytes
   (MATCH in the intake).
2. Rows: "703,191 rows v2" (handoff v2) equals the sum of the first dimension of the corpus arrays, read from their
   headers.
3. Parameters: 262,543,798 equals the sum over the 8 merged-best checkpoints, chosen per net from
   `metrics_v8_merged.json` (never newest = best). At fp16 with weights only, that is 525,087,596 storage bytes.
4. Per-net metrics equal the report's merged best: anim_screener_v2 bal_acc 0.961806 (v6b), map_collision 0.985153,
   map_tag 0.642745, chaos_control_v2 rmse 0.173957 (the bar), garment_verts 0.888293 (v7b), enmd_bodies76 rmse
   0.001528 (v6b; the v8/v8c bodies76 checkpoint regressed to 0.005933 and is not used), enmd_full 0.035488,
   weightnet top4_mass 0.990041 (v7b).
5. PINO parity 0.0 (simulator only) from the IPMAN and VIEWSKIT grade zips.

## 8. Tests

- `tests/test_map_maker_v910.py`: 17 tests (anchors and their refusals, the assembler's refusals, the mipmap audit
  and fix-copy). The inset test fails on the earlier "anchor inside the inset" rule, which would have left the inset
  plane drawn over Santurce.
- `tests/test_pack_intake_v910.py`: 11 tests. 10 fail on the intake's first version (rebuilt from this session's
  transcript, never committed); the 11th, which runs it with `python3 -I` from an empty folder, passes on both. How
  the first version failed:
  - a missing middle part: crash (`OSError: [Errno 22] Invalid argument`);
  - a damaged member: crash (`BadZipFile: Bad CRC-32`);
  - a truncated upload: crash (`BadZipFile: File is not a zip file`);
  - a key-named member: its name written into INTAKE.json (checked directly);
  - refusals: the output folder was created before refusing, the same zip given twice was not refused, and a
    manifest that does not parse gave a traceback;
  - no leading-gap or `az → ba` gap detection, no nested-zip arrays, no checkpoint listing, no not-received list.
- Full suite: `pytest_full.txt`.

## 9. Not run / open

- Tablet (Tab A9+): NOT RUN. Frame time, the build hitch and memory there are unmeasured.
- Steven's visual grade of the world renders: pending.
- Zips 01-05 and the Kaggle output: not received. All training work waits on them, and on a GPU.
- The council doc is unchanged (rev 15).

## Files

- Code: `edon_studio/map_maker/` (boriken_anchors.py, assemble_world.py, mipmap_audit.py, run_world.sh,
  godot/tile_streamer.gd, godot/scan_tile_node.gd, godot/world.gd), `edon_studio/pack_intake.py`.
- Tests: `edon_studio/tests/test_map_maker_v910.py`, `edon_studio/tests/test_pack_intake_v910.py`.
- Here: `measurements/` (anchors, intake, provenance, mipmap audits, render comparisons), `logs/` (every run's
  output), `visual/` (two contact sheets; map data © OpenStreetMap contributors, ODbL; imagery USGS NAIP, public
  domain).
