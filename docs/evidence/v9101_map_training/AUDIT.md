# Audit (2026-12-17): replacing Meshy, Tripo, Blender, Sculpt+, Nomad, Unreal, Unity and Godot, and where Kaggle/data stands

Steven asked for evidence-based status per tool, with what Sigma has built and proven separated from what is reported
or planned. Sources: zips 02-04 and 06-10 (01 and 05 have not arrived), Sigma's reports in handoff v2, the repo, and
the checks in this folder. Nothing here is a visual sign-off: Steven's grade governs.

**Marks.** V = VERIFIED here (bytes, tests or renders). E = verified, but it still runs inside Blender. R = REPORTED by
Sigma, not checked here (file missing or not rerun). P = plan or spec only (no code, data or weights). 0 = nothing
built. NOT RUN = never run on the target.

**How the percentages are made.** Each tool gets a list of what it does for us. The percentage is the share of that
list marked V. The lists are mine, and every row names its evidence, so you can strike or add rows. The core-job line
decides whether a tool is replaced. A high share of side features does not replace a tool whose core job is missing.

## Summary

| Tool | Its core job for us | Core job replaced? | Listed capabilities verified |
|---|---|---|---|
| Meshy / Tripo | make a new model from text or an image | **No: 0%.** Every character in the game still starts as a Meshy export | 3 of 9 V (33%); 6 of 9 exist without Meshy (3 of those still need Blender) |
| Blender | batch mesh, rig, animation and render work | **Partly** | 7 of 16 V without Blender (44%); 6 more work but run inside Blender; 3 do not exist |
| Sculpt+ / Nomad | interactive sculpting | **No: 0%** | 0 of 8 V (2 R, 6 are 0) |
| Godot | the runtime engine | **No: 0%, and no document plans it** | on Godot: 7 of 14 game items V (50%) |
| Unreal / Unity | engine | not used | nothing in the pipeline calls them; matching their features is the Godot list |

Who built what: the map content, vehicles, animals, playtest, PINO and Kaggle training are **Sigma's** (zips). The
measuring, conversion, texture, rig, animation-check, garment, decimation-planner, pack-intake and map-streaming tools
are **Ezra's** (repo, with tests). Both are counted, and each row says whose it is.

## 1. Meshy / Tripo: generating models

| # | Capability | Mark | Evidence |
|---|---|---|---|
| 1 | Text to 3D model | P | Sigma's Orion roadmap (zip 02, `ROADMAP_TRELLIS_MESHANYTHING_QLORA.md`): "Status: plan only. Nothing below is trained, downloaded, or license-cleared yet." |
| 2 | Image to 3D model | P | same roadmap, stage 4 |
| 3 | AI texture generation | 0 | nothing in the zips or the repo generates textures; our texture tools only process existing ones (row 7) |
| 4 | Remesh/decimate to a budget | E | Ezra, Fix #11: 32 of 38 PASS at 4,300 (V9.4 evidence). The planner is Python; the collapse runs in Blender |
| 5 | Auto-rig to a standard skeleton | E | Ezra, `edon_fit_rig.py`: 76 characters fitted to UAL65 (V9.5). The batch default takes weights from Blender bone heat; a Blender-free path (template weights) exists. Tier 2 visual sign-off is open |
| 6 | Animation presets on the rig | E | Ezra: Mixamo retargets and fight/sport clips, authored and retargeted in Blender (procedural clips, labelled so) |
| 7 | Texture cap and clean-up for the look | V | Ezra, `edon_textures` (cap, NEAREST, gutter), `texture_swap.py` (V9.5, V9.9) |
| 8 | Khronos-clean GLB export | V | Ezra: every GLB our writers make is checked with gltf-validator (0 errors) |
| 9 | Procedural props without a generator | V | Sigma, zip 09: **330 vehicles**, 331,424 triangles (170-1,720 each), the same counts Sigma gave; Khronos 330/330 with 0 errors and 0 warnings. **138 animals**, 678,253 triangles, measured, but **138/138 fail Khronos** (ACCESSOR_VECTOR3_NON_UNIT): 272,220 of 2,034,759 normals have zero length, and 104,868 triangles (15.5%) have zero area. Sigma's 79/79 build checks missed this. `measurements/sigma_*`, `logs/sigma_*` |

**The gap:** rows 1-3, the reason Meshy and Tripo are in the pipeline. **Next milestones:**
1. Pick a generator whose license allows a commercial game. License files fetched 12-17: TRELLIS code is **MIT**,
   InstantMesh code is **Apache-2.0**. MeshAnythingV2 (the roadmap's stage-3 retopology model) is **S-Lab License 1.0,
   non-commercial use only**, so it cannot be part of a shipped pipeline. Model weights and training data have their
   own terms; check those separately.
2. First gated output: one prop class (street furniture, say) generated from text on Kaggle. It passes our existing
   gates (Khronos 0, triangle budget, watertight / non-manifold count, NEAREST look) and goes into the map. Steven
   grades it against Meshy on the same prompts.
3. Characters come last: they also need identity, rigging and garments.

## 2. Blender: batch mesh, rig, animation and render work

| # | Capability | Mark | Evidence |
|---|---|---|---|
| 1 | Import and measure GLB/glTF/OBJ/3MF/FBX | V | Ezra, `edon_audit.py` + stdlib FBX reader; tests |
| 2 | Convert 3MF to OBJ/GLB/FBX | V | Ezra, `edon_mesh_convert.py`; tests, Khronos, three.js loaders |
| 3 | Interactive modelling | 0 | none |
| 4 | UV unwrapping | 0 | we measure UV cover (`edon_uv_cover.py`); unwrapping (Nuvo/xatlas) is roadmap stage 5, P |
| 5 | Texture cap, gutter, swap, re-bake | V | Ezra (V9.5, V9.9; re-bake parked, V9.10) |
| 6 | Decimation to a budget | E | collapse in Blender (`blender_region_decimate.py`) |
| 7 | Skeleton fitting (UAL65) | V | Ezra, `edon_fit_rig.py` |
| 8 | Skin weights | E | bone heat on a voxel proxy in Blender is the batch default; template-weight transfer is Python |
| 9 | Tangents (MikkTSpace) | E | `edon_blender_tangents.py`; the zero-tangent repair (`edon_gltf_fix.py`) is Python |
| 10 | Keyframe animation authoring | E | `fight_lab/fight_author.py`, `sport_lab/sport_author.py` run in Blender |
| 11 | Retargeting (Mixamo to UAL65) | E | `fight_lab/retarget_mixamo.py` runs in Blender |
| 12 | Skinning and clip evaluation | V | Ezra, `edon_anim.py` (numpy), fluidity audit, Godot-vs-Blender playback compare (V9.2.10) |
| 13 | Garment fitting | V | Ezra, Garment Studio V1 (weights from the body, poke-through at rest and in poses) |
| 14 | Cloth simulation | 0 | none (roadmap stage 6, cloth PI-GNN, P) |
| 15 | Offline renders and contact sheets | E | Cycles in Blender; the map renders already come from Godot |
| 16 | Batch CLI, packaging, kits | V | Ezra, `run_edon.sh`, packager, `edon_kit.py` |

`import bpy` (grep, 12-17) is in 15 files: ten acceptance scripts (blender_acceptance, albedo_views, contact_sheet,
crossfile, heat_weights, plain_decimate, region_decimate, scorecard, to_static_glb, godot_blender_compare),
`edon_blender_tangents.py`, three in `fight_lab` (fight_author, fight_roundtrip, retarget_mixamo) and
`sport_lab/sport_author.py`.

**Next milestones**, in the order the batch calls them:
1. Tangents in Python.
2. Bone-heat weights as a sparse Laplace solve (scipy is installed).
3. Quadric collapse behind the existing planner.
4. Contact sheets rendered in Godot headless.
5. Retargeting on `edon_anim`.
6. Authoring as data, with no editor.

Unwrapping could use xatlas (check its license file first). An interactive modeller is only needed if generation and
scripted edits cannot cover the cast.

## 3. Sculpt+ / Nomad: sculpting

| # | Capability | Mark | Evidence |
|---|---|---|---|
| 1 | Brush sculpting (draw, clay, smooth, inflate, pinch) | 0 | none |
| 2 | Dynamic topology / voxel remesh | 0 | none |
| 3 | Multiresolution | 0 | none |
| 4 | Masks and symmetry | 0 | none |
| 5 | Vertex/texture painting | 0 | none |
| 6 | Scripted region displacement on a real character | R | Sigma's lady anatomy fix (zip 10, `LADY_ANATOMY.zip`: `fix_anatomy.py`, report: "position-pure displacements"). The after-file is in the zip (`out/meshy_sofia_anatomy.glb`, SHA-256 9fe6a9f7f2acc5a8…); the before-file is not, so "position-pure" cannot be checked from bytes |
| 7 | Sculptor networks (CSNN) | R | 42,685 parameters over 7 checkpoints ("Mon Frère count", `SCALE_PLAN.md`), trained on 1,068 rows. Neither the checkpoints nor the CSNN data are in the zips. Data v2 README: "CSNN unchanged 1068 — no new sculptor labels". The 21M-302M sculptor family in `SCALE_PLAN.md` is P |
| 8 | Geometry-quality losses (Laplacian, Eikonal, Dirichlet, Neo-Hookean, SO(3)) | R | Sigma's Orion pack: 8/8 reported. Not rerun here: it needs `meshy_sofia_round5.glb`, which is not in the zips |

**Next milestones:**
1. Bring the displacement approach into the repo as a tool with tests. Prove "position only" from before/after bytes
   (only POSITION bytes change), turning row 6 into V.
2. Send the CSNN checkpoints and data, then evaluate on held-out characters.
3. Interactive sculpting needs a brush engine in an app. Nothing has started on that anywhere.

## 4. Godot, Unreal, Unity: the engine

Everything runs on Godot 4.4.1. Replacing the engine is not started and not planned: Sigma's roadmap stage 9 is "ONNX
export per stage -> GDExtension C++ / ONNX Runtime" into Godot. Unreal and Unity are not used anywhere in the pipeline.

What runs on Godot today, as the game needs it:

| # | Item | Mark | Evidence |
|---|---|---|---|
| 1 | Our own engine/renderer | 0 | not planned (above) |
| 2 | World assembly (island + scan tiles) | V | Ezra, `assemble_world.py`: 179 files, VERIFY PASS (this run) |
| 3 | Streaming by distance | V | Ezra, `tile_streamer.gd`: STREAM_TEST PASS, 107 checks |
| 4 | Plates trimmed to the buildings; island gives way and is restored | V | Ezra, V9.10.1 (README section 7) |
| 5 | Tile builds spread over frames | V | Ezra: worst frame 12.43 ms of streamer work vs 863.59 ms in one frame |
| 6 | Texture import checks (mipmaps) | V | 83 of 83 imports |
| 7 | Clip playback matches Blender | V | V9.2.10, joint by joint |
| 8 | Procedural island content | V | Sigma's round 2: `BORIKEN_ROUND2_TEST PASS` (rivers 22, lakes 14, buildings 7,917, roads 4,632), rerun on every world run |
| 9 | Player control | 0 | Sigma's playtest is a scripted timeline (its report: "scripted timeline not player control/collision"); playtest itself R |
| 10 | Collision/physics for player and cars | 0 | none |
| 11 | NPC navigation / AI | 0 | none |
| 12 | Audio | R | Sigma's projects carry a music WAV; not checked |
| 13 | Level of detail | 0 | tiles show or hide whole |
| 14 | Android/tablet build | NOT RUN | never built or profiled on the tablet |

**Steven's call:** keep Godot as the runtime, or start an engine project. My recommendation is to keep it. Godot is
MIT-licensed and free, and no document plans a replacement. Writing an engine would not move the game forward.

**Next milestones on Godot:**
1. Player control and collision on one scan tile.
2. LOD for the tiles.
3. A tablet build, profiled.

## 5. Kaggle and data

| Item | Mark | Evidence |
|---|---|---|
| 703,191 training rows | **V** | sum of the first dimension of 7 arrays read from bytes; shapes consistent (`training_ledger_zips_02_04.json`) |
| Distinct rows | **V: 648,322** | 54,869 rows (7.8%) repeat an earlier row exactly, inputs and targets (`training_repeated_rows.json`) |
| Duplicate motion clips | **V** | 30 of 443 ENMD clips repeat another clip's whole target sequence (5,410 rows). Some carry the same name twice (Fight_WingChun_SideKick_1) or a `_paired` copy. In bodies76, 3 of 43 clips repeat another (6,612 rows) |
| GPU_DATA_V2 in zips 02-04 | **V (content), file missing** | the npz files arrived loose (two rejoined from parts). GPU_DATA_V2.zip (77706d36…, 155,353,651 B) and its 4 part zips were not sent, and the npz files are in no manifest received, so their bytes cannot yet be tied to Sigma's hashes |
| 262,543,798 parameters (8 nets) | **R / ARITHMETIC ONLY** | no checkpoint in any zip; the V9 model code is not in the pack (zip 02's `edon_gpu_train.py` is the 12-14 package: 4 tasks, MLP 512x3) |
| Kaggle V9 metrics + 8 best checkpoints | **not received** | the Kaggle output of notebook sdot00/edon-3-d-lab-s-and-studio-s, Version 9 (`metrics_v8_merged.json`, out_v8, out_v8b, out_v8c, v6b/v7b bests) |
| Splits | **CONTRADICTED** between Sigma's documents | V9 report: "seed-42 85/15 splits"; data v2 README and Sigma's ledger: group splits, never random rows |
| PINO bar 0.173957 | **R**; beaten here | chaos rmse of the v8b rescue (split not in hand). HGB trained here: 0.1456 on random rows, under the bar on every seed (README section 5) |
| PINO is simulator-only | **V** | IPMAN 26/26 and ViewSkit-PINO 20/20 rerun; nothing ran on quantum hardware (Sigma says the same) |
| GPU | **none here** | 4 CPU cores |
| Kaggle quota | **UNVERIFIED** | Sigma's own documents disagree: "quota 1h23 used at V6" (roadmap) and "04:09/30 hrs before V8 … treat as unverified" (V9 report) |
| "~6,150x growth" | **ARITHMETIC, misleading** | 262,543,798 / 42,685 = 6,150.7, but it divides the sum of 8 nets by one sculptor family (CSNN), which is not among the 8 |
| "3.3% of 8B, 30.5x to go" | **ARITHMETIC** | correct arithmetic. Sigma's own 8B route is a pretrained 7-8B model + QLoRA, "mostly *borrowed* pretrained capacity" (roadmap) |
| "AnimScreener 98.5%", "WeightNet 90.8% top-1" (ledger) | **R, older runs** | V3 and V4 figures. The V9 merged best is bal_acc 0.961806 and top4_mass 0.990041 |

**Models trained here on 4 CPU cores** (README section 6; 43 s and 28 s in all) compared with the reported V9 nets
(about 45M parameters each). Both use random 85/15 rows: Sigma used seed 42 only, here seeds 42-46. Same metric names:

| Net | V9 reported | Trained here | Reading |
|---|---|---|---|
| anim_screener_v2 bal_acc | 0.9618 | HGB 0.975 ± 0.028 | a tie within noise (66 test clips: one clip moves it 1.5 points) |
| map_collision bal_acc | 0.9852 | HGB 0.9987 ± 0.0014 | the tree model is higher |
| map_tag bal_acc | 0.6427 | random forest 0.807 ± 0.025 | the forest is higher |
| garment_verts bal_acc | 0.8883 | random forest 0.777 ± 0.006 | **the V9 net is higher** |
| chaos rmse (lower is better) | 0.1740 | HGB 0.1456 ± 0.0063 | the tree model is lower |
| enmd_full rmse | 0.0355 | ridge 0.0397; no motion 0.0402 | the V9 net is 12% better than no motion; on whole-clip holdouts ridge and lookup do not beat no motion |
| enmd_bodies76 rmse | 0.0015 | lookup (1 nearest neighbour) 0.0122; no motion 0.0366 | random rows put neighbouring frames of the same clip in training: for 75% of held-out rows the nearest training row is the same clip on the same body (frame leakage, which Sigma's ledger reported catching in V4). On whole-clip holdouts, lookup (0.07) and ridge (0.16) are worse than no motion (0.03) |
| weightnet top4_mass | 0.9900 | not run | the metric's definition is not in the pack |

These results do not say trees are better models. They say the reported numbers do not yet show what 262.5M
parameters buy. On 3 of the 5 classifier and chaos tasks compared, a model trained in seconds on a CPU scores the same
or better. The motion nets need whole-clip evaluation before their errors mean anything for new motion. This agrees
with Sigma's own ledger: "Data before size."

### The next Kaggle run: eval-only, no training

Before starting: check the quota and that no commit is running. Never start a duplicate commit.

1. Read `metrics_v8_merged.json`. For each of the 8 nets, load its best checkpoint and write:
   - the parameter count (sum of numel);
   - the file's bytes and SHA-256.
2. Re-evaluate each net on three things:
   - (a) its own seed-42 85/15 holdout;
   - (b) a group holdout: clip for ENMD, bodies76 and AnimScreener; source for WeightNet; garment for garment_verts;
     config and batch for chaos (the split definitions in `neural/tools/chaos_ab.py`);
   - (c) the trivial baselines on the same rows: no motion, mean, majority.
3. Save:
   - the split indices (npz);
   - one metrics JSON;
   - the notebook `.ipynb` and the `.py` source of the V9 models.
4. Export the weights as fp16 **safetensors**, so the intake reads their headers without unpickling. Split them into
   parts of 100 MB or less, with a SHA-256 manifest (about 525 MB in all if the 262.5M figure holds).

Acceptance here:
- `pack_intake.py` MATCH on every part;
- the parameter sum equals 262,543,798, or the real figure replaces it;
- the re-run metrics match the report within 1e-4, or the difference is explained;
- the group numbers are recorded next to the baselines.

The run is inference only: minutes of GPU, not hours. That is an estimate, not a measurement.

**Then the next training run:**
- remove the repeated clips and rows;
- use group splits only;
- report chaos against its noise floor;
- check bodies76 on whole-clip holdouts.

Grow parameters only once a net beats the CPU models above on group splits.
