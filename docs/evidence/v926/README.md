# Edon V9.2.6 evidence (2026-12-08)

Everything below was measured in this session from files on disk; nothing here was typed in by hand.
Scope: ENMD deep training and the held-out salsa check three ways, the fight lab (five styles), the
15 uploaded Mixamo clips retargeted onto PR Flag and Leo, the sport lab (soccer, basketball, baseball),
final export validation, and the first certification ledger. Tooling: Blender 4.0.2 (Cycles CPU), Khronos glTF-Validator, Python 3.13, NumPy 2.5.

## 1. ENMD: 50,000-step deep training (`neural/`)
Pre-registered in `neural/PREREGISTRATION_V926.md` before training. Two seeds (926001, 926002), warm
start from `enmd_v4.npz`, cosine LR 1e-3 to 1e-5 over 50,000 steps (575 epochs). A test ran every 100 steps
(501 points per seed: `runs/D_*/curve.jsonl`, chart in `enmd_learning_curve.html`); the full gate set and
the 22,207-case stress battery ran every 5,000 steps (`runs/D_*/full_tests.json`). 1,843 s per seed on one
CPU core. Best checkpoints: `runs/D_s926001/enmd_v926_D_s926001_best.npz` (sha256 f7876398...51b80) and
`runs/D_s926002/enmd_v926_D_s926002_best.npz` (09ad1903...66681).

| metric (best checkpoint) | v4 | D seed 926001 | D seed 926002 |
|---|---|---|---|
| teacher Euler MSE | 0.000697 | 0.0000778 | 0.0000791 |
| mean action FK RMS | 2.66 cm | 0.58 cm | 0.58 cm |
| salsa fit FK RMS | 1.69 cm | 0.68 cm | 0.68 cm |
| max penetration | 1.58 cm | 0.20 cm | 0.30 cm |
| foot velocity error | 0.657 m/s | 0.078 m/s | 0.088 m/s |
| mean jerk | 394.9 | 377.8 | 376.9 |
| stress battery | 22207/22207 | 22207/22207 | 22207/22207 |
| held-out salsa FK RMS | 151.14 mm | 152.24 mm | 152.14 mm |

Every training metric improved. The held-out check did not:
- **(a) strict, held-out not above v4 (151.14 mm)**: both deep runs fail.
- **(b) held-out not above the teacher-gap floor (152.005 mm)**: both deep runs fail, by 0.13-0.23 mm.
  The V9.2.5 E2 candidates pass (b) at 151.79 and 151.63 mm.
- **(c) per performer** (preliminary: 9 of the 37 batch-2 clips recovered, 8 performers, 2 of the 4
  hold-outs). `salsa_per_clip/per_performer_scores_all.json`. The recomputed per-clip statistics match
  the original teacher build record for all 9 clips (`per_clip_comparison.json`).

| performer | hold-out | floor (cm) | v4 | E2 876001 | E2 924001 | D 926001 | D 926002 |
|---|---|---|---|---|---|---|---|
| 5sF5Sv_ueds P1 | no | 19.62 | 19.56 | 19.64 | 19.57 | 19.65 | 19.65 |
| 9N-cA759yZY P1 | no | 9.02 | 9.04 | 9.03 | 8.98 | 9.03 | 9.04 |
| CQalua51A8M P1 | no | 19.58 | 19.49 | 19.49 | 19.49 | 19.57 | 19.57 |
| CQalua51A8M P2 | yes | 13.98 | 13.87 | 14.00 | 13.92 | 14.04 | 14.04 |
| VgYjOYhuKGA P1 | no | 9.69 | 9.80 | 9.75 | 9.71 | 9.73 | 9.71 |
| sZdtybCPGqo P1 | no | 14.74 | 14.62 | 14.67 | 14.62 | 14.74 | 14.74 |
| sZdtybCPGqo P2 | yes | 13.41 | 13.24 | 13.31 | 13.30 | 13.44 | 13.44 |
| sZdtybCPGqo P4 | no | 14.81 | 14.70 | 14.75 | 14.73 | 14.82 | 14.82 |

"Floor" = distance from the mean salsa teacher to that dancer's own cycle. The deep runs fit the mean
teacher so closely (0.68 cm) that they sit within 0.6 mm of every dancer's floor. The 9-20 cm spread is
dancer-to-dancer variation that a single mean cycle cannot reduce. Held-out salsa (strict, floor or per
performer) measures that variation, not model quality. Reducing it needs style or performer
conditioning, which is not part of the current 17-input network.

**Nothing was promoted.** `enmd_v4.npz` stays the default (Codex asked the same). The `full_tests.json` files say
policy (c) is "BLOCKED" because they were written during training, before the clips arrived. Section (c)
above was computed afterwards with `experiments/v926/enmd_per_performer.py`.

Source changes for the V9.2.3 suite: `neural/patches/v926_neural.patch`. It is cumulative and contains the V9.2.5
fixes. It applies with `patch -p2` to an untouched suite, and its 14 tests pass on that copy:
trainer `max_steps`, `lr_min` (cosine), `step_callback`, plus the per-performer evaluator and tests.
New tools: `neural/tools/train_enmd_deep.py`, `learning_curve_html.py`, `salsa_per_clip.py`, `run_qa.py`;
`enmd_gates.py` gains policies a/b/c.

## 2. Fight lab: five styles (`fight/<style>/`)
PR Flag V9.2.4 (A, sha256 1db193e6...) against Leo (B, `LEO_V926_ROOTED.glb`, 03196e32...), 180 frames at
30 fps. The choreography is **synthetic**: keyframed IK targets, with hits raycast onto the opponent's
deformed mesh and refined in a closed loop. It is not motion capture. Gates were pre-registered in
`neural/PREREGISTRATION_V926.md` section 3.

| style | F1 overlap (<= 2 cm) | F2 worst strike gap (<= 3 cm) | F3 foot slide (<= 2 cm) | F4 floor (<= 1 cm) | F5 COM over support | events | all gates |
|---|---|---|---|---|---|---|---|
| Wing Chun | 1.18 cm | 0.81 cm | 1.58 cm | 0.30 cm | 0.86 | 3 hits, 3 blocks | pass |
| Boxing | 1.28 cm | 1.13 cm | 1.05 cm | 0.33 cm | 0.96 | 3 hits, 2 blocks, 1 slip (7.1 cm clear) | pass |
| Muay Thai | 1.14 cm | 0.21 cm | 0.94 cm | 0.36 cm | 0.75 | 5 hits (kick, knee, elbow), 1 clinch | pass |
| Karate | 1.28 cm | 0.02 cm | 0.89 cm | 0.43 cm | 0.93 | 2 hits, 2 blocks | pass |
| Kickboxing / Taekwondo | 1.28 cm | 0.41 cm | 1.06 cm | 0.44 cm | 0.86 | 3 hits, 1 block | pass |

**Disclosed change to F1.** The gate excludes "the designated striking limb at its hit frames". The lab
originally excluded only thigh + calf for a knee strike and upper + lower arm for an elbow. On 2026-12-08
it changed to the whole striking limb (adding the foot or the hand), which is what the pre-registered wording
says. This change came after Muay Thai failed. With the narrower set, Muay Thai's F1 is **3.84 cm at frame 90**:
PR Flag's tucked right foot meets Leo's lead thigh during the clinch knee. Every report now carries both
numbers (`F1_diag_narrow_exclusion_max_m`). The other four styles have no knee or elbow strikes, so their
values do not change.

## 3. Mixamo clips retargeted (`mixamo/`)
The 15 uploaded FBX clips (60 fps, 5,359 frames in total) were mapped onto the canonical 65 joints (64 mapped;
`root` has no Mixamo source). Rest directions are matched per bone, hip translation is scaled by hip height
(PR Flag 0.909, Leo 0.879), and facing is taken from the hip axis (PR Flag 1.9 degrees, Leo 0). The FBX files
themselves are not committed, for size and redistribution reasons.

## 4. Final export validation (`final/`)
`PR_FLAG_V926.glb` (sha256 b6f70c03fba2...) = V9.2.4 (19 clips) + 5 fight clips (A side) + 15 Mixamo + 5 sport = 44 clips.
`LEO_V926.glb` (sha256 270a9da22cd8...) = Leo (43 clips) + 5 fight clips (B side) + 15 Mixamo + 5 sport = 68 clips.
Existing bytes are kept; each clip is appended (`fight_lab/export_clips.py`).

| check | PR Flag | Leo |
|---|---|---|
| Khronos validator | 0 errors, 0 warnings | 0 errors, 0 warnings |
| Blender acceptance (17 samples per clip) | pass, 44 clips, 0 NaN | pass, 68 clips, 0 NaN |
| cross-file: rest pose + existing clips unchanged | rest + 19/19 clips, max 0.0 m | rest + 43/43 clips, max 0.0 m |
| round trip, authored vs re-imported (<= 1e-4 m) | 25/25 | 25/25 |
| V9.2 deformation screen, all clips | 42/44 pass | 25/68 pass |
| ... of which new clips | 24/25 (Mixamo_Drop_Kick: compression 0.328) | 1/25 (the dribble) |
| props GLBs (10, one per sport clip and character) | Khronos 0/0 | Khronos 0/0 |

Round-trip worst case over all 50: 1.0e-5 m (`roundtrip_summary.json`).

**Leo and the deformation screen.** Leo's own template clips already fail the screen 19 of 43 times, all on
mesh part `LeoV16#2`, including `Punch_Jab` (stretch 2.18) and `Punch_Cross` (2.27). The new clips fail on the same part
(stretch 2.2-3.7), and the soccer kick and the pitch also fail on the leg part `LeoV16#4`. Leo's skeleton rests in a T-pose:
the upper-arm rest swing to Mixamo is 0.98 degrees, against 52.5 for PR Flag. `Mixamo_Start_Walking` already stretches 2.99
on frame 0, a plain arms-down pose. The likely cause is that part #2's skin weights don't hold up when the arms come
down from a T-pose bind. That needs weight work on the asset, or an arm-angle limit in the retarget. Clips in that state
are not certified (section 7).

`Backflip_Jump` (an original V9.2.4 clip) was already flagged before this release (compression 0.314).

## 5. Bugs found and fixed test-first
- Blender keeps a previous action's pose on joints the next clip doesn't animate, which
  contaminated multi-clip comparisons by up to 0.5 m. `blender_crossfile.py` and the round trip now
  reset the pose (`tests/test_blender_clip_isolation_v926.py`).
- Round-trip clip lookup used a prefix match: `Mixamo_Goalkeeper_Catch` resolved to
  `Mixamo_Goalkeeper_Catch_1`, reporting a 0.767 m error. Fixed (`tests/test_roundtrip_action_pick_v926.py`).
- The V9.2 deformation screen handles one skinned mesh. `acceptance/screen_multipart.py` splits
  multi-part characters and merges the verdicts. Whole-character flags apply only if every part raises them
  (`tests/test_split_parts_v926.py`).
- `edon_gltf_fix.append_animation` validates its inputs and keeps the existing bytes (`tests/test_gltf_animation_v926.py`).

## 6. Sport lab (`sport/`)
Pre-registered in `sport/PREREGISTRATION_SPORT_V926.md` (sha256 f38936b9...a1120) before any sport clip existed.
There are five synthetic clips per character (soccer kick, basketball dribble, free throw, baseball pitch, baseball
swing) with props on analytic tracks: projectile flight, floor bounces, no drag or spin. **5 of 10 pass every lab
gate:** the kick and dribble on both characters, and the free throw on PR Flag. The baseball clips fail hand-contact
gates, because the fingers cannot curl (PR Flag's finger joints carry no skin weights) and the wrist is not keyed.
Full table, limits and the four disclosed post-result changes: `sport/README.md`.

## 7. Certification ledger (`ledger/`)
Tier 1 as pre-registered (`neural/PREREGISTRATION_V926.md` section 4): Blender acceptance and 0 Khronos errors for
the file, and V9.2 `SCREEN_PASS` for the clip. Lab clips (fight, sport) also need their lab gates and the round
trip; Mixamo retargets also need the round trip. Clips are keyed by file SHA-256 + clip name
(`edon_studio/acceptance/cert_ledger.py`, tests in `tests/test_cert_ledger_v926.py`).

| file | clips | Tier 1 | inherited | fight | Mixamo | sport |
|---|---|---|---|---|---|---|
| PR_FLAG_V926.glb | 44 | **40** | 18/19 | 5/5 | 14/15 | 3/5 |
| LEO_V926.glb | 68 | **25** | 24/43 | 0/5 | 0/15 | 1/5 |
| total | 112 | **65** | 42/62 | 5/10 | 14/30 | 4/10 |

**65 clips are Tier 1: 1.62 % of the 4,000 target.** Tier 2 (human visual sign-off) and Tier 3 (engine or
device playback) are 0: not done yet. Every Leo failure outside the sport gates is the deformation screen
on his mesh parts (section 4). The per-clip reasons are in `ledger/ledger_v926.csv`.

## 8. Still open
- The final batch-2 salsa GLB (37 clips, MD5 beginning d7a6f698) is still missing. Policy (c) stays
  preliminary until it is found.
- The Ip-Man_Sensei corpus is still not supplied.
- Leo part `LeoV16#2` skin weights (section 4).
- Muay Thai's narrow-exclusion F1 value (3.84 cm, section 2).
- Fight lab IK poles are fixed in root space (fixed in the sport lab). The fighters move at most about 0.4 m,
  so the poles stay in front and all five fight clips pass the screen on PR Flag. Long travel would need the
  sport lab's fix.
- Baseball pitch and swing need wrist rotation keys and finger curl on a rig whose fingers carry weights.
