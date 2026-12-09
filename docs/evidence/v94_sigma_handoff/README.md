# V9.4 — Sigma's handoff: full salsa corpus and ENMD, pose holds in the screen, milestones 1-6

Steven relayed Sigma's (Intelligence Council) handoff: retrain ENMD on the complete 37-clip salsa corpus with a
performer-group holdout (gate G2 must beat v4's 151.14 mm; do not lower it), then six milestones. Everything below
was measured in this session; files and hashes are named. Rigged GLBs and checkpoints are not committed.

## 1. Measured vs claimed (Sigma's handoff and the files it points at)
| Claim | Measured here | Status |
|---|---|---|
| Salsa corpus MD5 `d7a6f698…` | `d7a6f698be21a3cb14def166be4157c2`; zip manifest (sha256) checks out | VERIFIED |
| 80 animations: 43 template + 37 `Salsa_*` clips, 6,686 salsa frames | 80 = 43 + 37; 6,686 frames; 0 non-finite values; 13 source videos | VERIFIED |
| Both missing holdouts present (4Yl8rDUqW0Y_P3, jpIJMKjxkQ0_P2) | present | VERIFIED |
| Godot 37/37 PASS (Godot 4.3) | Godot 4.4.1: all 80 clips play; Blender comparison passes, worst 3.63 µm at shared keys, 3.02 mm between keys (`salsa_corpus_godot_compare.json`) | VERIFIED |
| v4 teacher's held-out FK RMS 151.14 mm | reproduced exactly with the new absolute evaluator (`enmd_evaluator_reproduces_v4.json`) | VERIFIED |
| Teacher builder docstring: "teachers built from the 33 train clips" | its own output (and v4's teacher file): 24 clips included, 20 trained on, 4 held out | CONTRADICTED (docstring) |
| Leo kick regression 38 → 36/43; no-hinge 39, no-knee 36 | as measured on the first V9.3 build | VERIFIED |
| Hypothesis: the 4.5% knee blend fights deep kick flexion | no-knee changed nothing (36 → 36); the 2.5% **ankle** blend was the cause (no ankle: 43/47 with the kicks). Fixed in dc332d7 (V9.3) | CONTRADICTED |
| Static aim holds are zero-varying-channel clips (Codex: 3 in PR Flag) | template: `Pistol_Aim_Down/Neutral/Up` and `A_TPose` have 195 channels, 2 keys each, 0 varying | VERIFIED |
| "Arm/rib glitch root cause: coarse finger triangles" | two separate issues: the arm/rib merging (poncho man) was failed bone-heat solves falling back to template weights; coarse finger triangles stretched low-poly hands (now rigid) | CONTRADICTED |
| PR Flag finger baseline 6/40 | Codex's V9.3 PR Flag: 6 of 40 finger joints carry weight | VERIFIED |
| PACK_08_1 Boricua Male Dancer missing (27/28), roster `0c78a97f…` | present here: the GLB's sha256 equals the roster's `0c78a97fb68fbef4…c282889989`; zip `d6e5346c…` (57,620,345 bytes) | RESOLVED, no rebuild needed |
| "Boundary-locked repair verified 25 → 42/68" | the record (V9.2.10 README): 42/68 was Codex's V9.2.7 Leo (25 clips passed in all three versions); the boundary-locked leg repair took V9.2.9 Leo 44 → 54/68, 0 regressions, seams 0 mm | CONTRADICTED (misquoted) |
| 17.73 mm unconstrained candidate rejected | not found in this repo's evidence | UNVERIFIED |
| V9.1.5 asset screens 2/62; Hunyuan 167k → 4,300 tris, face survival 0.32 | no files here | UNVERIFIED |

## 2. ENMD on the full corpus (gate G2)
- **v4 already used this corpus.** Sigma's original builder (`probes/build_mocap_teacher_v2.py`, recovery package)
  run on the 37-clip file reproduces v4's teacher: every numeric array within 5.8e-11, metadata identical apart
  from the source path.
- **Its holdout leaks by video.** 3 of the 4 held-out clips (CQalua51A8M_P2, 4Yl8rDUqW0Y_P3, sZdtybCPGqo_P2) share a
  source video with training clips, and Sigma's README says clip IDs are tracks, not people.
- **Pre-registered before training** (`PREREGISTRATION_ENMD_V94.md`, commit 7982a2a, amended in f7488e4 before any
  training, when the first split failed the builder's own sanity check): split H1 holds out every included clip
  of videos jpIJMKjxkQ0 and CQalua51A8M (3 clips) and trains on 19 clips from the other videos.
  Candidates: R = v4's recipe from scratch; E2 = the V9.2.5 warm-start recipe. Two seeds each (`enmd_runs.json`).
- **Charts.** ENMD outputs rotations relative to its teacher's reference rotations, for every action, and H1's
  differ from v2's by up to 0.059 per quaternion component. Scoring v4 inside the H1 suite would misread all of its
  poses (a fake win for the candidates). `neural/tools/enmd_heldout_abs.py` compares in absolute joint positions,
  each model in its own training chart; it reproduces v4's 151.14 mm on the old split.

| Held-out FK RMS vs the H1 held-out cycle (3 clips, 2 unseen videos) | mm |
|---|---:|
| v4 (its teacher contained CQalua51A8M_P1, one of the 3) | **152.71** |
| R, seeds 876001 / 924001 | 156.85 / 156.56 |
| E2, seeds 876001 / 924001 | 157.31 / 156.77 |
| floor: the H1 training cycle vs the held-out cycle | 156.33 |

| Gate (`enmd_gates_v94.json`) | R 876001 | R 924001 | E2 876001 | E2 924001 |
|---|---|---|---|---|
| G2v held-out below v4 | fail | fail | fail | fail |
| G3 stress battery 22,207/22,207 | pass | pass | pass | pass |
| G4 penetration within v4 + 1 mm | fail (17.1 vs 15.8) | pass | pass | pass |
| G5s mean synthetic-action FK below v4 (27.45 mm) | pass (27.35) | fail (27.58) | pass (9.12) | pass (9.15) |
| G6s no synthetic action > 5% worse | fail | fail | pass | pass |
| G7 foot speed error ≤ v4 (0.658) | pass | fail | pass (0.093) | pass (0.082) |
| G8 jerk ≤ 1.10 x v4 (395) | fail (899) | fail (795) | fail (883) | fail (948) |

**Nothing is promoted; `enmd_v4.npz` stays the default.** The candidates sit within 0.2-1.0 mm of the honest floor
(as close as their training data allows); v4 sits 3.6 mm below it because it trained on one of the held-out clips.
The leave-one-video-out check (`enmd_leave_one_video_out.json`) could build only 2 of 11 folds: Sigma's builder
fails its own sanity checks when a single-clip video is held out (no foot frames in any bin) or when training
gains certain clips (foot rotation winds). Both folds that built show the same leak: on CQalua51A8M v4 is 143.47
mm against an honest floor of 170.21 mm; on 5sF5Sv_ueds 195.61 against 197.19. G8 fails because the H1 salsa
teacher is itself 6.5x jerkier than v2's (6,390 vs 989 rad/s³): one clean tier-B clip fewer leaves a rougher mean
cycle. The V9.2.6 conclusion holds with a proper split: held-out salsa error is dancer-to-dancer variation that one
mean cycle cannot reduce. Real progress needs style or performer conditioning in the network, and a builder that
survives single-clip holdouts (so leave-one-video-out can run on every video).

## 3. Pose holds in the screen (milestone 2)
`acceptance/pose_holds.json` is a reviewed allowlist: the template's `A_TPose` and three `Pistol_Aim` holds, each
measured at 195 channels with 0 varying, with the template's sha256. `acceptance/screen_multipart.py` passes a listed
clip to the auditor as a static pose only if every channel is constant in the file being screened. The auditor then
flags it if the body moves, instead of flagging it for not moving; stretch and compression checks still apply.
No motion is synthesized. `--no-pose-holds` reproduces the old behaviour. Tests: `tests/test_pose_holds_v94.py`.

Rescreen of the 38 final rigs and Leo's 68-clip file (`screen_with_pose_holds.json`): all four holds verified constant
in all 39 files. **1,559 of 1,634** clip checks pass (1,451 without holds); **25 characters at 43 of 43**; Leo
**63 of 68**. Holds still fail where they stretch: the poncho man's aim holds (2.29x, 3.13x) stay flagged.

## 4. Leo's kicks (milestone 1)
Fixed in V9.3 (dc332d7): every fight-style kick and the soccer kick pass; Leo 39/43, 68-clip file 63/68 with holds.
Per-clip-class hinge profiles are not possible on one skinned mesh: glTF and Godot skin a mesh with one weight set
for every clip, so kick-only weights would need a second mesh swapped per animation.
Boundary-locked weight repair on Leo's remaining moving-clip flags (Roll, Mixamo Drop_Kick 2.12, Flying_Knee_Punch_Combo 2.26, Golf_Pre_Putt 2.07, Jump 2.07): 71,299 seam-duplicate vertices locked, weights smoothed only within one ring of the 48,252 failing vertices, 8 settings (`leo_boundary_locked_repair_search.json`). None cleared a clip; the total exceedance rose with every setting (0.599 to 0.600-0.660), so nothing was applied. Smoothing spreads this hip and shoulder stretch without reducing it; these five clips are the most extreme poses Leo plays.

## 5. Hands and fingers (milestone 3, `hands_fingers.json`)
Finger joints carrying weight: high-resolution rigs 11-28 of 40 (most 20-24; the five leaf joints per hand normally
carry none), low-poly rigs 0 of 40 (rigid mittens by design), Codex's PR Flag 6 of 40. On the 10 high-resolution
characters below full marks, the hands hold 0.2-9.4% of the screen's over-limit edges (most about 1-5%): the
remaining flags are shoulders and hips in extreme clips, not fingers, so finger weight sharpening was not applied.
Grips (dominoes, cards, guns) will need finger-curl keys.

## 6. Milestones 4-6
- **PACK_08_1:** present and byte-identical to the roster (section 1). The original zip was sent to Steven to relay.
- **Template-clip transfer strain:** the fitted rig is this fix for full-resolution bodies (rest pose aligned to the
  character, template bone axes kept, bone-heat weights with continuity): 25 of 38 at 43/43. Two findings for the
  next step: the production template has **no twist bones**, so helper-bone weighting is not available on it; and
  the code's `UAL65_BONES` (packager) is a different 65-name set from the production template: 52 shared, 13 differ
  (code: `eye_l/r`, `head`, `jaw`, `neck_02`, 8 `twist_*`; template: `Head`, `ball_leaf_l/r`, 10 finger leaf joints).
  The rigs follow the template, which is what the clips target; checks that compare names with `UAL65_BONES` would
  report false mismatches. Reconciling the two lists is Steven's or Codex's call.
- **Tablet profiling:** still blocked (no device here); no FPS is claimed.

## 7. Boriken
`docs/boriken/ANIMATION_AND_CHARACTER_NEEDS.md`: the GDD's characters and actions mapped against the current rigs and
clips, with the gaps (bench/squat, fence slam and paired melee, car entry/exit, cover, climbing out of water,
dominoes, karaoke, carry, boats, surfing) and casting suggestions for Steven.

## Reproduce
```
python3 -I neural/tools/build_teacher_split.py TREE GLB clips_results.json OUT.npz OUT.json --videos jpIJMKjxkQ0 CQalua51A8M \
    --exclude Salsa_4Yl8rDUqW0Y_P3 Salsa_sZdtybCPGqo_P2
python3 -I neural/tools/train_enmd.py --suite SUITE_WITH_H1_TEACHER --out runs/R_s876001 --seed 876001 \
    --rows-per-action 700 --salsa-rows 2700 --epochs 100 --lr 0.002
python3 -I neural/tools/enmd_heldout_abs.py SUITE H1_TEACHER.npz OUT.json v4=enmd_v4.npz@V2_TEACHER.npz R=ckpt.npz@H1_TEACHER.npz
python3 -I neural/tools/salsa_lovo.py TREE GLB clips_results.json SUITE enmd_v4.npz V2_TEACHER.npz WORK OUT.json
python3 -I edon_studio/acceptance/screen_multipart.py QA_DIR FILE.glb OUT.json --samples 17 --reference-joint pelvis
```
