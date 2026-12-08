# Edon neural work (V9.2.5)

Tools and source patches for the neural networks in the V9.2.3 integrated core (`suite/`).
The networks themselves live in that core, not in this repo. Results and checkpoints:
`docs/evidence/v925_neural/README.md`.

## Apply the source changes to a V9.2.3 suite (never to the only copy)
```
cd EDON_V9_2_3_INTEGRATED_ENGINEERING_CORE/suite
patch -p2 < /path/to/OS/neural/patches/v925_neural_fixes.patch
python3 -m pytest -q tests/test_v925_enmd_skate.py optional_systems/almanac_core/tests/test_v925_neural_mind_pool.py
```
Changes: `edon_core/motion_brain.py` gains `skate_terms()` and `train_model(skate_mode=...,
skate_actions=...)` (defaults reproduce ENMD v4 byte for byte); `almanac_core/neural_mind.py`
`clone()` no longer copies the random generator.

## Reproduce the experiments (`SUITE` = absolute path to the suite)
```
# v4 from scratch (baseline reproduction)
python3 neural/tools/train_enmd.py --suite SUITE --out runs/repro_v4 --seed 876001 \
    --rows-per-action 700 --salsa-rows 2700 --epochs 100 --lr 0.002
# E2: teacher-velocity skate term (seeds 876001 and 924001)
python3 neural/tools/train_enmd.py --suite SUITE --out runs/E2_s876001 --seed 876001 \
    --rows-per-action 700 --salsa-rows 2700 --epochs 100 --lr 0.001 \
    --warm-start SUITE/edon_core/models/enmd_v4.npz \
    --extra '{"skate_mode": "teacher_velocity", "skate_actions": ["idle","walk","run","sprint","talk","wave","interact","pickup","jump","salsa"]}'
# quality report and pre-registered gates (run from SUITE so relative checkpoint paths resolve)
python3 neural/tools/enmd_quality.py SUITE quality.json edon_core/models/enmd_v4.npz runs/E2_s876001/checkpoint.npz
python3 neural/tools/enmd_gates.py quality.json edon_core/models/enmd_v4.npz gates.json
```
Other tools: `enmd_eval.py` (the V9.2 evaluate() metrics), `encd_proxy_check.py` (ENCD proxy label
for any GLB, no PyTorch needed), `almanac_bench.py` (NeuralMind evolve benchmark).
Each training run takes about 2-10 minutes on one CPU core.

## Rules kept
Original checkpoints stay read-only; candidates are written to new folders; gates are written down
before training; nothing is promoted automatically (`enmd_v4.npz` stays the default).
