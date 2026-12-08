# Edon V9.2.10 evidence (2026-12-08)

This is an independent check of the V9.2.7 to V9.2.9 work (Mon Frère, Orion, Codex). It adds Godot 4.4.1 playback
validation and a new Leo leg candidate, made in answer to Steven's feedback on the kicks. All numbers were measured here.
Nothing is promoted and no ledger count changes. ENMD v4 stays the default and ENCD stays research.

## 1. Packages received
Four archives were received. Their manifests all verify: V9.2.7 handoff (193 entries), V9.2.8 hub (46), V9.2.9 hub (75),
and the V9.2.9 overlay (38).
Leo lineage, by SHA-256 (`lineage/sha256.txt`):

| file | sha256 | made by | change |
|---|---|---|---|
| LEO_V926.glb | 270a9da2... | Ezra (V9.2.6) | 68 clips |
| LEO_V927_BOUNDARY_LOCKED_CANDIDATE.glb | 18269e49... | Mon Frère | weights of LeoV16 primitives 2 and 4 |
| LEO_V929_SHOE_WEIGHT_CANDIDATE.glb | c53ba08d... | Mon Frère | shoe weights (primitive 4) |
| LEO_V929_JOINTS_CLEAN.glb | ffe2596f... | Ezra | joint indices on empty skin slots set to 0 |
| **LEO_V9210_LEG_CANDIDATE.glb** | **d47441db...** | Ezra | shirt, hip, knee and ankle weights |

My own diff tool confirms every step is weight-only (`lineage/*.json`). The original BIN bytes are kept as a
prefix. The JSON is otherwise identical: animations, nodes, skins, materials and geometry. Weights are finite,
non-negative, and sum to 1 within 4.5e-8.
Codex's PR Flag 62-clip file is in none of the packages, so his figures (57/62, Godot BoneMap) remain report-only.

## 2. Leo V9.2.9, checked independently
- **Khronos: 0 errors, but 118 warnings** (`ACCESSOR_JOINTS_USED_ZERO_WEIGHT`) in both V9.2.7 and V9.2.9. The default
  validator report is capped at 100 issues, which is why it showed 33/35. The weight tool emptied skin slots but kept
  their joint index. The new `edon_gltf_fix.zero_unused_joint_slots` zeroes 118 slots, giving `LEO_V929_JOINTS_CLEAN.glb`:
  0 errors and 0 warnings. Deformation is identical: rest + 68 clips, max 0.0 m over 2,989,688 vertex comparisons
  (`leo/crossfile_v929_vs_clean.json`).
- Blender acceptance passes: 68 clips, no NaN, 4,286 triangles, 2,584 vertices, 65 joints.
- My deformation screen reproduces **42/68 (V9.2.7) and 44/68 (V9.2.9)** exactly. 25 clips pass in all three versions,
  17 flip at V9.2.7 and 2 at V9.2.9 (Wing Chun, Kickboxing/Taekwondo). There are no regressions.
- Visually, the torn and spiked shoe of the V9.2.6 kicks is gone in V9.2.9 (`visual/closeup_*_foot_r.png`, left V9.2.6, right V9.2.9).
- Fight and sport gates are unchanged to four decimals, although Leo's vertices moved by up to 16 cm.

## 3. Godot 4.4.1
Official build; its SHA-512 matches the release's published list. Scope: headless skeleton playback of every clip,
with no rendering and no device. New tools: `acceptance/godot/playback.gd` and `acceptance/godot_blender_compare.py`.
- **Runtime import** (`GLTFDocument`, bake 60 fps): 248 clips across Leo V9.2.6, V9.2.7, V9.2.9 and PR Flag V9.2.6.
  Joint positions match Blender within **2.8 µm** (Leo) and **4.8 µm** (PR Flag) at key times shared by every
  track. Between keys they differ by at most 2.0 mm, because glTF asks for slerp (Godot) while Blender's
  importer interpolates quaternion components linearly. The leg candidate gives the same result (68 clips, 2.8 µm).
- **Editor import, default settings:** the import succeeds. In headless mode four dummy-renderer texture messages
  appear, the same for every file. Clips named `*_Loop` are renamed (suffix dropped) and set to loop. The import is
  **lossy: up to 1.43 cm (Leo) and 3.39 cm (PR Flag)**.
  With `animation/fps=60` and the AnimationPlayer optimizer off, it is exact again: 3.0 µm and 5.0 µm. Use
  `godot/recommended_PR_FLAG_V926.glb.import` as the template for Barrio Boricua.

## 4. Fight-lab measurement fix (test first)
The overlap exclusions counted a vertex as part of a limb only when one bone carried more than 0.3. That misses
smoothly skinned fingertips: 9 per hand on Leo already. Both labs now use `fight_export.in_bone_set`, where a vertex
belongs to the limb if any one bone carries more than 0.3 or the limb's weights sum past 0.5.
Under the corrected rule the V9.2.6 Leo still passes all five fight styles (`leo/fight_sport_gates.json`).

## 5. The leg candidate (answer to Steven: "the legs are still messed up at the knees and ankles")
`acceptance/weight_lab.py` reproduces the screen's per-part flags exactly (11, 8 and 9 clips) and names the failing
edges by bone:
- **Skin (#0):** the fingers. The low-poly hand joins fingers with shared edges, which stretch when fingers curl
  differently.
- **Shirt (#2):** armpit and shoulder top.
- **Pants (#3):** hip and knee creases.

**Knee and ankle** (`acceptance/leg_blend.py`, a new quality measure for kicks):
- **Knee:** Leo's knee has only three edge rings, with uneven per-vertex weights.
- **Ankle:** the trouser cuff rings were 100% shin, so the cuff lifted off the shoe.
- **New blend:** smooth and uniform around each ring. The knee blend is 8 cm wide, centred 4 cm below the knee, with
  the back of the knee blending 3 cm higher. The cuff takes 70% foot weight. Seam partners always keep identical weights.

| (worst over clips, left / right) | knee pinch (min triangle area) | knee max stretch | cuff gap |
|---|---|---|---|
| kicks, V9.2.9 | 0.058 / 0.059 | 1.41 | 4.8 / 5.2 cm |
| kicks, leg candidate | **0.137 / 0.096** | 1.55 | **1.7 / 2.3 cm** |
| held-out clips, V9.2.9 | 0.084 / 0.031 | 1.41 | 3.5 / 5.9 cm |
| held-out clips, leg candidate | 0.088 / 0.073 | 1.56 | 1.4 / 2.5 cm |

The held-out clips are crouch, jumps, roll, swim, kneel, sit, sprint and Mixamo_Jump. None were used to choose the settings.
The candidate also keeps the hip smoothing (fit on template clips) and the shirt smoothing (fit on Mixamo clips).

| check on LEO_V9210_LEG_CANDIDATE.glb | result |
|---|---|
| deformation screen | **54/68** (44 before), 10 newly passing, **0 regressions** |
| Khronos | 0 errors, 0 warnings |
| Blender acceptance | pass, 68 clips, no NaN, geometry and skeleton unchanged |
| seams | 33 coincident cross-part vertex pairs, identical weights (0 mm) |
| fight lab, 5 styles (corrected rule) | all pass, same values as the V9.2.6 Leo |
| sport lab, 5 clips | unchanged (kick and dribble pass; baseball and Leo's free throw fail as before) |
| Godot playback | 68 clips, 2.8 µm |

Visually (`visual/leg_*`): the **ankle hole is mostly closed**, and the **knee is only modestly softer**. Three edge
rings cannot hide a 110-degree kick under linear blend skinning. The real knee fix is one or two more edge loops,
which is a geometry change waiting for Steven's go-ahead.

Rejected: a finger-smoothing variant reached 58/68 but was fragile, the result not monotonic over settings. It also
reshaped Leo's fist: in boxing at frame 92 his pinky went 4.4 cm into PR Flag's forearm (F1 fail)
(`leo/screen_REJECTED_finger_smoothing_candidate.json`).

**Still flagged (14):**
- 11 on the fingers (#0, a topology limit).
- 3 sport clips on the shoulder (#2).

**Decision needed:** `Pistol_Aim_Down/Neutral/Up` are static poses, with 195 tracks and none changing, like `A_TPose`.
Their only remaining flag is the screen's no-motion rule. Adding them to the screen's static list is a policy change,
not made here.
The candidate is not entered in the ledger. A human visual sign-off (Tier 2) comes first.

## 6. PR Flag hands
I reproduced Mon Frère's audit independently (`pr_flag_hands.json`):
- 394 left and 306 right hand-dominant vertices.
- 6/40 weighted finger slots, all on the middle-finger chain.
- Fingertip joints 4.5-5.0 cm from the mesh.

The mesh is a **mitten** (`visual/prflag_rest_hand_r.png`). Plan: thumb weights, a knuckle blend on the finger block,
and curl-and-oppose grips, gated by the screen and the sport lab's S2 hold test.

## 7. Studio hub
- The hub's 14 regression tests pass here (`hub_tests.txt`). The V9.2.9 Ea console answers only from evidence.
- The older V9.2.7 prototype HTML contains unmeasured claims that should not be repeated:
  - a 20,000,000-triangle ceiling (it is 200,000,000);
  - "PR Flag hand coverage 6/40 → 36/40";
  - "54/54 tests";
  - canned replies saying repairs were done.
- Its "Patch 1" Blender script clamps `rotation_euler` curves, but glTF imports use quaternions, so it does nothing.
  It also decimates skinned meshes in place. Do not run it.

## 8. Open
- Knee edge loops for Leo (needs Steven's go-ahead).
- Leo's finger topology.
- The static-pose decision.
- PR Flag thumb and knuckle work.
- Codex's 62-clip file and receipts.
- The full salsa corpus (d7a6f698) and the Ip-Man_Sensei corpus.
- Tablet testing.
