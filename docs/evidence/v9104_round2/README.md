# V9.10.4: Round 2 of the council loop: foot lock, touch controls, the El Roble outfits, the NeDo search

Local commit only (not pushed: push, spending and the animals' destination are Steven's decisions). Deadline set by
Steven: 12-21 11:59 PM ET (12-22 04:59 UTC). **Perfect: 0** until Steven grades it. **Tablet: NOT RUN** (the phone
runs below are a 390 x 844 window on this machine with injected touch events, not a device). **El Roble production:
0** (every garment fails its gates on the playtest hero; section 4). **NeDo: MISSING** (0 runs; section 4.1).

Labels: VERIFIED (measured here, file cited), CONTRADICTED (a claim the bytes do not give), ARITHMETIC ONLY,
UNVERIFIED (REPORTED), NOT RUN, MISSING.

## 1. Round 2 in one table

| item | value |
|---|---|
| round | 2 (12-20, UTC) |
| prompt | `docs/rounds/ROUNDS.md`, Round 2: foot lock for the sprint, touch controls and the phone HUD, the El Roble inmate outfits (Steven, direct), ORION GDD follow-ups, 4,000 animations, training, the council's relays |
| swarm | waves 3-4: 6 instances spawned, 6 finished, 0 failed or cut, 6 packets merged (34 + 56 new ledger results, 0 conflicts), 6 dispelled; council: AgentGPT's relays rev 15-20 and rev 21-22 ingested as REPORTED; ledger 281 results, 47 open questions; $0 (section 8) |
| slice checks | run r3 (clean build): desktop 1280 x 720 **22 of 23**, phone 390 x 844 **22 of 23**, touch 390 x 844 **16 of 16**. The one fail, `clip_floors`, is the sprint clip's own foot slide (0.571 of the body at its matched speed), reported on purpose; with the foot lock the drawn sprint foot slides 0.046 (section 2) |
| El Roble | 7 garments (tee, tank, long shirt, pants, shorts, jumpsuit, shoes) grown from the hero's body by Edon's own `garment_grow.py`, labelled synthetic: **intake 7, verified 0, production 0**; every garment fails Garment Studio's poke gates and the cloth check (ipctk) at rest and in all 368 sampled frames; cause: the hero is a dressed body with internal layers (section 4.6) |
| tests | full suite **603 passed, 1 skipped, 0 failed**; Round 2's new tests: 4 + 5 + 5 + 4 (ipctk venv) + 7 + 3 + 4 (foot lock, cover, grow, cloth check, touch, door ground, BVH retarget); every one fails or cannot load on b1a2919 (section 9) |
| animation library | **178** moving motions by name of 4,000 (gap 3,822); 276 distinct motions; 3,108 clip instances in 127 files; +125 from 126 CMU clips retargeted onto the hero (section 5) |
| training | lidar_v4 CPU lane under `training_policy.py`: 6 runs, best `lidarv4-hgb-realonly-20261220-trn02w4-6cfc9a06` balanced accuracy 0.5508 on the frozen real-only val (117 groups, 1,472 rows); Ezra re-graded all 6 from their saved predictions (6/6 agree); two promotions are within noise (section 6) |
| map | the door ground no longer reads as water: the hidden island had hidden the sun; the interior test passes 19 of 19 with the patch (section 7) |
| quota | swarm: wave 3's 3 instances in the 01:21-06:21 UTC window (11 of 12 there with Round 1's 8), wave 4's 3 in 09:48-14:48 (3 of 12); $0 spent; this session hit the 5-hour usage limit once and resumed |

## 2. Foot lock (wave 3's ANM-07, integrated)

`map_maker/godot/mom/foot_lock.gd` is a `SkeletonModifier3D`: while a foot's planted point is planted (the same
`pick_contact` rule as Round 1), a two-bone IK holds it where it touched down; the knee may move at most 4.5 cm a tick
(`max_knee_step_m`); `lock_enabled` turns it off. `mom_player.gd` adds it after calibration. The slide measure reads
the drawn foot (`fl.shown`, after the IK) against its anchor (`fl.planted`), so it measures what a player sees.

| gait (speed-matched, straight) | Round 1 run 3, no lock | Round 2 r3, lock on | bound |
|---|---|---|---|
| Walk_Loop | 0.117 of the body | **0.0214** (1,273 samples) | 0.15 |
| Jog_Fwd_Loop | 0.100 | **0.0157** (121) | 0.15 |
| Sprint_Loop | 0.509 | **0.0458** (88) | 0.15 |
| control: walk at 1.45x, unmatched, lock off | 0.310 | 0.3098 (391) | must slide more |

The lock set 203 anchors in the desktop run. `clip_floors` still FAILS on purpose: the sprint clip itself steps at
4.93 m/s, slower than the jog's 5.78 m/s, and slides 0.571 at its matched speed; the game keeps the sprint 15% over the
jog (6.64 m/s, the clip played 1.35x) and the lock hides the slide. A better sprint clip is still needed (Round 3).
Not measured: how the held leg looks (knee pops, stretch). That is Steven's grade.

## 3. Touch controls and the phone HUD

`map_maker/godot/mom/mom_touch.gd`: an on-screen stick (bottom left; a short push walks, a full push jogs), buttons
Correr (sprint), Saltar (jump) and Usar (use), and a drag on the right half turns the camera. The errand HUD wraps at
phone width (8 lines at 390 px, all visible; `hud_fits`, `prompt_fits`). `mom_slice.py run --touch-test` injects touch
events with `Input.parse_input_event` under xvfb. No device was touched.

| check | value (r3, 390 x 844) |
|---|---|
| touch_stick_jog | 10.57 m forward in 2.02 s, 0.0 m sideways, gait jog |
| touch_jump_second_finger | 1 jump, rise 0.941 m, the stick still held, yaw change 0 |
| touch_stick_walk | gait walk, 0.981 m/s |
| touch_sprint | gait sprint, 6.644 m/s |
| touch_release_stops | 0.0 m/s |
| touch_camera | yaw change 0.5 rad, the hero moved 0 m |
| touch_use_interacts | inventory ["pan"], prompt "Usar - Comprar pan" |
| touch_events_delivered | 10 touches, 8 drags |

Shots: `play/touch_phone/t1_touch_jog_390x844.png`, `t2_touch_sprint`, `t3_touch_use`. The desktop and phone play
runs (22 of 23 each, same checks as Round 1 plus `hud_fits`, `prompt_fits`, `foot_lock`) are in `play/*/REPORT.json`;
the build's script hashes (`play/PROVENANCE.json`) equal the committed scripts.

## 4. El Roble inmate outfits (Steven's direct task)

### 4.1 NeDo: MISSING

Steven asked for NeDo to make the set. `NEDO_SEARCH.json` lists every place searched:
- this machine's whole filesystem (232,099 files, 31,617 folders) and the members of 96 zips nested up to 3 deep
  (0 zip errors), by the pattern `nedo|ne[-_ ]do|sensei|ip[-_ ]?man`;
- Google Drive, Notion, the artifacts list and GitHub;
- Remote Control (0 folders shared with this session).

Result: **0 NeDo files** (no code, config, weights or data). "Ip-Man_Sensei" matches only Sigma's PINO grade code and
report: 11 distinct files, inventoried with size and SHA-256 from their bytes, 0 checkpoints. AgentGPT reports the same
for its workspace (0 artifacts; UNVERIFIED (REPORTED)).

So: **0 NeDo runs**. The set below is made with Edon's own tools and labelled synthetic. To run NeDo, Sigma or Steven
supplies its code, weights and config, or shares the folder that holds them through Remote Control.

### 4.2 The set: `acceptance/garment_grow.py`

`garment_grow.py grow BODY.glb OUT_DIR` grows each garment from the body surface it covers. The body's faces are picked
by the skin weights of the garment's bones, offset out along the body normals by the gap (1.8 cm for the tee), cut at
hem planes and cleaned of small pieces. The garment then takes the body's weights. The output:
- PS2 look: NEAREST samplers 9728/9984, 128 x 256 textures;
- seams split so each UV island keeps its normals;
- prints: "0347" on the chest and "EL ROBLE" across the back.

| garment | run ID | triangles | SHA-256 (prefix) |
|---|---|---|---|
| tee | R2-ELROBLE-W0-TEE-20261220 | 634 | 963c1dd40d5f |
| tank | R2-ELROBLE-W0-TANK-20261220 | 477 | 0925e05f2199 |
| shirt_long | R2-ELROBLE-W0-SHIRT_LONG-20261220 | 855 | 20499e0cee23 |
| pants | R2-ELROBLE-W0-PANTS-20261220 | 846 | 4f284a61b3e0 |
| shorts | R2-ELROBLE-W0-SHORTS-20261220 | 327 | b205b96a073c |
| jumpsuit | R2-ELROBLE-W0-JUMPSUIT-20261220 | 1,242 | d92a589cb8c7 |
| shoes | R2-ELROBLE-W0-SHOES-20261220 | 646 | e8c80735b509 |

A second run from scratch with the final code gave the same garment and fitted GLBs byte for byte, and the same
cloth-check totals. `--wrap N` adds a Laplacian wrap: N passes of smoothing plus projection outside the body, then up
to 8 settle passes. It is OFF by default: on the hero, 12 passes raised the rest crossings on 5 of the 7 garments
(table 4.5). On a clean grooved tube it removes every flipped face (test).

### 4.3 Garment Studio V9.10.4

- `correspond(..., body_N)`: a body face counts as covered only if it faces the way the cloth faces. Before, a limb
  beside the cloth was culled as "under" it.
- `small_shells` finds shells by shared welded edges (`_edge_shells`). The old vertex connectivity merged a pendant
  that touches the body at one vertex into the body, contradicting its own docstring.
- `fit(cover_normals=..., cull_shells=...)` default False, so the Python keeps V9.10.3. The CLI defaults both on
  (`--no-cover-normals`, `--no-cull-shells` turn them off).

### 4.4 The cloth check: `acceptance/cloth_ipc_check.py` (ipctk 1.6.2, MIT)

`cloth_ipc_check.py FITTED.glb --garment NAME` skins the body and the garment together at rest and in every clip. It
samples 5 fps, frames 2-24 of each clip: 368 frames on the hero. In every frame it counts:
- edge-triangle crossings between garment and body, after a hash-grid broad phase;
- the garment's crossings with itself;
- `has_intersections` as a second opinion;
- contact pairs and the minimum distance, when nothing crosses.

PASS only if no frame crosses. This is a discrete check of sampled frames with ipctk's geometry queries, **not an IPC
cloth simulation**; motion between frames is not tested. It runs in a venv (`ipctk`, numpy 2.5.3, scipy 1.18.1). Exit
codes: 0 pass, 3 fail or refused, 2 usage, 4 no ipctk. Two lessons from building it:
- ipctk deadlocked with a Python-lambda filter: the native `make_vertex_patches_filter` plus `set_num_threads(1)` are
  used instead.
- `compute_minimum_distance` returns the squared distance; the tool takes the root.

### 4.5 Grades

Garment Studio (CLI defaults + `--cull`) and the cloth check, wrap 0 (the default) and wrap 12. Each cell gives
Garment Studio's rest / pose pokes, then the cloth check's rest crossings / self-crossings.

| garment | wrap 0: GS | wrap 0: ipctk | wrap 12: GS | wrap 12: ipctk | frames crossing (both) | rest crossings by body joint (wrap 0) |
|---|---|---|---|---|---|---|
| tee | 1 / 43 | 110 / 69 | 2 / 60 | 106 / 56 | 368 / 368 | pelvis 32, upperarm_r 20, thigh_r 20 |
| tank | 1 / 55 | 107 / 57 | 4 / 65 | 96 / 62 | 368 / 368 | pelvis 38, spine_03 24, thigh_r 20 |
| shirt_long | 3 / 71 | 89 / 84 | 0 / 59 | 108 / 61 | 368 / 368 | pelvis 29, thigh_r 20, upperarm_r 18 |
| pants | 6 / 87 | 141 / 109 | 3 / 84 | 190 / 136 | 368 / 368 | pelvis 51, thigh_r 41, calf_l 34 |
| shorts | 0 / 41 | 57 / 47 | 2 / 49 | 120 / 63 | 368 / 368 | pelvis 55, thigh_r 2 |
| jumpsuit | 3 / 96 | 165 / 169 | 10 / 116 | 229 / 183 | 368 / 368 | thigh_r 47, calf_l 39, foot_l 23 |
| shoes | 10 / 33 | 241 / 67 | 17 / 52 | 296 / 139 | 368 / 368 | foot_r 68, calf_l 65, calf_r 58 |

Verdict: **intake 7, verified 0, production 0**. Every garment fails `poke_poses`, and all but the wrap-0 shorts fail
`poke_rest`. Every garment fails the cloth check in every sampled frame; `has_intersections` agrees everywhere. The
pants and jumpsuit also fail `hems_closed`: 5 open boundary loops (3, 44, 21, 4 and 9 vertices) at the cuffs and the
crotch.

Files: `el_roble/EL_ROBLE_GRADES.json` (both runs: run IDs, SHA-256, gates, crossings), and
`el_roble/wrap0/<garment>_fit.json` and `<garment>_ipc.json`. Contact sheet: `el_roble/shots/el_roble_r2w0_sheet.png`
(Godot 4.4.1, the fitted GLBs at rest and at Walk_Loop 0.5 s). At rest every piece reads as clothing. In the walk the
hero's jeans show through the pants and jumpsuit legs, and a web of cloth hangs between the legs.

### 4.6 Why everything fails: the hero is a dressed body

The playtest hero (b16822f959c5: 4,075 triangles, 1,793 welded vertices) is a dressed figure, not a body:
- Slices through the mesh show the thigh tubes rising inside the pelvis to y ~0.96 m. Pelvis faces sit inside the
  waistband, the arm tubes start inside the torso, and the jeans' cuffs over the shoes carry inner leg layers.
- By shared edges it is 5 shells: the body (4,022 faces), a pendant of 41 faces up to 3 cm off the chest, and three
  4-face bits.
- Its own skin stretches in Idle_Loop up to 1.6 at the armpits (p99 1.01, max 2.77).

A garment grown from that surface copies the inner layers. Its offset copies cross each other (the self-crossings) and
cross the body (pelvis, thighs, upper arms, calves: the joints in the table). Three repairs were tried and not kept:

| attempt | tee result |
|---|---|
| inner faces dropped by face-normal rays | 67 faces dropped; open hems 9 / 17 / 7 / 2; rest crossings 128 (worse) |
| inner faces dropped by bone-axis rays | 139 faces dropped; 8 open hems; rest crossings 83, self 72 |
| the tee's band grown without the thigh bones | holes at the hips; rest crossings 162 |

What is needed: an undressed, single-surface base body. Either Sigma removes the hero's inner layers, or a clean base
body is supplied, or Round 3 builds one (the outer hull of the hero with its weights). Then the same commands are
re-run. The garments are labelled `source_type: synthetic`; no net is trained on them: 0 rows admitted, since none
passes its gates. AgentGPT's El Roble runs (R12-R15: two procedural outfits on a 14-joint proxy, R14 "contact 42/42,
penetration 0 sampled") are UNVERIFIED (REPORTED), and are on a proxy, not on this hero: they are not the same gate.

Reproduce (from `edon_studio/`; the hero is the Round 1 slice's `hero.glb`):
```
python3 -I acceptance/garment_grow.py grow HERO.glb OUT/garments --wrap 0 --json OUT/grow.json
python3 -I acceptance/garment_studio.py fit HERO.glb OUT/garments/el_roble_tee.glb OUT/fit/tee.glb --name ElRoble_tee --cull --write-failed --json OUT/fit/tee.json
VENV/bin/python -I acceptance/cloth_ipc_check.py OUT/fit/tee.glb --garment ElRoble_tee --json OUT/fit/tee_ipc.json
```

## 5. Animation library: census r2

Ezra re-ran `acceptance/anim_census.py` from bytes over Round 2's 49 paths plus the retargeted CMU file:
`census/census_r2.json`, with the labels in `census/labels_r2.json`. It equals the ANM-03 instance's own count
(`census/census_delta_anm03.json`).

| census | files with clips | instances | distinct motions | moving names (toward 4,000) | gap |
|---|---|---|---|---|---|
| r1 (Round 1) | 116 | 2,929 | 142 | 48 | 3,952 |
| r2 baseline (ANM-02's 49 paths) | 126 | 2,939 | 151 | 53 | 3,947 |
| **r2 + 126 CMU retargets** | 127 | 3,108 | 276 | **178** | **3,822** |

The CMU clips:
- Retarget: wave 3's ANM-02 downloaded a sample of 126 BVH files (271,488,513 bytes; 13 categories, about 10 each)
  from the CMU Graphics Lab Motion Capture Database's cgspeed BVH conversion (GitHub copy una-dinosauria/cmu-mocap).
  Wave 4's ANM-03 retargeted them onto the hero with the new numpy BVH path in `fight_lab/retarget_mixamo.py`
  (no Blender needed).
- Accuracy: bone direction error max 8.7e-5 degrees. The neck chord error has median 19 degrees: CMU's Neck1 has no
  UAL65 joint.
- Count: 126 names give +125 motions; CMU 14_31 and 14_36 are byte-identical sources.
- Labels: `retargeted`; the source is real motion capture.
- Floor: the hero's feet sit a median 2.5 cm below rest (68 of 126 clips more than 2 cm below), so they need a floor
  fix or the foot lock.
- Not done: the Godot import and Steven's visual grade (NOT RUN).
- Licence, as read from the conversion's READMEFIRST.txt (the CMU site is not reachable from here): "free for use in
  research and commercial projects worldwide", with an acknowledgement requested.

The full set (about 2,435 trials, ~5.9 GB) waits for Steven's approval.

## 6. Training (Steven's 12-19 rule)

Wave 4's TRN-02 instance ran the lidar_v4 CPU lane here under `training_policy.py`:
- Data: Sigma's LIDAR_URBAN `lidar_map_elements_v4.npz` (6904b6f78fef), 19,519 rows.
- Labels: 9,731 rows real; 9,788 synthetic (the TREES rows, whose size and vertex features are literals written by the
  pack's `process.py`, line 68).
- Validation, frozen and real-only: 117 whole groups, 1,472 rows. The 1,329 synthetic rows of val groups never train.
- Promotion: only on a measured gain; a regression never replaces the best.

| run ID | train set | balanced accuracy | accuracy | verdict |
|---|---|---|---|---|
| lidarv4-majority-realsyn-20261220-trn02w4-5539dce4 | real + synthetic, 16,718 | 0.0000 | 0.0000 | baseline |
| lidarv4-majority-realonly-20261220-trn02w4-d46a9fb0 | real, 8,259 | 0.0909 | 0.5469 | promoted |
| lidarv4-logreg-realsyn-20261220-trn02w4-0d5297ec | real + synthetic | 0.4149 | 0.4056 | promoted |
| lidarv4-logreg-realonly-20261220-trn02w4-a7f0e2d2 | real | 0.4507 | 0.4293 | promoted |
| lidarv4-hgb-realsyn-20261220-trn02w4-8bf6626c | real + synthetic | 0.5496 | 0.8159 | promoted |
| **lidarv4-hgb-realonly-20261220-trn02w4-6cfc9a06** | real | **0.5508** | 0.8254 | promoted, **best** (a6197557286f) |

Ezra's regrade (`training/lidar_v4_regrade_ezra.json`) took each run's saved predictions. For all 6 runs:
- the val rows equal the frozen manifest;
- the saved labels equal the data file's `y_class`;
- the recomputed balanced accuracy and accuracy equal the reported ones exactly;
- the checkpoint SHA-256 matches.

The checkpoints are JSON or npz (no pickle). Noise flag: by a paired bootstrap over the 117 val groups, two promotions
have 95% intervals that include 0:
- hgb-realsyn over logreg-realonly: +0.099, [-0.018, 0.198];
- hgb-realonly over hgb-realsyn: +0.0011, [-0.0076, 0.0107].

The policy's rule (gain > 0) let both through: Steven's call (section 10). The lane's code stays a proposal with the
packet; it is not committed. The data's licence is unproven: the pack's own README says verify before shipping.
Not run here: the 8 nets on the Ip-Man_Sensei corpus (zips 01 and 05 missing, no GPU, Kaggle not reachable).
AgentGPT's V15-V18 numbers are UNVERIFIED (REPORTED).

## 7. Map: the door ground (wave 4's BLD-19, integrated)

Cause, measured by the instance: the interior test hides Sigma's island while the walker is inside. The world's only
sun is a child of that island, so it went dark too, and the ground at the door, lit by the sky alone, read as water. A
per-door model estimated 6,189 of 6,599 doors water-coloured without the sun, and 3,086 with it (ARITHMETIC ONLY).

Fix:
- `interior_test.gd` copies the island's DirectionalLight3D out of the hidden island (`world_sun_N`). The copy is off
  while the walker is in the cell and on outside.
- `exterior_v2.gd` lays a stone apron (0.6 x 0.35 units, colour (0.62, 0.56, 0.48), `door_aprons_v2`, no collision)
  at every door.

Run here on a copy of the V9.10.2 close-out world with the committed scripts (`world.gd --interior-test ponce
--shots`): **PASS 19 of 19**. The Ponce tile has 2,345 doors and 2,345 aprons; 2,125 frames, 0 overlaps, the camera
never inside geometry. The water-coloured share of the ground half of the shots fell:

| shot | before | after |
|---|---|---|
| door, 1920 x 1080 | 0.764 | 0.189 |
| back outside, 1920 x 1080 | 0.697 | 0.202 |
| door, 390 x 844 | 0.238 | 0.053 |

See `map/door_ground_before_after.jpg`. Up close, the ground is now the city photo under the sun: a soft blur, not
pavement. A close-range ground texture is a follow-up. Also open: 762 doors face another building's footprint within
1 m (door placement).

## 8. Council and swarm

| wave | instances | merged | new results | conflicts | queued follow-ups |
|---|---|---|---|---|---|
| 3 | ANM-07 (foot lock), ANM-02 (4,000 plan), TRN-21 (training inventory) | 3 | 34 | 0 | 10 |
| 4 | ANM-03 (CMU retarget), BLD-19 (door ground), TRN-02 (lidar_v4 lane) | 3 | 56 | 0 | 13 |

Totals: 14 instances since Round 1, all dispelled. Ledger 281 results, 30 tasks queued.
`agentic/ledger_run1219.json`, `instances_run1219.json`, `merge_w3.json`, `merge_w4.json`. Known defect in the swarm
tool: a merge after its window closed opened a new window and charged wave 4's 72.5 minutes there (the window state
reads 112.1 of 100 budgeted minutes in 09:48-14:48). The fix needs a failing-first test.

AgentGPT's relays, all ingested as UNVERIFIED (REPORTED):
- Rev 15-20 (Rounds 3-11).
- Rev 21-22 (Rounds 12-15), 22 results:
  - evidence zips of 59 and 70 entries (not here);
  - El Roble R12-R15 on a 14-joint proxy;
  - V15's mesh_family balanced accuracy 0.4915;
  - Kaggle 24:57 of 30 h used;
  - NeDo not found in AgentGPT's workspace;
  - its Round 16 P0 for Ezra: sprint foot lock + Mom route, V15 Mocap save, NeDo recovery.

Four questions went back: the zips; R14's El Roble GLBs for `cloth_ipc_check.py`; the census rule behind 3,858;
Sigma's NeDo files.

## 9. Tests

Full suite: **603 passed, 1 skipped, 0 failed** in 3 min 47 s (`./run_edon.sh test -q` with `EDON_GODOT` set, so the Godot contact and touch tests
ran). The cloth-check tests need ipctk: 4 passed in the venv, skipped under the system Python. Failing-first: Round 2's
new tests on b1a2919 (V9.10.3) and on this commit.

| test file | on b1a2919 | now |
|---|---|---|
| test_foot_lock_v9104.py | 4 failed | 4 passed |
| test_garment_cover_v9104.py | 5 failed (`correspond` has no `body_N`, no `small_shells`, `fit` has no `cover_normals`) | 5 passed |
| test_garment_grow_v9104.py | collection error (no `garment_grow`) | 5 passed |
| test_cloth_ipc_v9104.py (venv) | collection error (no `cloth_ipc_check`) | 4 passed |
| test_mom_touch_v9103.py | 6 failed, 1 skipped (`run()` has no `touch_test`) | 6 passed, 1 skipped (+1 with EDON_GODOT) |
| test_door_ground_v9103.py | 3 failed (no apron) | 3 passed |
| test_retarget_bvh_v9104.py | collection error (`bpy` required at import) | 4 passed |

The small-shells test also failed on the first `small_shells` (vertex connectivity) before `_edge_shells`.

## 10. Not run / open, and questions

Not run or open:
- **Tablet: NOT RUN.**
- **Perfect: 0.**
- **NeDo: MISSING** (0 runs).
- **El Roble production: 0**; it needs a clean base body.
- The held leg's look: Steven's grade.
- The CMU clips in Godot: NOT RUN.
- The sprint clip: `clip_floors` fail.
- Close-range ground texture, door placement (762), wall LOD.
- The lidar lane's code: proposal, not committed.
- AgentGPT's evidence zips: not here.
- The swarm's window accounting.

Questions for Steven:
1. NeDo's files, or a Remote Control folder on the disk that holds them.
2. A base body for El Roble: supply one, or may Round 3 build one from the hero's outer hull?
3. The CMU full download (~5.9 GB), and whether the 126 retargets count toward 4,000.
4. The promotion rule: gain > 0, or a bootstrap lower bound > 0? Under the second, the lidar best would stay
   logreg-realonly.
5. The lidar TREES rows' source type.
6. The lidar data's licence.
7. Pushing.

## 11. Files

New:
- `edon_studio/acceptance/garment_grow.py`, `acceptance/cloth_ipc_check.py`, `acceptance/godot/garment_preview.gd`;
- `map_maker/godot/mom/foot_lock.gd`, `mom_touch.gd`;
- tests: `test_foot_lock_v9104.py`, `test_garment_cover_v9104.py`, `test_garment_grow_v9104.py`,
  `test_cloth_ipc_v9104.py`, `test_mom_touch_v9103.py`, `test_door_ground_v9103.py`, `test_retarget_bvh_v9104.py`.

Changed:
- `edon_garment.py` (cover normals, edge shells), `acceptance/garment_studio.py` (CLI flags);
- `map_maker/mom_slice.py`, `godot/mom/mom_player.gd`, `mom_slice.gd` (foot lock, touch, HUD wrap);
- `map_maker/godot/exterior_v2.gd`, `interior_test.gd` (door aprons, suns);
- `fight_lab/retarget_mixamo.py` (BVH path, bpy optional);
- `agentic/core.py` + its test (packet shape checks).

Evidence: this folder.
