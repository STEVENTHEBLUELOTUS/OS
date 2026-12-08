# EDON V9.2.6 — pre-registration (written 2026-12-08, before any run below)

## 1. Held-out salsa check under three policies (Steven: "do all 3")
- (a) strict: held-out-performer salsa FK RMS <= v4's 0.1511410778 m (G2 unchanged).
- (b) floor: held-out FK RMS <= 0.15200539398 m, the train-vs-held-out teacher gap.
- (c) per-performer: each of the 4 held-out performers scored separately. BLOCKED until the
  retargeted salsa clips, probes/build_mocap_teacher_v2.py and evidence/mocap_teacher_v2_build.json
  are supplied (none are in either package). The evaluator is built and tested now.
Every candidate is reported under each policy. Policy (b) = G1, G2b, G3..G8 of the V9.2.5 gates.

## 2. Deep ENMD training: runs D1 (seed 926001) and D2 (seed 926002)
Warm start from enmd_v4.npz; E2 loss (skate_mode=teacher_velocity, all ten actions); 2,000 rows
per action and 8,000 salsa rows; Adam, batch 256, 96 hidden units; learning rate cosine from 1e-3
to 1e-5 over exactly 50,000 optimizer steps.
Tests every 100 steps (500 points per run, on fixed sets): teacher Euler MSE (the V9.2 2,560-row
set), held-out FK, salsa fit, mean per-action FK, worst penetration, foot-velocity error.
Every 5,000 steps and at the end: full quality report, the 22,207-case stress battery, and gates
under (a) and (b).
Reported per run: best-validation checkpoint (existing selection rule) and the last step.
H1: test error keeps falling after 3,000 steps with diminishing returns.
H2: held-out FK stays within about 1.5 mm of v4 regardless of fit quality.
No automatic promotion. A policy-(b) pass is a recommendation for Steven.

## 3. Fight lab (procedural animation, labelled synthetic; not motion capture)
Fighters: A = PR Flag V9.2.4 (sha256 1db193e6...1258), B = Leo (UAL_65_Production_Template.glb,
sha256 04397c30...30c8), both on the canonical 65-joint skeleton, facing each other.
Choreography authored in Blender (keyframed IK targets for hands and feet, FK for pelvis/spine),
Wing Chun-inspired: guard stance, step-in chain punches, blocks, front kick, palm strike, reset.
Gates, sampled every frame at 30 fps:
- F1 body interpenetration depth <= 2 cm, except the designated striking limb at its hit frames
- F2 every designated strike comes within 3 cm of its target surface at its hit frame
- F3 planted-foot slide <= 2 cm over each planted interval
- F4 no foot more than 1 cm below the floor
- F5 centre of mass over the support polygon (reported only)
Export: the fight clip is appended to each character's GLB with existing bytes kept; a Blender
re-import must match the authored pose within 1e-4 m; Khronos must report 0 errors and 0 warnings;
the existing clips must still match the source file (cross-file check).

## 4. Animation certification ledger
Tier 1 (numeric): Blender acceptance passes for the file (imports, every sampled frame finite,
17 samples per clip) AND the V9.2 deformation screen (edon_v92_qa.py, thresholds unchanged:
stretch p99 <= 2.0, compression p01 >= 0.35, 17 samples, reference joint pelvis) gives
SCREEN_PASS for the clip AND the file has 0 Khronos errors.
Tier 2: human visual sign-off. Tier 3: engine/device playback. Counts toward the 4,000 target
are reported per tier; nothing is counted twice (clips are keyed by file SHA-256 + clip name).
