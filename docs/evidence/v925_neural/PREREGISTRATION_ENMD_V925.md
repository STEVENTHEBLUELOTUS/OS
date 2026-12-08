# ENMD V9.2.5 training experiment — pre-registration
Written 2026-12-08 before any candidate below was trained. Baseline: enmd_v4.npz
(sha256 913dcaf95525b60ca8843448acea3e680de0a742a6b12049b5ffaac26ecc2484), reproduced from scratch
here (seed 876001, 100 epochs): best validation MSE matches to 1.4e-7 relative.

## Observations motivating the experiments (measured on v4, tools/enmd_quality.py)
- v4 stopped while still improving (best epoch = last epoch 100).
- Feet slide in actions the loss never checks: idle/talk/wave/interact planted-foot speed
  0.14-0.26 m/s vs teacher 0.00-0.02 m/s (skate loss covers walk/run/sprint/salsa only).
- Walk: feet up to 1.58 cm below the training ground band on 15% of frames (teacher: never).
- For in-place walk/run/sprint/salsa the legacy skate loss pushes planted feet toward zero speed,
  while the teacher's planted feet move (walk 1.31 m/s teacher vs 0.41 v4): it fights the teacher.

## Experiments (each with seeds 876001 and 924001; data, split and shuffles follow the seed)
- E1 "longer": warm start from v4, legacy loss, lr 0.001, 100 epochs. Tests: v4 is under-trained.
- E2 "teacher-velocity skate": warm start from v4, lr 0.001, 100 epochs, skate term applied to all
  ten actions and measured against the TEACHER's planted-foot velocity (contact from teacher foot
  height) instead of zero. Tests: the loss design causes the foot defects above.

## Gates (a candidate passes only if all hold; evaluated on fixed grids, not training data)
G1 teacher Euler MSE (V9.2 evaluate) < v4 0.0006974422722
G2 held-out-performer salsa FK RMS <= v4 0.1511410778 m   (V9.2 rule, unchanged)
G3 stress battery 22,207 / 22,207 PASS
G4 worst ground penetration <= v4 + 0.001 m
G5 mean per-action FK RMS < v4
G6 no action's FK RMS worse than v4 by more than 5 %
G7 mean over actions of |planted-foot speed - teacher planted-foot speed| <= v4
G8 mean jerk RMS <= 1.10 x v4

## Rules
No automatic promotion: enmd_v4.npz stays the default whatever the result; a candidate that passes
every gate is only recommended. Rejected candidates are kept with their reports. G2 is reported
together with the teacher-gap floor (train vs held-out teacher FK RMS), because v4's held-out score
(0.15114 m) is already below that floor (0.15201 m); this is analysis, not a gate change.
