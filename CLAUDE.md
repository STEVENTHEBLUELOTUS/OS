# Edon 3-D Labs & Studios — notes for Claude Code (and Ezra / Mifrenzi)

Start with `docs/island/ISLAND_LOOP.md` (Steven's 12-23 directive, until January 6, 2027: one seamless, playable
island; the plan, the scoreboard, the log and the next step), then `docs/evidence/island_l4/README.md` (V9.14: the four
cities rebuilt at a person's scale, 9 of 9 gates; how to replay the whole build), then `docs/evidence/island_l3/README.md`
(V9.13: loop 3 in progress, the roads; no car yet). Everything up to V9.13 (`26191fd`) was pushed on 12-28; where a line below
says "not pushed" of an earlier version, it was written before that. Then `docs/evidence/island_l2/README.md` (V9.12, local
commits, not pushed: loop 2, Puerto Rico's real ground, water and plants, 8 of 8 gates), then
`docs/evidence/island_l1/README.md` (V9.11.1, local commits, not pushed: loop 1, the whole island on foot). Then `docs/evidence/v9105_round3/README.md` (V9.10.5,
local commit, not pushed: Round 3 closed as a checkpoint: El Roble's base body `acceptance/body_hull.py`, the outfits
grown from it (rest-clean 5 of 7, verified 0), the cloth check's body pick and the swarm's window accounting fixed,
wave 5 saved but unreviewed). Then `docs/evidence/v9104_round2/README.md` (V9.10.4, local commit, not pushed: Round 2 of the
council loop: the foot lock and touch controls in the Mom slice (bot play-test 22/23, touch 16/16), the El Roble
outfits (intake 7, verified 0, production 0: the hero is a dressed body with inner layers), the NeDo search (MISSING),
the cloth check with ipctk, 126 CMU clips retargeted (178 of 4,000), the lidar_v4 lane, the door ground;
`docs/rounds/ROUNDS.md` holds the scoreboard (per prototype from Round 2) and Round 3's prompt: Steven's 12-20
mega-merge of three prototypes, the Mom prototype due 12-21 11:59 PM ET, the loop on to 12-22 11:59 PM ET).
Then `docs/evidence/v9103_mom_slice/README.md` (V9.10.3, local commit, not pushed: Round 1 of the
council loop toward the Mom prototype (deadline 12-21 11:59 PM ET): the playable Mom slice and its play-test checks,
the animation census toward 4,000, Steven's 12-19 training rule in code, the 300-role swarm and its waves, the
YoungPharaoh / dataset / lidar / outfit grades; `docs/rounds/ROUNDS.md` holds the scoreboard and the next round's
prompt). Then `docs/evidence/v9102_map_maker/README.md` (V9.10.2, local commits, not pushed: Steven's 12-19
Map Maker assignment. The plates also hold every street item (0 permanently missing), and the road strips that ran
into the sea are clipped at the island's water (Steven's 12-19 decision; items left off are listed by the anchors and
checked item by item in Godot; the island's photo is drawn where the USGS export put it, which Sigma's builder had
squeezed north-south, painting the coasts' land as sea), exterior v2 with parapets and 1.4 x 2.2 m doors (wall LOD
not done), an enterable interior with a walk-in test, the locomotion test for walk/run/jump/ride/swim (AgentGPT's
Meshy clips MISSING here), the hero's LOD and fitted capsule, the UAL65 <-> SmartRig joint map (names relayed, GLB
checks NOT RUN), Sigma's 138 animals repaired as copies, the streamer-work timings and what they are not). Then
`docs/evidence/v9101_map_training/README.md` (V9.10.1, local commit: the base plates trimmed to
the buildings at quarter scale, tile builds spread over frames (worst frame 12.43 ms of streamer work vs 863.59 ms;
`--slice-check` proves the meshes identical), zips 02-04 taken in (703,191 rows VERIFIED, 648,322 distinct; 262.5M
still REPORTED), the PINO/chaos comparison against 0.173957 and its noise floor, CPU models vs the reported V9 nets)
and its `AUDIT.md` (progress toward replacing Meshy/Tripo/Blender/Sculpt+/Nomad/Unreal/Unity/Godot, and the next
Kaggle run: eval-only). Then `docs/evidence/v910_map_training/README.md` (V9.10, pushed 12-16 as 85bd058 + ac81796:
Sigma's 12-16 focus is the map maker and training all the neural networks; the scan tiles placed at their Boriken
anchors and streamed in Godot (STREAM_TEST 70/70), the ten-zip accounting (06-10 received, 01-05 not), the pack
intake, the training lane's blockers; the texture re-bake is parked in `docs/evidence/v910_council_pack/PARKED.md`).

Read `docs/evidence/v99_council_handoff/README.md` (latest, V9.9, local only, SYNTHETIC proof: Council handoff v2 checked (28/28), gutter dilation in the texture cap against the white triangles (`--gutter auto`, rollback `--gutter off` = V9.5 bytes), the mip-chain check, `texture_swap.py`, a real-file check on two CC0 Khronos models (border bleed, islands untouched), kit 9.9.1, the big3 runbook and the files the blocked lanes need: Sofia's real files, the PINO grade zips + chaos rows, Kaggle's metrics_v8_merged.json + v7b checkpoints), then `docs/evidence/v98_sofia_shoulders/README.md` (V9.8, local only, SYNTHETIC proof: Sofia's back/arms/shoulders: smooth top-4, far fade, heat re-aim and root out, the region audit, the rebuild runbook and the files Steven/Sigma must supply), then `docs/evidence/v97_overnight/README.md` (V9.7, local only: the closure-checked tool kit `edon_kit.py` for Sigma, the fluidity audit + gated weight repair for "Sofia moves like the elder", Garment Studio V1), then `docs/evidence/v96_council/README.md` (V9.6: Sigma's council brief of 12-13: the 76 game GLBs to Sigma
with `edon_transfer.py`, joint zones for hands/neck/knees in the decimator, UV-seam modes and the white-triangle
counter, finger weights back on mitten rigs with `acceptance/finger_donor.py`, the preset-cast spec), then
`docs/evidence/v95_new_characters/README.md` (every character fits (dense-rule planning + the fit driver),
Steven's A-pose teals and no-cape horned wicks at 43/43, 38 new Meshy characters rigged, the zero-tangent repair,
the V9.5 textures patch verified on real files, the Boriken map), `docs/evidence/v94_fix11/README.md` (Sigma's Fix #11 dense-source decimation on all 38 characters at
4,300 and 2,400, the shape gate that stops fused limbs, the decimated characters rigged, Sigma's 12-09 poncho/teal,
cuff/shoe and era packs checked), `docs/evidence/v94_sigma_handoff/README.md` (Sigma's handoff checked claim by claim, ENMD on the full
salsa corpus with a video-grouped holdout (v4 stays default), pose holds in the screen, the UAL65 name-list mismatch),
`docs/evidence/v93_rig_fixes/README.md` (V9.3 arm/knee/ankle/pocket/poncho fixes, 38 characters, compared
with Codex's V9.3 rigs), `docs/evidence/v9211_rig_all/README.md` (fitted UAL65 rig for all of Steven's characters, the arm/rib fix,
the perfected Leo with kicks), `docs/evidence/v9210/README.md` (V9.2.7-9.2.9 verification, Godot 4.4.1 playback, Leo leg candidate), `docs/evidence/v926/README.md` (deep ENMD training, fight lab, Mixamo retargets, sport lab), `docs/evidence/v925_neural/README.md` (neural training), `docs/evidence/v924/README.md` (PR Flag acceptance) and `docs/REPORT_V9_1_2.md` (current state), then `docs/REPORT_V9_1_1_EZRA_EVIDENCE.md` and
`docs/handoffs/` for history. If the
`edon-3d-studio-engineer` skill is available, use it.

## Rules
- Measure before claiming. Counts come from file bytes or a loader; if you cannot measure, store `None`.
  Handoffs routinely contain typed-in vertex/joint/clip/test counts: check them before repeating them.
- Reproduce a bug (failing test) before fixing it. Every fix gets a test that fails on the old code.
- Studio budget: **200,000,000 triangles** (Steven raised it from 20M on 2026-12-07). One setting:
  `STUDIO_TRI_CEILING` in `edon_audit.py`; override with `--ceiling N` or `EDON_TRI_CEILING`.
  Totals are de-duplicated by SHA-256. Certified only when every distinct model has a measured count
  (unmeasured = `None`, never 0) and at least one model was found.
- Per-character role budgets are unchanged: standard characters/NPCs 1,200–2,400 triangles.
- Skeleton: UAL65, 65 bones. Two lists exist and differ in 13 names: the production template
  (`UAL_65_Production_Template.glb`, what every rig and clip uses: finger/toe leaf joints, no twist bones) and the
  packager's `UAL65_BONES` (`root` .. `twist_calf_r`: twist and face bones). Compare device files with the template.
  Look: PS2/RenderWare, samplers NEAREST (9728/9984).
- Never open, print, commit or package key files (`*Meshy_API*`, `.env`). No paid API jobs without a cost cap.
- Keep shell commands short: use `./run_edon.sh`, not long inline scripts.

## Commands (run from `edon_studio/`)
```
./run_edon.sh test -q                                    # pytest; summary in build/test_report/
./run_edon.sh audit --scan DIR --out build/audit.json    # measure + dedupe; exit 3 if over ceiling
./run_edon.sh audit --scan DIR --strict                  # exit 3 unless certified
./run_edon.sh reaudit OLD_audit_report.json --fresh build/audit.json   # fix an old v1 report
./run_edon.sh fbx FILE.fbx                               # offline FBX counts (binary/ASCII/Meshy bundle)
./run_edon.sh fixture                                    # 65-joint UAL65 test rig GLB
./run_edon.sh convert model.3mf --target-height 1.75     # 3MF -> OBJ/GLB/FBX in build/converted/
./run_edon.sh package --scan DIR --out build             # workspace, HUD, release zip, MANIFEST.json
./run_edon.sh textures IN.glb OUT.glb --max-texture 256 --nearest   # cap textures (PS2 look), gutter dilated (V9.9; --gutter off = V9.5 bytes); exit 3 if any left
```
Independent validators (the two Node tests run automatically once installed):
```
cd tools/node && npm install          # gltf-validator + three@0.160.0
node tools/node/validate.mjs out.glb  # Khronos: target "errors 0 warnings 0" (message lines: E/W/I/H)
node tools/node/fbx_probe.mjs out.fbx # three.js FBXLoader: meshes/triangles/bones/animations
```

## Layout
- `edon_studio/edon_audit.py` — measuring (GLB, glTF, OBJ, 3MF, FBX), SHA-256 dedupe, key-file skip, budget, reaudit.
- `edon_studio/edon_fbx_reader.py` — stdlib FBX reader (binary 7.x 32/64-bit, ASCII, Meshy ZIP bundles).
- `edon_studio/edon_fixtures.py` — 65-joint UAL65 skinned test fixture.
- `edon_studio/edon_mesh_convert.py` — 3MF parser (mm, Z-up -> m, Y-up) and OBJ/GLB/FBX writers.
- `edon_studio/edon_3d_studio_packager.py` — manifest, plans (plan_only), HUD + streaming server, pack.
- `edon_studio/edon_studio_runner.py` + `run_edon.sh` — the short-command CLI.
- `edon_studio/edon_gltf_fix.py` — neutral GLB fixes (reroot skinned meshes, append TANGENT, repair zero-length
  tangents, which `edon_fit_rig.build` runs first); BIN bytes kept.
- `edon_studio/edon_textures.py` — V9.5 texture cap: stdlib PNG decode/encode, box filter, GLB BIN re-lay
  (geometry bytes kept), optional NEAREST samplers. JPEG needs Pillow (optional); without it the report says
  `textures_resized: false` with the reason. See `docs/REPORT_V9_5_TEXTURES.md`.
- `edon_studio/edon_blender_tangents.py` — MikkTSpace tangents via Blender, fail-closed checks.
- `edon_studio/acceptance/` — validators, Blender acceptance + cross-file equivalence, contact sheets
  (Cycles on CPU; EEVEE/Workbench need OpenGL), Godot, Android.
- `edon_studio/fight_lab/` — two-character fight choreography (5 styles) with F1-F5 gates, Mixamo retarget,
  clip export (`export_clips.py`) and Blender round trip. `edon_studio/sport_lab/` — sport clips with props.
- `edon_studio/acceptance/godot/playback.gd` + `acceptance/godot_blender_compare.py` — Godot 4.4.1 headless playback of
  every clip, compared with Blender joint by joint. Editor import must use `animation/fps=60` and the
  AnimationPlayer optimizer off (defaults are lossy: up to 3.4 cm). `weight_lab.py` / `leg_blend.py` — per-part
  deformation diagnosis and gated weight repair (knee/ankle blend).
- `edon_studio/edon_fit_rig.py` — fitted UAL65 rig (V9.2.11): finds joints on an A-pose character (calibrated
  shoulder table), poses/resizes the T-pose template skeleton onto them, copies weights from the posed template body
  or from bone heat, fades arm weight by surface distance from the arm, keeps clip rotations and rescales
  translations. `acceptance/blender_to_static_glb.py` (any FBX/OBJ/GLB -> one static GLB, no decimation),
  `acceptance/blender_heat_weights.py` (bone heat on a voxel proxy), `acceptance/rig_batch.py` (fit -> heat -> build ->
  Khronos -> screen for a folder; `--markers-dir` for person-placed arm markers), `acceptance/append_pose_clips.py`
  (fight/sport/Mixamo pose clips onto a fitted rig). The template must stay a T-pose; characters must be A-pose
  (or get arm markers). V9.3: elbow/wrist at human proportions, hinge blends (knee 4.5%, ankle 4.5% centred on
  the joint, elbow 1.6% of height), rigid shoes (no toe hinge), rigid hands under 3,000 hand vertices, top-4 weights
  continuous (from Codex) or plain, whichever screens better per character (`rig_batch.py --top4 auto`), bone heat retried until all 24 major bones carry weight, `acceptance/pocket_lock.py` (two-bone IK keeps
  hands modelled in pockets there; set "pocket_lock" in the markers JSON, and "heat_allow_missing" for a hand fused
  to the body), `acceptance/glb_strip_static.py` (recover a static model from a rigged GLB).
- `edon_studio/acceptance/screen_multipart.py` — runs the V9.2 deformation screen (needs the V9.2 QA overlay
  folder with `edon_v92_qa.py`) on multi-part characters such as Leo. V9.4: clips in the reviewed allowlist
  `acceptance/pose_holds.json` (A_TPose + 3 Pistol_Aim holds) are screened as held poses only when every channel is
  constant in the file; stretch checks still apply; `--no-pose-holds` gives the old behaviour.
- V9.6: `edon_studio/edon_transfer.py` (stdlib; pack the delivered game zip into upload-size parts on the phone, verify
  all 76 GLBs against the delivery manifest on the receiving side), `edon_joint_zones.py` (hands/neck/knees on the
  source; `--joint-zones on|off` in the decimator, gate `zones`), `edon_uv_cover.py` + `acceptance/white_tris.py`
  (off-island and near-white triangles from bytes), `--uv-seams off|guard|lock` (off is the default: no measured gain
  yet), `acceptance/finger_donor.py` (finger weights from a donor rig, only weight bytes change).
- V9.7: `edon_studio/edon_kit.py` (`pack` a tool with its import closure + SHA-256 KIT.json, `check KIT.zip --selftest` starts every tool with `python3 -I` in an empty folder, `doctor`); `edon_anim.py` (numpy glTF sampler + skinning); `acceptance/fluidity_audit.py audit|compare` (curves, skin top-4 jumps, deformation; compare says whether two rigs share their curves); `acceptance/fluidity_fix.py` (gated repair of plain top-4 jumps, weight bytes only); `edon_garment.py` + `acceptance/garment_studio.py fit|variant|swatch` (Garment Studio V1: weights from the body, poke-through at rest and in poses, --cull, hems, knees, GTA_SA name gate). Tools run with `python3 -I` must put their own folder on sys.path (`-I` does not).
- V9.8: `edon_fit_rig.top4_smooth` (CLI default `--top4 smooth --far-fade 0.05`; the Python `build` keeps the V9.3 defaults, `--top4 plain --far-fade 0` rebuilds V9.3 byte for byte), `blender_heat_weights.py` re-aims bones more than 30 degrees off their child, keeps the floor root out and stamps the npz (rig_batch re-solves unstamped heat; `--top4 auto` keeps smooth unless another passes 2 more screen clips), `fluidity_audit.py` regions (back, shoulders, upper arms, elbows, forearms L/R) + root-weight flag, `fluidity_fix.py --recut smooth` with the region, hand/finger and garment gates, kit 9.8 (Blender scripts ride along). Fixture: `tests/shoulder_synth.py`.
- V9.9: `edon_textures` gutter dilation (`--gutter off|auto`; CLI and runner default auto, the Python `downscale_glb_textures` default off = V9.5 bytes): seeds from `edon_uv_cover.coverage_mask(corners=False)`, rings 4 x the shrink factor (8-64), then the islands' mean; skipped with a reason for tiling UVs, KHR_texture_transform, extension slots, unsampled or unfiltered images. `acceptance/texture_swap.py DONOR TARGET OUT` (a master's texture back on its capped build, paired by material slot or `--map`; only image bytes change; the big3 runbook needs no Blender). Kit 9.9.1 self-tests `gutter`, `texture_swap`. Fixture: `tests/gutter_synth.py`.
- V9.10: `edon_studio/map_maker/`: `boriken_anchors.py` (Sigma's scan tiles placed at their cities on the round-2
  island with Sigma's projection; what each footprint covers; exclusive pairs), `assemble_world.py build|verify` (both
  projects copied into one, the island namespaced, refuses anchors from other files and imports without mipmaps),
  `mipmap_audit.py` (every texture import must generate mipmaps; `--skip` paths are relative to the project;
  `--fix-copy`), `godot/tile_streamer.gd` (load/show/free by distance; the island gives way under a shown tile and is
  restored exactly), `godot/world.gd --stream-test|--shots`, `run_world.sh` end to end. `edon_studio/pack_intake.py`
  (Sigma's pack zips: CRC of every member, split parts rejoined across zips, manifest MATCH/MISMATCH, missing parts and
  zips named, training files listed from headers only, never unpickled; key-named members never read). Parked: the
  texture re-bake (`edon_rebake.py`, `acceptance/texture_rebake.py`, `texture_fidelity.py`; kit 9.10 self-test).
- V9.10.1: `map_maker/plate_trim.py` + `boriken_anchors.py --plate trim|rect` (CLI default trim, the Python
  `anchors()` default rect = V9.10; `--dilate`): each scan tile's plate is the ground near its buildings (marching
  squares, holes filled, give-way grid); `scan_tile_node.gd trim_to_plate()` drops street life not wholly on it.
  Sliced builds: `scan_tile_sliced()` is Sigma's `scan_tile()` text plus 12 whole yield lines and nothing else (the
  streamer checks it against main.gd at setup, SHA-256 in `SCAN_TILE_SHA256`; if Sigma's main.gd changes, refresh the
  copy and the hash), textures preloaded on loader threads, `world.gd --slice-ms N` (default 4; 0 = one frame; the
  streamer's own default 0) and `--slice-check` (one-call vs sliced builds compared exactly). `training_ledger.py`
  (rows, shapes, groups of the data v2 npz from bytes), `neural/tools/chaos_ab.py` (mean/ridge/HGB/PINO on
  random/config/batch splits with the PINO parity gate; constant columns zeroed), `pack_intake.py` format /3.
- V9.10.2: `map_maker/plate_trim.Plate(street=...)` + `boriken_anchors.py --street DUMP` (the Python default
  `street_dir=None` = V9.10.1 plates): plates grown to hold every road/tree/car/lamp vertex Godot dumped with
  `world.gd --street-dump DIR`; `assemble_world.py anchors PROJECT ANCHORS` swaps anchors into a built project
  (provenance keeps the old SHA-256; a rollback to the first pass's anchors is the undo). `godot/exterior_v2.gd`
  (walls rewound to face out, cut per atlas cell, roofs flipped up, a door per building on its road side, OSM signs,
  chunked collision; `world.gd --exterior sigma|v2`, default v2; the streamer's own default stays `sigma`).
  `godot/interior_cell.gd` (two-storey cell 200 units under the door, `InteriorPortal`: fade, move, swap the camera
  environment at black) + `interior_test.gd` (`world.gd --interior-test TILE --shots`: 19 checks, near-white gate).
  `scan_tile_node.gd`: slices labelled by step, one mesh read-back per slice, plate tests in steps of 256, plate
  surfaces <= 24,576 vertices; Sigma's `scan_tile_sliced` text unchanged. `acceptance/locomotion_test.py` +
  `locomotion_gates.json` v2 (loop, root motion, foot slide, jump, ride seat/feet rays, swim waterline, crossfades;
  `--fix` appends bounded loop/in-place corrections, refuses over 20 degrees). `acceptance/glb_normal_repair.py`
  (REPAIRED only with Khronos 0 errors; otherwise QUARANTINED / UNVALIDATED; copies only).
  Road strips (Steven 12-19): `map_maker/island_water.py` (the round-2 island's sea, coast, lakes and rivers as Godot
  draws them) + `boriken_anchors.py --water-clip past-quad|all|off` (CLI default past-quad with `--street`; the Python
  `anchors(water_clip="off")` = the first pass): street items whose plate growth past the city photo lies over water
  are left off, listed in the anchors by index; `world.gd --stream-test` fails on any other dropped item.
  Close-out (12-19): `exterior_v2.gd` doors 1.4 x 2.2 m (the interior cell's door; the portal takes the door's size),
  a parapet on every roof edge (1.0 m band + 0.2 m cap, no collision) in the walls' material on the plain top strip of
  each wall's atlas cell (`PLAIN_V`; a band in the tint alone read as a pale rim on every roof), yields in the road-hash
  loop; wall LOD not done (spec in the README, section 4). `acceptance/capsule_fit.py` (collision capsule fitted to a
  skinned character over its clips: the trunk held at rest and in every frame; `--compare NAME=R,H`, `--scale`),
  `acceptance/godot/lod_probe.gd` (LOD levels per surface; drawn triangles at set distances and viewports checked
  against Godot's LOD rule; Godot 4.4.1's `mesh_get_surface` "lods" is broken: read `ArrayMesh._surfaces`),
  `acceptance/rig_map.py` + `ual65_template_joints.json` (UAL65 <-> SmartRig/Mixamo joint map by explicit rules,
  never skin index; GLB checks of parents, sides, segments, weights; names-only input = checks NOT RUN; landmarks and
  `--joint` options for `locomotion_test.py`).
  Island photo: `map_maker/island_texture.py` (`export_extent()`: a square-pixel export of a 2.65:1 box at 2:1 covers
  lat 17.75..18.65, not the 17.86..18.54 Sigma's `build_boriken_real.py` asked for and maps; `uv_transform()`;
  `geotiff_extent()`) + `world.gd --island-texture export|as-built` (default export: uv1 on the terrain's material;
  as-built = round 2's drawing). The relief is squeezed the same way and is not fixed (the ground under Sigma's placed
  content would move): a proposal for Sigma's builder.
- V9.10.3 (12-20, Round 1): `map_maker/mom_slice.py build|run|verify` + `map_maker/godot/mom/` (`mom_slice.gd`,
  `mom_player.gd`): the Mom prototype slice. Sigma's Mom project is copied, never edited (refused without mipmaps);
  the copy's main scene is the slice: the hero with its fitted capsule, Mami and tio (quarantined dressed rigs; a
  primitive with no material in the GLB gets Godot's white default, so the slice paints it skin), the trolley with a
  ride socket, errands trolley -> colmado -> lifeguard -> buoy, jump, step-ups, swimming at the waterline. `run` plays
  it with the bot (`--mom-play-test`) under xvfb and writes REPORT.json + shots; `verify` exits 0 only if every check
  passed. Clip speeds come from the planted point: each foot's ankle or ball, whichever is nearest its own lowest
  height in the clip (the ankle alone read the walk's toe-off as 30% slide); the same rule picks the planted point
  in game (`pick_contact`); `clip_floor` is a clip's own slide at its matched speed (the sprint's needs foot-lock
  IK). The AnimationPlayer runs in physics mode, in step with the body. `acceptance/anim_census.py` (animations
  counted from GLB bytes: instances, distinct bytes, distinct motion, moving names = the library size toward 4,000;
  `--labels` by source type). `training_policy.py` (Steven 12-19: real, synthetic, simulated and integrated rows
  allowed, each labelled by source type through the registry; validation frozen real-only by whole groups;
  promotion only on a measured improvement; a regression never replaces the best checkpoint). `agentic/` +
  `docs/agentic/EDON_AGENTIC_300.md` (300 roles, waves of temporary instances, briefs, packets, merge, dispel; designed
  vs run). Garment Studio: `edon_garment.orient_outward` / `push_out` (CLI default on; the Python `fit` keeps
  V9.10.2 with `orient=False, push=False`) and `acceptance/outfit_prep.py` (a dressed static GLB split into garments
  in the rig's bind frame; vertex colours to materials; shoes centred on the feet; cylinder UVs).
- V9.10.4 (12-20, Round 2): `map_maker/godot/mom/foot_lock.gd` (a SkeletonModifier3D: two-bone IK holds each
  planted point; the knee moves <= 4.5 cm a tick; `lock_enabled`; the slide check reads the drawn foot) and
  `mom_touch.gd` (on-screen stick, Correr / Saltar / Usar, camera drag; `mom_slice.py run --touch-test` injects touch
  events under xvfb; the HUD wraps at phone width). `acceptance/garment_grow.py grow BODY OUT` (garments grown from
  the body by its skin weights, offset, hems cut, PS2 samplers, labelled synthetic; `--wrap N` Laplacian wrap,
  default 0: on the dressed hero it made the crossings worse) + `acceptance/godot/garment_preview.gd` (front / back /
  side shots at run time). `acceptance/cloth_ipc_check.py FITTED.glb --garment NAME` (ipctk 1.6.2 in a venv: garment
  vs body and self edge-triangle crossings at rest and in every sampled clip frame; a discrete check, not a cloth
  simulation; exit 0/3/2/4; use `make_vertex_patches_filter` + `set_num_threads(1)`: a Python filter deadlocks;
  `compute_minimum_distance` is squared). Garment Studio: `correspond(body_N=...)` (covered only where the body faces
  the way the cloth faces), `small_shells` by shared edges (`_edge_shells`); `fit(cover_normals=False,
  cull_shells=False)` keeps V9.10.3, the CLI defaults both on (`--no-cover-normals`, `--no-cull-shells`).
  `fight_lab/retarget_mixamo.py` reads BVH in numpy (bpy optional; the CMU joint map). `exterior_v2.gd` door aprons;
  `interior_test.gd` keeps the island's sun outside the hidden island. A dressed body (inner layers, several shells)
  cannot carry grown garments: El Roble needs a single-surface base body.
- V9.10.5 (12-23, Round 3): `acceptance/body_hull.py build BODY OUT` (the outside of a dressed, layered body as one
  closed shell: voxels, crack closing, flood fill, marching cubes, QEM decimation with folds and crumbs removed, the
  body's own weights; needs scikit-image + fast-simplification, in the ipctk venv; exit 0/3/2), `edon_anim.Rig(raw,
  mesh=NAME|INDEX)` (default still the skinned mesh with the most vertices), `cloth_ipc_check.py` (a named garment is
  never taken for the body), `agentic/`: 400 roles, a merge charges the window its instances were spawned in.
- V9.11.1 (12-23, island loop 1): `map_maker/island_play.py build|run|shots|verify` + `map_maker/godot/island/` (the whole
  round-2 island solid as drawn, the scan cities streamed round the Mom slice's hero, the traversal bot; needs xvfb:
  Godot's `--headless` keeps no MultiMesh data), `island_seat.py` (everything on the ground, off the roads, out of the
  water), `island_audit.py` (whole-island measurements), `boriken_anchors.py --offset NAME=DX,DZ`, `tile_streamer.gd`
  `dist_mode` ("anchor" default, "plate" = distance to the city's edge) and cities solid only while shown. Godot 4.4.1:
  add every shape before `body_set_space`; after switching a shape call `body_set_state(TRANSFORM)`, or it stays
  walk-through.
- V9.12 (12-23, island loop 2): `map_maker/island_terrain.py` (the 4 m ground of the whole island from USGS 3DEP + ESA
  WorldCover: coast, lakes, rivers, pads, surfaces; `HeightField` = Godot's own triangles), `island_tiles.py`,
  `island_plants.py kinds|scatter`, `island_world.py build|refresh|run|shots` + `map_maker/godot/isla/` (terrain.gd: 1,026
  height-map shapes for the whole island, near triangles = physics triangles; plants placed by one byte per cell and a hash
  that Python and GDScript share; needs xvfb). Heights come in raw files (`isla/ter/`): an export filter must name them.
  Godot 4.4.1 Compatibility: one texture has one filter, so nearest and linear reads need two textures.
- V9.13 (12-28, island loop 3, in progress): `map_maker/island_roads.py` (Overture's roads as one network at game scale: merged,
  joined, graded, bridged; `profile(pin=...)` holds a ring road at its city's level, `steepen()` lets only a road that would
  leave its hill climb more), `island_road_mesh.py`, `godot/isla/roads.gd`, the `roads` gate. Godot 4.4.1 Compatibility: a
  custom vertex array reaches the shader with only its first component (pack whole numbers under 2^24 in UV2); shader
  colours are display values; a ray can slip exactly between two triangles of a concave shape (cast a second one beside it).
- V9.14 (12-30, island loop 4): `map_maker/island_casas.py bake|rim` (the four cities' 7,490 buildings from their footprints:
  12 typologies, 11 roof forms, doors and storeys for a hero of 1.80 m; walls, relief, railings and solids in squares, zlib in
  `isla/ter/isla_casas_<tile>.bin`; `rim` turns the bare pad round a city green), `island_casas_tiles.py` (32 original facade
  tiles), `godot/isla/casas.gd` + `casas*.gdshader`, `suelo.gdshader`, `luz.gdshaderinc` (sliced loading; the sun's shadow
  baked as a height), `island_casas_check.py` (the independent checker: ten checks), the gates `kerb` and `casas` (run only when
  named), `island_casas_glb.py` (a block as a GLB), `island_manifest.py write|check` (a replay is the same or it says where
  not). `EDON_EXTERIOR=v2` gives the old city back. Lessons: beyond 4,096 m from the world's middle a float32 keeps 1/2048 m:
  put solid corners on that grid or the hero is thrown sideways; a value kept from another world (`skirt_bottom_local`) stood
  as a wall round Old San Juan for two loops; a fix proved at one place (6ca413b) made new jams at others: test the kind of
  place, not the place.
- `edon_studio/edon_region_alloc.py` + `acceptance/blender_region_decimate.py` — Fix #11 (Sigma's design): regions
  (face core / hair / body), weld, density normalization, planner (face priority, 35% body floor, waterfill,
  honest INFEASIBLE), per-region collapse with locked seams and small islands, floor re-plan, then the gates:
  islands, face (flagged dense rule), budget and the V9.4 shape gate (front silhouette vs the source: fused limbs
  fail; the body then takes triangles from the face). `blender -b --factory-startup --python
  acceptance/blender_region_decimate.py -- STATIC.glb OUT.glb REPORT.json --budget 4300`; exit 3 unless PASS.
  `acceptance/decimate_fit.py` raises a failing character's budget until every gate passes (Steven 12-12; the
  planner falls back to the dense face rule when a face core exceeds the budget). `acceptance/scorecard.py`
  (render scorecard), `acceptance/limb_census.py` (forearm/hand census of a rig).
- `neural/` — patches and tools for the V9.2.3 suite's networks (ENMD, ENCD, Almanac). Gates are
  pre-registered before training; `enmd_v4.npz` stays the default until Steven promotes a candidate. ENMD outputs
  are relative to its teacher's reference rotations: compare models trained on different teachers only in absolute
  positions (`neural/tools/enmd_heldout_abs.py`). `build_teacher_split.py` rebuilds the salsa teacher with Sigma's
  builder and another holdout; `salsa_lovo.py` runs leave-one-video-out (the builder survives 2 of 11 folds).
- `edon_studio/tests/` — pytest suite. `edon_studio/tools/node/` — validator scripts.
- Never commit the on-device `audit_report.json` / `AUDIT_SUMMARY.md` v1 files: they list key-file names.

## Next work, in order
Focus (Sigma, 12-16): the map maker, then training all the neural networks on the Ip-Man_Sensei corpus; character and
re-bake work is parked. Training waits on zips 01 and 05, the Kaggle V9 output and a GPU (V9.10.1 evidence, section
9). The next Kaggle run is eval-only (V9.10.1 `AUDIT.md`, section 5): checkpoints, parameter counts, group holdouts,
trivial baselines, safetensors parts.
Map maker next (V9.10.2 README, sections 10-11): Steven's grade of the clipped road strips (photo re-registered);
Sigma's builder fixed for the export's extent (heights, photo, `naip_land()`); portals on every door;
foot locking for walk and sprint; seat sockets and a per-character waterline for ride and swim; the playtest hero's
rig rebuilt (V9.8 pipeline), a fitted capsule (0.43 x 1.80 m) and a decimated build within the role budget; wall LOD
(README section 4); AgentGPT's rig GLB through `rig_map.py` and its Meshy clips through `locomotion_test.py`.
0. Steven's 38 original characters and 38 new ones (12-12) are rigged with `edon_fit_rig.py` + `rig_batch.py`.
   Tier 2 (human visual sign-off) is open for all of them. Steven re-generated the pocket teals in an A-pose and
   the poncho man without the cape: all three 43/43 with free arms (V9.5 evidence). Next: retarget the Mixamo clips
   bundled with the Meshy exports (`fight_lab/retarget_mixamo.py` must pick a clip by name: one FBX holds 5-20),
   big3 at 4,300 (V9.6: re-decimate with joint zones; run `acceptance/white_tris.py` on its 4,300 build and master to find
   the white triangles' cause: synthetic runs point at the texture cap, not the collapse), finger weights on the 76
   builds (`finger_donor.py`, master as donor, then the screen), decimated rigs for the
   nine newest characters. Wrist "flick" pendulum physics and MAREA renames are queued for later.
1. On-device audit of the 458 unmeasured FBX files (`docs/evidence/v911/unmeasured_fbx_manifest.csv`):
   `audit --scan <folder>`, then `reaudit OLD.json --fresh <new>.json`; certify with `--strict`.
2. Fix #11 decimation is in (V9.4 evidence): 32 of 38 PASS at 4,300, 6 INFEASIBLE by the design's flat minimums
   (Steven/Sigma decide whether planning may use the dense face rule). Next: joint-aware density (knees/elbows),
   texture size + NEAREST samplers are in (V9.5 `textures`; check one real Meshy GLB on the device), Tier 2 visual sign-off of the decimated rigs.
3. UAL65 rigging (Blender or template weight transfer) with a pose-deformation gate. 157 distinct
   files on the device already have exactly 65 joints: compare their bone names with `UAL65_BONES`.
4. Real keyframed clips; cutscene plans wired to rigs; Godot 4.4.1 / 4.7.2 import tests.
5. Zx-Ea-OS / Ip-Man_Sensei: sandboxed change -> tests + benchmarks -> keep or roll back.
