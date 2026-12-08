# V9.2.5 neural training — Ezra / Claude Code, 2026-12-08

Source: `EDON_NEURAL_TRAINING_HANDOFF_FOR_EZRA.zip` (sha256 `0061e6b2…9b50`), all 465 entries of
its MANIFEST.sha256 verified, no unlisted files. Work ran on a CPU container: Python 3.13.18,
NumPy 2.5.3, Blender 4.0.2. The original package was kept read-only; training ran in copies.
`SCRATCH` in logs stands for the session scratch directory.

## What is actually trained
| System | State found | Done here |
| --- | --- | --- |
| ENMD v4 (17-96-66 NumPy MLP) | trained, default | reproduced from scratch; two new loss experiments |
| ENMD v1-v3 | retained; 13/14 inputs, 39/66 outputs | cannot run with the v4 code (documented in motion_brain.py) |
| ENMD V9.2 candidate | unpromoted | metrics reproduced exactly |
| ENCD v8.7.2 / V9.2 (PyTorch) | proxy models | assessed; not retrained (see below) |
| UAL neural autorigger | no checkpoint | joint contract verified; blocked on data |
| Almanac NeuralMind | no checkpoint, no task | evolve() bug found and fixed |
| Ip-Man_Sensei | no corpus, no checkpoint | blocked: inputs listed below |

## ENMD
**Baseline reproduction.** The V9.2 metrics for `enmd_v4.npz` and the V9.2 candidate reproduce to
every printed digit (teacher Euler MSE 0.0006974422722123563 / 0.0006658343481831253; held-out
0.15114107777859617 / 0.1514751484901779). Retraining v4 from scratch with its recorded settings
matches its best validation MSE to 1.4e-7 relative (weights within 1.7e-6; float32 rounding):
`enmd_v4_reproduction.json`.

**Defects found in v4 (measured, `enmd_quality_baselines.json`).** The skate term covered only
walk/run/sprint/salsa and pushed planted feet toward zero speed. So feet slid during idle, talk,
wave and interact (0.14-0.26 m/s vs teacher 0.00-0.02), and in-place walk/run/salsa feet moved
far slower than the teacher's (walk 0.41 vs 1.31 m/s; salsa 0.16 vs 0.83). Walk feet went up to
1.58 cm below the ground band. v4 also stopped training while still improving (best epoch = last).

**Experiments** (pre-registered in `PREREGISTRATION_ENMD_V925.md`, sha256 `b11b9461…be43`,
unchanged since before training). Both warm-start from v4, lr 0.001, 100 epochs, two seeds:
- E1: same loss, longer training.
- E2: skate term for all ten actions, measured against the teacher's own planted-foot velocity
  (`skate_mode='teacher_velocity'`; legacy mode is byte-identical to the original trainer).

| Checkpoint | Teacher Euler MSE | Held-out salsa FK (m) | Salsa fit (m) | Mean action FK (m) | Worst penetration (m) | Foot-velocity error (m/s) | Jerk | Stress | Failed gates |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| v4 (default) | 0.000697 | 0.15114 | 0.0169 | 0.0266 | 0.0158 | 0.657 | 394.9 | 22207/22207 | baseline |
| V9.2 candidate | 0.000666 | 0.15148 | 0.0166 | 0.0255 | 0.0163 | 0.647 | 394.6 | 22207/22207 | G2 |
| E1 seed 876001 | 0.000446 | 0.15068 | 0.0131 | 0.0240 | 0.0103 | 0.659 | 394.4 | 22207/22207 | G7 |
| E1 seed 924001 | 0.000465 | 0.15242 | 0.0127 | 0.0250 | 0.0136 | 0.673 | 400.5 | 22207/22207 | G2, G6, G7 |
| E2 seed 876001 | 0.000269 | 0.15179 | 0.0118 | 0.0095 | 0.0023 | 0.058 | 391.8 | 22207/22207 | G2 |
| E2 seed 924001 | 0.000262 | 0.15163 | 0.0116 | 0.0091 | 0.0017 | 0.050 | 388.4 | 22207/22207 | G2 |

Per-action detail for E2 (seed 876001): planted-foot speed idle 0.048, talk 0.033, wave 0.061,
interact 0.054 m/s (v4 0.139-0.262); walk 1.216 vs teacher 1.307 (v4 0.411); salsa 0.845 vs teacher
0.834 (v4 0.155). Every action's FK error improved by at least 27 %; walk 4.95 -> 1.05 cm,
run 5.14 -> 1.01 cm, sprint 5.99 -> 1.36 cm. E2 checkpoints keep the v4 shape and load in the
unchanged runtime.

**Decision under the pre-registered rules.** E2 fails G2 on both seeds (by 0.49 and 0.65 mm), so
it is **not recommended**; `enmd_v4.npz` stays the default. E2, E1 and the reproduction are kept in
`checkpoints/` with their reports. Nothing was promoted automatically.

**Why G2 needs Steven's decision.** G2 compares salsa against the mean cycle of 4 held-out
performers. The training teacher itself is 0.15201 m from that held-out mean, so a model that
reproduced its training data perfectly would score 0.15201 and fail G2 (v4 scores 0.15114). Across
the six checkpoints G2 ranges 150.7-152.4 mm with no relation to fit quality, and changing only
the seed flipped E1's G2 verdict. Both E2 runs stay below the 0.15201 floor. The raw per-clip
salsa motion is not in either package, so a per-performer evaluation cannot be built here. Options
for the next pre-registration: (a) keep G2 as is; (b) G2 = "held-out <= teacher-gap floor";
(c) recover the 37 retargeted clips and evaluate per held-out performer.

## ENCD
Its training target is a fixed formula of its own input features (UV, rig, animation, texture,
density indicators), so training can only re-learn that formula. Its records agree: v8.7.2's best
validation was step 1 of 10,600; V9.2's best step was 0, and its held-out error 0.0753 is barely
below always predicting the mean (0.0783). The labels do not track quality: the V9.2 report gives
its PR Flag candidate that passed 1 of 62 deformation screens the top label 0.9625, the same as the
transfers that passed 40/43 and 19/43. Recomputed here (`encd_proxy_labels_pr_flag.json`): the
original PR Flag scores 0.669 and the motion-identical V9.2.2 candidate 0.767 (joint count only);
V9.2.4's warning fixes do not change its score. More training will not help; it needs measured
labels (deformation screens, validator and Blender results, human review). Not retrained: PyTorch
is not installed here and the result could not change that conclusion.

## UAL neural autorigger
The "UAL64/UAL66" names are labels only. Its contract is 66 Mixamo-style bones; the module's own
alias table maps all 65 canonical joints one-to-one onto it, and the extra `HeadTop_End` is folded
into `Head` at export (covered by test_v878_offline_studio). No checkpoint exists and no supervised
dataset (rigged meshes with trusted weights) is in either package, so it was not trained.

## Almanac NeuralMind
`clone()` deep-copied the random generator, so every candidate in an `evolve()` generation drew the
same mutation: the pool of 6 was one candidate repeated. Fixed (candidates share the parent's
generator; runs stay deterministic), test-first (`test_v925_neural_mind_pool.py`). Benchmark, 10
seeds, 200 generations (`almanac_evolve_benchmark_*.json`): median held-out MSE 0.907 -> 0.0088
(predicting the mean scores 0.617); improving generations 1 -> 155.5; better on 10/10 seeds.

## Suite tests (`suite_tests_*.txt`)
Original V9.2.3 suite: 191 passed, 20 failed, 22 skipped. Patched: 200 passed, same 20 failed,
22 skipped. The 20 failures are environment or package gaps (FastAPI and SciPy not installed;
fixtures, examples and native_acceptance omitted from the compact package), identical in both.

## Visual review (`visual/`)
Headless renders with Cycles on CPU (EEVEE and Workbench abort here: no OpenGL). Original vs V9.2.4
PR Flag in rest, Walking and Backflip_Jump poses look identical. The Backflip_Jump sequence shows
bunching at the hips at the inverted frame, consistent with the edge-compression flag; at 300 px
this is an observation for human review, not a confirmed defect.

## Ip-Man_Sensei: missing inputs
Authorized martial-arts motion (video or skeletal clips) with, per clip: performer and session IDs,
license, FPS, units, joint mapping to the 65-joint skeleton, source SHA-256, and a train /
validation / test assignment with performers disjoint across splits; plus labels for stance,
stepping, guard, choreography, recovery and transitions. None of this is in either package.

## Files
`runs/*/` training reports, run metadata (argv, seconds, versions, hashes) and logs;
`checkpoints/` all candidates; `enmd_quality_*.json`, `enmd_gates_all.json`; tools in
`neural/tools/`; source changes in `neural/patches/v925_neural_fixes.patch` (apply inside `suite/`
with `patch -p2`). Orion's suggestions: `ORION_SUGGESTIONS_REVIEW.md`.
