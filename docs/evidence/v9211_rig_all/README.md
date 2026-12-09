# V9.2.11 — every Meshy character rigged and animated; the arm/rib glitch fixed

Steven's request: "rig and animate every single one of my 3-D characters", "don't lower their triangles",
"the arms look glitchy ... it looks like the ribs are kinda merging with the arms", and use the perfected Leo
("it will be way simpler to animate his feet/shoes correctly on the kicks").

Everything below was measured in this session. Rigged GLBs are not committed (size, redistribution); this folder
holds the code results, measurements and pictures. Nothing here is certified beyond Tier 1 numbers:
**Tier 2 (Steven's visual sign-off) is open for every character.**

## 1. Intake
- 20 zips arrived (Steven mentioned 21 in total). `audit`: **36 distinct models, 17,243,279 triangles**, all
  measured, all unrigged (0 joints); certified within the 200,000,000-triangle ceiling (`audit_36_models.json`).
- Two files are named Leo. **The perfected Leo is `GTA_SA_Leo_Plaid_Cargo`** (bundle 681610, model `82d42b1e`,
  404,630 triangles): blue cap, plaid shirt over a white tee, khaki cargos, white shoes — the established Leo look.
  `GTA_SA_Leo_Brown_Shirt` (a89458, `810b5b0e`, 948,240 triangles) is a second Leo look; both are rigged.
- Two 3MF files are untextured 75 mm 3-D-print models (a spiky-dread male in a T-pose, a long-dread male);
  they are converted to 1.8 m and rigged as well.
- Conversion (`acceptance/blender_to_static_glb.py`) keeps every triangle. Measured exceptions: 4 faces that were
  exact duplicates (same 3 vertices listed twice) in 3 low-poly OBJs, and 10 + 6 degenerate faces (a vertex
  repeated, zero area) in the 3MFs, are dropped by Blender. A Blender 4.0.2 bug was found on the way: calling
  `Mesh.calc_loop_triangles()` before the glTF export makes it drop some Meshy meshes ("Array length mismatch");
  the converter no longer calls it (regression test).

## 2. Why the arms merged with the ribs
The V9.2.2 transfer scaled each character to the template's height and copied every vertex's weights from the
nearest point of the template body. The template stands in a **T-pose** (arms horizontal at 1.44 m); every Meshy
character stands in an **A-pose**. An A-pose arm hangs beside the template's ribs, so its skin took rib weights.
- Reproduced in a test on synthetic figures (`tests/test_fit_rig_v9211.py`): with the arms 60° and 70° below
  horizontal (Leo's range) the arm vertices got only **0.17 and 0.11 arm weight** — 83–89% of the arm followed
  the torso. At 45° the arm weight was right but the bone was wrong (0.36 on the correct bone).
- Why the old screen numbers looked fine: the arms barely moved. On SEIS, `A_TPose` scored stretch 1.000 — the
  arms never left the A-pose (`seis_before_after.jpg`, top row).

## 3. The fix: a fitted rig (`edon_studio/edon_fit_rig.py`)
1. **Joints found on the character**: front-silhouette rows (arm/torso gap → armpits, crotch), 3-D cross-section
   centroids (joint centres). The shoulder is the armpit point projected on the upper-arm axis (fitted from both
   outline edges), moved up the axis by an angle-dependent number of arm radii. That table was **calibrated by
   posing the production template's own body at 20–70°**: its known joints are recovered within
   **0.2–3.4 cm** (`shoulder_calibration.txt`; the first version was up to 68 cm off at 20°).
2. **Bind pose**: each template joint keeps its rotation plus a swing aiming it at its child, and takes the
   character's bone lengths. A bug found on the way — the root's children kept the template translation, so a
   1-unit-tall model had its pelvis inside the head — is fixed with a regression test that fails on the old code.
3. **Weights**: Blender bone heat on a 1 cm voxel proxy (one closed surface, so open shirts, hems and shoe collars
   stop causing seams), copied to every original vertex; heat influences from bones farther than 20% of the height
   are replaced; **arm weight fades with distance from the arm measured along the mesh** (full to 15% of height,
   zero at 30%), so a sash or shirt corner hanging beside an A-pose hand no longer follows the hand
   (`seis_bandana_fix.jpg`); smoothing over 1.3% of the height, whatever the triangle count.
4. **Clips**: rotations are kept exactly; translations are rescaled per joint to the character's bone lengths.
Fallbacks: characters whose arms the search cannot see (hands in pockets, arms under a poncho, a T-pose) get
**person-placed arm markers** (`markers/*.json`, placed from gridded front/side views), like Mixamo's marker step.

Deformation screen on Leo while choosing the weights (43 template clips; lower flagged is better):
| Weights | Flagged of 43 |
|---|---:|
| the template's own body with its hand-made weights (reference) | 19 |
| fitted skeleton + nearest posed-template surface, 2 smoothing passes | 42 |
| same, 400 smoothing passes | 26 |
| bone heat on a voxel proxy, 2 passes | 18 |
| bone heat, resolution-aware smoothing | 9 |
| + arm weight faded by surface distance from the arm (**final**) | **5** (3 are static aim holds) |
Rows 2-4 were measured with `acceptance/weight_lab.py`, which reproduces the screen's per-part flags exactly, and
before the pelvis fix (Leo's pelvis was then about 3 cm off); rows 5-6 are the screen itself, after it.

## 4. Results — all characters
**36 of 36 characters rigged and animated (43 clips each), 36 of 36 Khronos "errors 0 warnings 0", every
triangle kept** (the only differences are the duplicate/degenerate faces listed in section 1). Deformation screen:
**1,170 of 1,548 clip checks pass**; 24 of the 36 characters pass 37-40 of 43, and **14 pass 40 of 43 — on those
every clip that moves passes**; the only flags are the three static aim holds (section 6). Full data: `results_36_characters.json`; pictures:
`gallery_*.jpg` (rest, T-pose, punch, walk for every character), `skeletons_36_characters.png`.

| Character | Id | Source tris | Rigged tris | Clips | Khronos | Screen pass/43 | Notes |
|---|---|---:|---:|---:|---|---:|---|
| White Tee Male Jeans (low poly) | 00ede9e9 | 13,626 | 13,626 | 43 | errors 0 warnings 0 | 13 |  |
| Blue Outfit Male | 0a646a6c | 234,904 | 234,904 | 43 | errors 0 warnings 0 | 39 |  |
| Female Floral Blouse | 0e946acf | 707,820 | 707,820 | 43 | errors 0 warnings 0 | 40 |  |
| Leather Jacket Female (low poly) | 0f91004e | 15,669 | 15,668 | 43 | errors 0 warnings 0 | 39 |  |
| Brown Tracksuit Wicks | 10a2a406 | 1,272,992 | 1,272,992 | 43 | errors 0 warnings 0 | 40 |  |
| Dreadlock Male Jeans (low poly) | 1443b1db | 13,712 | 13,710 | 43 | errors 0 warnings 0 | 40 |  |
| PR Baseball Blue Male | 1e197bb8 | 682,744 | 682,744 | 43 | errors 0 warnings 0 | 40 |  |
| Dragon Suit Male (low poly) | 2852fefd | 14,688 | 14,688 | 43 | errors 0 warnings 0 | 40 |  |
| White Tee Grey Sweats | 2a1240f5 | 322,004 | 322,004 | 43 | errors 0 warnings 0 | 40 |  |
| Boricua Jeans Male | 35ef6652 | 322,872 | 322,872 | 43 | errors 0 warnings 0 | 40 |  |
| Boricua flag shirt, cargo shorts, Jordans (SEIS 158c8f) | 4349400e | 707,006 | 707,006 | 43 | errors 0 warnings 0 | 40 |  |
| Black Tee Cargo Boots Male (low poly) | 434d8f07 | 13,518 | 13,518 | 43 | errors 0 warnings 0 | 40 |  |
| Red Shirt Hat Male | 437b28fe | 551,790 | 551,790 | 43 | errors 0 warnings 0 | 40 |  |
| Floral shirt male (DOS d910e4) | 4689a989 | 429,380 | 429,380 | 43 | errors 0 warnings 0 | 28 |  |
| Shirtless Tattoo Wicks | 46b155c3 | 850,420 | 850,420 | 43 | errors 0 warnings 0 | 40 |  |
| Chef NPC | 4ef0512c | 936,228 | 936,228 | 43 | errors 0 warnings 0 | 33 |  |
| Boricua Male Dancer | 4fe38d21 | 499,938 | 499,938 | 43 | errors 0 warnings 0 | 40 |  |
| Spiked Hair Male Cargo (low poly) | 51142062 | 14,206 | 14,206 | 43 | errors 0 warnings 0 | 23 |  |
| Wicks Chains Male | 563ec8ab | 622,618 | 622,618 | 43 | errors 0 warnings 0 | 38 |  |
| Boricua Sofia | 6d900c15 | 772,966 | 772,966 | 43 | errors 0 warnings 0 | 37 |  |
| Female, Meshy_UN 4a28d8 | 739516bc | 904,614 | 904,614 | 43 | errors 0 warnings 0 | 28 | legs_joined_above_knee_(skirt_or_dress), leg_line_from_feet_l, leg_line_from_feet_r |
| Dreadlock Male Black Tee (low poly) | 7a6a2903 | 14,869 | 14,868 | 43 | errors 0 warnings 0 | 40 |  |
| Leo Brown Shirt | 810b5b0e | 948,240 | 948,240 | 43 | errors 0 warnings 0 | 31 |  |
| Leo Plaid Cargo | 82d42b1e | 404,630 | 404,630 | 43 | errors 0 warnings 0 | 38 |  |
| Crop Tank Cargo Female (low poly) | 85985cd4 | 13,534 | 13,534 | 43 | errors 0 warnings 0 | 39 |  |
| Female Bandeau Flares | 863e5b59 | 628,756 | 628,756 | 43 | errors 0 warnings 0 | 33 | legs_joined_above_knee_(skirt_or_dress), leg_line_from_feet_l, leg_line_from_feet_r |
| Patterned Poncho Male (low poly) | 8abe461a | 13,834 | 13,834 | 43 | errors 0 warnings 0 | 2 | arm markers |
| Teal Jacket Female (low poly) | 906200e5 | 13,093 | 13,093 | 43 | errors 0 warnings 0 | 0 | arm markers; LIMITED: hands fused into jacket pockets: every clip stretches the jacket front; re-generate in A-pose |
| Elderly Man Guayabera | 909f751f | 325,154 | 325,154 | 43 | errors 0 warnings 0 | 38 |  |
| Female, Meshy_UN 762cb3 | 97741a11 | 889,004 | 889,004 | 43 | errors 0 warnings 0 | 24 | legs_joined_above_knee_(skirt_or_dress) |
| ps2 gta wick locs character | 9acb89cd | 983,826 | 983,826 | 43 | errors 0 warnings 0 | 39 |  |
| Teal Shirt Male (low poly) | cffb1a87 | 15,010 | 15,010 | 43 | errors 0 warnings 0 | 1 | arm markers; LIMITED: hand fused into trouser pocket: every clip stretches the pocket area; re-generate in A-pose |
| Female Beige Mini Dress | d1994f43 | 765,276 | 765,276 | 43 | errors 0 warnings 0 | 37 |  |
| Elderly Female | e5a9ce0d | 424,786 | 424,786 | 43 | errors 0 warnings 0 | 40 |  |
| Spiky-dread male, untextured 3MF print model (T-pose) | mf_5e87c5 | 725,364 | 725,354 | 43 | errors 0 warnings 0 | 13 | arm markers |
| Long-dread male, untextured 3MF print model | mf_9b7c07 | 1,174,188 | 1,174,182 | 43 | errors 0 warnings 0 | 37 |  |

Why some scores are lower (flag maps were drawn for each):
- **Hands fused into pockets** (`cffb1a87`, `906200e5`) and the **poncho** (`8abe461a`): see section 6.
- **Cloth that hangs between or beside the legs** — skirts, flares, bell sleeves (`97741a11`, `739516bc`,
  `863e5b59`): the cloth stretches with the legs and arms; there is no cloth simulation.
- **T-pose bind** (`mf_5e87c5`): every clip lowers the arms about 80 degrees; the flags ring the shoulder seam.
- **Deepest motions just over the limit** (p99 2.01-2.41 in death, kneel, jump, roll, swim, sword): the Chef
  (`4ef0512c`, long apron), Leo Brown Shirt (`810b5b0e`).
- **Fine geometry**: the Floral shirt (`4689a989`) has its print baked into tiny sliver triangles that stretch under
  any bend; low-poly hands and shoes (`00ede9e9`, `51142062`) have long triangles across the finger and toe joints.

## 5. Leo
The perfected Leo (`82d42b1e`, 404,630 triangles, all kept) is rigged with the template's 43 clips
(screen 38/43: the 3 static aim holds, plus Roll 2.03 and Sword_Attack 2.04, just over the 2.0 limit) and then
given **25 more clips** with `acceptance/append_pose_clips.py`: the five V9.2.6 fight-lab styles (Leo is
fighter B), the 15 Mixamo retargets and the 5 sport clips. The pose data were authored on the same UAL65 skeleton
(identical joint names and rest rotations), so rotations carry over exactly and translations are rescaled.
- `LEO_PLAID_CARGO_UAL65_68CLIPS.glb`: **Khronos errors 0 warnings 0; screen 58/68**. Every fight style and
  every sport clip passes; the flags are the 3 static aim holds and 7 clips just over the limit (p99 2.02-2.40:
  Roll, Sword_Attack and five Mixamo clips — Body Block, Drop Kick, Flying Knee Punch Combo, Golf Pre Putt, Jump).
- **Godot 4.4.1** (runtime import, 60 fps): all 68 clips play; joint positions match Blender within
  **2.8 µm** at keys shared by every track and 2.1 mm between keys (slerp vs linear), as in V9.2.10.
- Kicks (`leo_kicks.jpg`, each at the frame where the kicking foot is highest): taekwondo, karate, Muay Thai,
  soccer and the Mixamo drop kick — the shoes stay rigid, ankles and knees bend cleanly inside the cargo pants.
- Not re-measured: the fight-lab gates (F1-F4: interpenetration, strike reach, foot slide, floor) were passed with
  the V9.2.6 Leo's body. The new Leo has different proportions, so the exchanges need the fight lab re-run with him
  and PR Flag before those clips can claim Tier 1.
- Leo Brown Shirt (`810b5b0e`) is rigged too (screen 31/43, flags just over the limit in crouch/jump/roll/sword).

## 6. Open items and limits
- **Static aim poses**: `Pistol_Aim_Down/Neutral/Up` are flagged on every character only for "no detected
  motion" (they are holds; their stretch and compression are well inside the limits; the template is flagged
  on them too). This is the pending static-clip policy decision for Steven and Codex.
- **Hands fused into pockets** (Teal Shirt Male `cffb1a87`, Teal Jacket Female `906200e5`): rigged with arm
  markers, but every clip moves the hands more than 6% of the height away from the pockets, so the pocket
  area stretches. Re-generate these two in an A-pose for clean animation.
- **Poncho** (`8abe461a`): animates well visually; the poncho cloth stretches with the arms (no cloth simulation).
- **Low-poly White Tee Male** (`00ede9e9`): flags concentrate on the fingers — the low-poly hand's long
  triangles stretch when fingers curl.
- No triangles were reduced (Steven's instruction); the 1,200–2,400 role budget does not apply to these models.
- Wrist "flick" pendulum physics and the MAREA renames are queued for later, as Steven said.

## Reproduce (from `edon_studio/`)
```
blender -b --factory-startup --python acceptance/blender_to_static_glb.py -- STATIC.glb SOURCE.fbx
python3 -I acceptance/rig_batch.py TEMPLATE.glb STATIC_DIR OUT_DIR QA_DIR --jobs 2 --markers-dir MARKERS_DIR
python3 -I acceptance/append_pose_clips.py LEO_UAL65.glb OUT.glb Fight_Boxing_B=pose_B.npz ...
./run_edon.sh test -q
```
