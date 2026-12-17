# V9.10.1: plates trimmed to the buildings, tile builds spread over frames, zips 02-04 taken in, and the audit (2026-12-17)

**Local commit, not pushed** (Steven approves every push; V9.10 = 85bd058 + ac81796 was pushed on 12-16). **Tablet
NOT RUN.** The renders are for Steven's visual grade, which governs; nothing here is a visual sign-off.

Focus (Sigma's correction, relayed by Steven 12-16): **(1) the map maker, (2) training all the neural networks on the
Ip-Man_Sensei corpus.** Steven's decisions of 12-16: push the two V9.10 commits, keep the map at quarter scale, trim
the base plates to the buildings, spread tile building over several frames, take in zips 02-04 and run the PINO
comparison against 0.173957. Steven's follow-up: audit the progress toward replacing Meshy, Tripo, Blender, Sculpt+,
Nomad, Unreal, Unity and Godot, and the Kaggle/data state. **That audit is in `AUDIT.md`.**

Labels: VERIFIED (measured from bytes here), CONTRADICTED, ARITHMETIC ONLY (a sum or ratio of stated numbers),
REPORTED / UNVERIFIED (no bytes here), NOT RUN. Paths: `$SCRATCH` is the session scratchpad.

## 1. The push

85bd058 and ac81796 were pushed to `claude/edon-runner-packager-setup-u9923k`; `git ls-remote` shows the branch at
ac817961f6b36892bb2f22159aba12fa2a89eeaf (VERIFIED, 12-16). GitHub answered "This repository moved. Please use the new
location: https://github.com/STEVENTHEBLUELOTUS/OS.git". The push went through the redirect, and this checkout's
remote URL is unchanged.

## 2. Zips 02, 03 and 04, one by one

`edon_studio/pack_intake.py` (format /3) on the three zips: `measurements/intake_zips_02_04.json`,
`logs/intake_zips_02_04.log`. **PASS: every member's CRC is good, 0 damaged, 0 key-named members, 0 MISMATCH.**

| Zip | Bytes | SHA-256 | Members | What it holds (measured) |
|---|---|---|---|---|
| 02 | 17,476,807 | 61780f8eb1baaeaaa86eeeb228bc93c9b398e63b0018bc249d7274b12e268c9c | 24 | 3 grade zips that **MATCH** Sigma's handoff-v2 manifest (IPMAN_PINO d977dfd4…, VIEWSKIT_PINO 32cea0bf…, ORION_ARCH 0b832e00…); data v2: chaos_control_v2.npz (63,961 B), weightnet.npz (12,586,863 B), garment_verts.npz (594,085 B), README_DATA_V2.md, REAL_DATA_V2_REPORT.json; training code (edon_gpu_train.py, export scripts, scaled_models.py, SCALE_PLAN.md, README.md, the notebook); 3 samples of 64 rows; the IPMAN PINO code; the big3 4,300 GLB (parked lane) |
| 03 | 90,144,334 | 70e8bcd7a157a12f3953ff09ee70de4f9c49df42df6893ea9a123c9969df7dbd | 5 | enmd_bodies76.npz in 4 parts + REJOIN.txt, **rejoined: 90,143,505 B**, SHA-256 e422cf6d1e071b5a0b60c7f2dcd58e209aba19534ddf4e171721fd7b86a04870 |
| 04 | 52,382,976 | 1c1f3bb56bb8ac49fc800e9a32806d5c5416a8c5f35dfbc25f7eac2a0eeaaa7c | 7 | enmd_full.npz in 3 parts + REJOIN.txt, **rejoined: 52,150,208 B**, SHA-256 54c9a3c2aa5b82aaab2c35803913229c611ed25db1b3bf2a586efbf5d1d9e7e4; map_elements.npz (205,688 B); anim_screener_v2.npz (24,769 B); GPU_DATA_V2_PARTS_MANIFEST.json |

Manifest results: 13 inner files, **3 MATCH, 0 MISMATCH, 10 NOT IN MANIFEST**. The 10 are the npz files: no manifest
received lists them. Both REJOIN notes say the whole-file SHA-256 is in `MANIFEST_SHA256.json`. The handoff-v2
manifest does not have them, so it is probably zip 01's. Until it arrives, the npz bytes cannot be tied to Sigma's own
hashes; their shapes and rows are verified (section 3).

**GPU_DATA_V2:** the parts manifest in zip 04 describes GPU_DATA_V2.zip (155,353,651 B, SHA-256 77706d36…) split
into 4 part zips. **None of the 4 arrived; the content came as loose npz instead.**

The intake's "not received" list (20 names) counts this run only. 8 of the 20 arrived in zips 06-10 (V9.10). Across
both runs, 12 are still missing:
- GPU_DATA_V2.zip and its 4 parts (5): the content is here as loose npz;
- MAP_MAKER_ROUND8-11 (4);
- VC_SA_GRAPHICS, 3 and 4 (3): Sigma to confirm they are superseded.

**Zips 01 and 05 have not arrived.**

## 3. The training corpus: 703,191 rows VERIFIED, 648,322 distinct

`edon_studio/training_ledger.py` reads each array's header and data: `measurements/training_ledger_zips_02_04.json`.
Repeats: `measurements/training_repeated_rows.json`, `logs/training_shared_targets.log`.

| Dataset | Rows | Arrays (measured) | Groups | Rows that repeat an earlier row exactly |
|---|---|---|---|---|
| enmd_full | 57,830 | x, y 195 floats | 443 clips (largest 1.4%) | 5,647; **30 clips repeat an earlier clip's whole target sequence** (5,410 rows) |
| anim_screener_v2 | 443 | x 18, y 1 | none | 28 |
| enmd_bodies76 | 94,772 | x 260, y 195 | 76 bodies, 43 clips | 8,516; 3 clips repeat an earlier clip (6,612 rows); 9.6% of targets are all zero |
| weightnet | 478,553 | x 12, top-4 joints + weights | 99 sources | 33,669 |
| garment_verts | 43,761 | x 9, y (64 garments) | 64 garments | 6,030 |
| map_elements | 20,814 | x 23, collision, tag (298) | 298 tags (179 with fewer than 10 rows) | 129 |
| chaos_control_v2 | 7,018 | x 39, y 1 | none | 850 |
| **Total** | **703,191** = Sigma's figure | | | **54,869 (7.8%)** |

Some repeated ENMD clips carry the same name twice (Fight_WingChun_SideKick_1, Fight_WingChun_StepPunch_1); one has a
`_paired` copy (Fight_MuayThai_Knee_1). Under random row splits, a repeated row can sit in train and test at once.

## 4. "262,543,798 parameters": REPORTED, ARITHMETIC ONLY

- No checkpoint in zips 02-04: 0 safetensors and 0 pickles (intake JSON, `training_files`).
- The V9 model code is not in the pack. Zip 02's `edon_gpu_train.py` is the 12-14 package: 4 tasks, MLP 512x3; its
  README says "NOT run here".
- The V9 report (handoff v2) describes "XXL residual MLPs [5120,4096,2048,1024]x6, ~44–45.6M params/net".
- The figure stays REPORTED until the Kaggle Version 9 output arrives (section 9).

Sigma's ledger (12-16) checked against the bytes and reports here:
- "6,150x": 262,543,798 / 42,685 = 6,150.7. The arithmetic is right, but it divides the sum of 8 nets by one sculptor
  family (CSNN), which is not among the 8.
- "3.3% of 8B" and "30.5x to go": arithmetic right.
- "AnimScreener 98.5%" and "WeightNet 90.8% top-1" are V3 and V4 figures. The V9 merged best is bal_acc 0.961806 and
  top4_mass 0.990041.
- **CONTRADICTED between documents:** the V9 report says "seed-42 85/15 splits"; the data v2 README and the ledger say
  group splits, never random rows.

## 5. PINO vs the bar 0.173957 (chaos_control_v2), and the noise floor

`neural/tools/chaos_ab.py`: mean, ridge, HGB and Sigma's IpManSenseiBlock (PINO, 1,791 parameters) on three splits,
seeds 42-46. Before PINO ran, the parity gate checked it against Sigma's `ipman_pino.py`: **PASS**, 1,791 parameters
in both, forward differences up to 1.3e-15. `measurements/chaos_ab_*.json`, `logs/chaos_ab_*.log`.

| Split | mean | ridge | HGB | PINO |
|---|---|---|---|---|
| random rows | 0.2004 | 0.1848 | **0.1456** (under the bar on every seed) | 0.1718 ± 0.0049 (3 of 5 seeds under the bar) |
| whole configs held out | 0.1788 | 0.2332 | 0.1265 | 0.2752 (worse than the mean on every seed) |
| whole batches held out | 0.2631 | 0.2848 | 0.2855 | 0.4498 |

- **The bar:** 0.173957 is REPORTED (the v8b rescue; its split is not in hand). PINO clears it on random rows only
  (mean 0.1718; 3 of 5 seeds). A tree model trained in seconds reaches 0.1456. On held-out configs and batches,
  PINO is worse than predicting the mean.
- **The noise floor (VERIFIED):** 4,757 of 7,018 rows share their inputs with another row (2,552 distinct inputs).
  Their targets differ with a standard deviation of 0.1768, so no model can beat that on those rows. HGB's 0.1456 on
  random rows is that floor: 0.1747 on test rows whose inputs were seen in training, 0.041 on unseen ones. **The bar
  sits at the noise floor.** Chaos needs more distinct runs, not a bigger net.
- **Harness fix (test first):** on held-out batches, some input columns are constant on the fitting rows. The old
  standardisation divided by their zero spread. `features()` now zeroes such columns.
  `tests/test_chaos_ab_v9101.py` fails on the old code. Columns per split and seed:
  `logs/chaos_constant_columns.log` (none on random splits, so the random PINO run is unaffected).

## 6. Models trained here on CPU vs the reported V9 nets

`scripts/cpu_baselines.py` and `scripts/cpu_knn.py`, run with `python3 -I` on the rejoined npz (43 s and 28 s on 4
cores): `measurements/training_cpu_baselines.json`, `training_cpu_knn.json`, `training_baselines.json` (trivial
baselines). Random 85/15 row splits like the V9 report's: Sigma used seed 42 only, here seeds 42-46. Same metric names
(sklearn's balanced accuracy).

| Net | V9 reported (about 45M parameters) | Trained here | Trivial baseline |
|---|---|---|---|
| anim_screener_v2 bal_acc | 0.9618 | HGB 0.975 ± 0.028 | 0.5 (majority) |
| map_collision bal_acc | 0.9852 | HGB 0.9987 ± 0.0014 | 0.5 |
| map_tag bal_acc | 0.6427 | random forest 0.807 ± 0.025 | 0.0034 |
| garment_verts bal_acc | **0.8883** | random forest 0.777 ± 0.006 | 0.0156 |
| chaos rmse | 0.1740 | HGB **0.1456** ± 0.0063 | 0.2004 (mean) |
| enmd_full rmse | **0.0355** | ridge 0.0397 | 0.0402 (no motion) |
| enmd_bodies76 rmse | **0.0015** | 1-nearest-neighbour lookup 0.0122 | 0.0366 (no motion) |

The table says three things:
- **Classifiers and chaos:** on 3 of these 5 tasks, a model trained in seconds on a CPU scores higher. On
  anim_screener the two are level within noise: there are 66 test clips, and one clip moves the score 1.5 points.
  The V9 net is clearly higher only on garment_verts.
- **Motion:** enmd_full stays close to "no motion" for every model, including the reported one (12% better on random
  rows). On whole-clip holdouts, ridge (0.0415) and lookup (0.055) do not beat no motion (0.040).
- **bodies76:** with random rows, the nearest training row of 75% of held-out rows is a neighbouring frame of the
  same clip on the same body (same clip, another body: 18%; another clip: 7%; `logs/training_cpu_knn_bodies76_source.log`).
  So a plain lookup is 3x better than no motion. This is the frame leakage Sigma's ledger reported catching in V4. On
  whole-clip holdouts, lookup (0.070) and ridge (0.16 ± 0.13) are worse than no motion (0.03). **The reported 0.0015
  comes from random rows (v6b), so it says nothing yet about new motion. It needs a whole-clip evaluation.**

None of this says trees are better models. It says the reported numbers do not yet show what 262.5M parameters buy.
The next Kaggle run (section 9) measures exactly that.

## 7. Map: quarter scale kept, plates trimmed to the buildings, builds spread over frames

Full pipeline, `run_world.sh` into `$SCRATCH/maps/world_v9101` (12 min 51 s): **exit 0.** Logs in `logs/pipeline_*`,
`stream_test_*`, `slice_check_*`:
- anchors projection 77 cities (worst 0.05 units);
- ASSEMBLED 179 files;
- VERIFY PASS (83 textures);
- MIPMAP 83 of 83;
- **STREAM_TEST PASS 107 checks**;
- one-frame stream test PASS;
- **SLICE_CHECK PASS**;
- 11 renders.

**Quarter scale:** the tiles stay at round 5's 0.25 hybrid scale. VSJ and Santurce still overlap at that scale (5,141
square units, anchors 315 apart), so they stay an exclusive pair: one shown at a time.

**Plates (Steven: "trim them to the buildings").** How it works:
- `boriken_anchors.py --plate trim` (CLI default; the Python `anchors()` keeps `rect` for rollback) and
  `plate_trim.py` give each tile a plate.
- The plate is the ground within 3.0 scan units of a building (`--dilate`), with holes filled. It is drawn as the
  NAIP photo inside the old quad, grass past it, and a skirt down its edge.
- Roads, trees, cars and lamps not wholly on the plate are dropped whole, never cut. Sigma's buildings are untouched:
  0 building vertices fall outside the plate on every tile.
- The island under a shown plate gives way by the plate's own band and is restored exactly when the tile hides.

| Tile | Plate vs round 5's slab | Pieces | Roads kept | Trees kept | Cars | Lamps | Island instances hidden while shown |
|---|---|---|---|---|---|---|---|
| Viejo San Juan | 22.7% | 4 | 1,808 of 2,541 | **48 of 240** | 40 of 55 | 29 of 40 | 0 |
| Santurce | 45.6% | 1 | 2,129 of 2,791 | 133 of 240 | 60 of 74 | 45 of 55 | 146 |
| Ponce | 48.8% | 1 | 475 of 805 | 227 of 240 | 81 of 99 | 54 of 69 | 236 |
| Mayagüez | 46.2% | 3 | 1,261 of 1,795 | 147 of 240 | 75 of 93 | 45 of 63 | 169 |

**Builds over several frames (Steven: "spread tile building over several frames").**
- `scan_tile_sliced()` is Sigma's round-5 `scan_tile()` text with 12 whole lines `if _over(): await slicer.next()`
  added and nothing else changed.
- At setup the streamer strips those lines and checks that the rest equals `main.gd`'s `scan_tile()` (SHA-256
  a098c7c9…). If it ever differs, the streamer builds with Sigma's own function in one slice.
- Textures load on loader threads first. The trim and the give-way lists also yield.
- `world.gd --slice-ms 4` is the world default; `--slice-ms 0` is the V9.10 one-frame build, and the streamer's own
  default stays 0 (rollback).

| Build | Streamer work, worst frame | Frames a build spans | Whole frames (llvmpipe software GL): median / 99th / max |
|---|---|---|---|
| sliced, 4 ms budget | **12.43 ms** (10 frames over 8 ms) | 94-119 | 159.5 / 582.7 / 653.9 ms |
| one frame (V9.10) | **863.59 ms** | 1 | 400.2 / 785.8 / 1,304.4 ms |

Whole-frame times here are dominated by software rendering (no GPU), so streamer work is the measure that carries to
the tablet. **Tablet NOT RUN.**

**Same result, checked three ways:**
1. **Byte compare in Godot.** `world.gd --slice-check` builds each tile twice: in one call, and sliced with a 1 µs
   budget (3,211 to 6,316 slices per tile). It compares every node, mesh array, material, count and give-way list
   exactly: **4 of 4 tiles identical** (`logs/slice_check_us1*.log`; also PASS at a 2 ms budget).
2. **Negative control.** Three planted one-value changes in a scratch copy were all caught, and the check FAILs as it
   should: trees 240 to 239, tree roughness 0.95 to 0.94, road height 0.09 to 0.0901
   (`logs/slice_check_negative_control.log`; this log predates the tag fix, so its lines say STREAM_TEST).
3. **Renders.** Against the earlier one-frame trimmed run: Ponce street is byte-identical. In the other 10 renders
   only water pixels differ, by at most 12 of 255 levels; the water shader animates, and the shots are taken at
   different times (`logs/renders_sliced_vs_one_frame_trim.log`).

**Renders:**
- `visual/tiles_before_after.jpg`: the four tiles, V9.10 slab vs V9.10.1 plate.
- `visual/edges_before_after.jpg`: island overview, Ponce street, Mayagüez edge.
- `visual/give_way_v9101.jpg`: the island where each tile stands, with the tile hidden.
- `visual/plates_preview.jpg`: the plates from above.

**For Steven's grade:**
- Away from the buildings, the plate drops street life: Viejo San Juan keeps 48 of 240 trees and 71% of its road
  segments.
- The island's own roads and bridges now show around the tiles; before, they were under the slab.
- The 3.0 dilation is the knob: a larger value keeps more ground, roads and trees.

## 8. Tests

- Full suite: **460 passed** in 187 s (`pytest_full.txt`; V9.10 had 425, and the 35 new tests are listed below).
- New in V9.10.1, each written to fail on the old code:
  - `test_plate_trim_v9101.py` (10);
  - `test_slice_build_v9101.py` (4: the copy hashes to Sigma's function less its yield lines; exactly 12 whole yield
    lines; a changed copy no longer matches; the defaults);
  - `test_pack_intake_v9101.py` (5);
  - `test_training_ledger_v9101.py` (7);
  - `test_chaos_ab_v9101.py` (9);
  - `test_map_maker_v910.py` updated (the anchors' `rect` rollback default).
- Sigma's own suites, rerun here: IPMAN 26/26, ViewSkit-PINO 20/20, ViewSkit 53 OK.

## 9. What still blocks training, and the next Kaggle run

- **Zips 01 and 05.** Zip 01 likely holds the `MANIFEST_SHA256.json` that lists the npz files.
- **The Kaggle Version 9 output** (notebook sdot00/edon-3-d-lab-s-and-studio-s): `metrics_v8_merged.json` and the 8
  merged-best checkpoints (about 525 MB at fp16 if the 262.5M figure holds), plus the V9 notebook code.
- **A GPU.** There is none here (4 CPU cores). The Kaggle quota is UNVERIFIED: Sigma's documents give "1h23 used at
  V6" and "04:09/30 hrs before V8".

**The next Kaggle run is eval-only** (spec in `AUDIT.md`, section 5):
- load the 8 checkpoints;
- write parameter counts and SHA-256;
- re-evaluate on their own split, on group holdouts and against the trivial baselines;
- export safetensors parts with a manifest.

Check the quota first and never start a duplicate commit. Train again only after that, with repeated clips removed
and group splits.

## 10. Not run / open

- **Tablet NOT RUN.**
- **Steven's visual grade** of the trimmed plates.
- Sigma's road ribbons are inferred back-facing from above; no dedicated render checks it.
- **For Sigma:**
  - the animals' zero-length normals and zero-area triangles (138/138 fail Khronos; vehicles 330/330 clean);
  - the lady-anatomy before-file, so "position-pure" can be checked from bytes;
  - the CSNN checkpoints and data;
  - `meshy_sofia_round5.glb` for the Orion losses;
  - whether MAP_MAKER_ROUND8-11 and VC_SA_GRAPHICS / 3 / 4 are superseded.
- **Parked** (Sigma 12-16): the texture re-bake and the characters.

## Files

- **New code:**
  - `edon_studio/map_maker/plate_trim.py`;
  - `edon_studio/training_ledger.py`;
  - `neural/tools/chaos_ab.py`.
- **Changed:**
  - `edon_studio/map_maker/boriken_anchors.py` (`--plate trim|rect`, format /2);
  - `godot/scan_tile_node.gd` (plates, sliced build, texture preload);
  - `godot/tile_streamer.gd` (plate give-way, BUILDING state, frame work, the copy check);
  - `godot/world.gd` (`--slice-ms`, `--slice-check`, frame times);
  - `run_world.sh` (the one-frame run and the slice check);
  - `edon_studio/pack_intake.py` (format /3: split rejoin across zips, manifests inside zips).
- **Tests:** the five new files in section 8, plus `test_map_maker_v910.py`.
- **Evidence:**
  - `AUDIT.md`, this README, `pytest_full.txt`;
  - `measurements/` (intake, ledger, repeats, baselines, CPU models, chaos A/B, anchors with the plate grids stripped,
    provenance, mipmaps, Sigma's vehicles/animals audits and normals);
  - `logs/`;
  - `visual/`;
  - `scripts/`: the audit scripts used here, run with `python3 -I`. They are not part of the pipeline.
