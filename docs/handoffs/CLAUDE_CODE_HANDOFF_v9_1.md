# Claude Code handoff — Edon 3-D Labs & Studios (v9.1 baseline, 2026-12-07)

Use with the `edon-3d-studio-engineer` skill if it is installed. Read `REPORT_V9_1.md` first.

## Baseline (verified)
- `edon_studio/edon_mesh_convert.py`: 3MF → OBJ / GLB / FBX (stdlib only). Real 3MF outputs pass
  Khronos (GLB), three.js FBXLoader (FBX) and trimesh (OBJ) with exact counts.
- `edon_studio/edon_3d_studio_packager.py`: discovery (unwraps Meshy ZIP bundles, measures GLB,
  leaves FBX counts `None`), 3MF conversion, manifest, 20M budget summary, plan-only rig /
  animation / cutscene files, HUD + local streaming server, packaging (originals opt-in).
- `edon_studio/edon_studio_runner.py`: `audit`, `test`, `convert`, `package` subcommands.
- `edon_studio/tests/`: 23 tests, all passing.

## Short commands
```
cd edon_studio
python3 edon_studio_runner.py test
python3 edon_studio_runner.py audit --scan ~/Downloads --out audit.json
python3 edon_studio_runner.py convert path/to/model.3mf --out converted --target-height 1.75
python3 edon_studio_runner.py package --scan ~/Downloads --out build
```
Node checks (Khronos, FBXLoader) run when `EDON_NODE_TOOLS` points at a folder with
`node_modules/gltf-validator`, `three@0.160.0`, `validate.mjs` and `fbx_probe.mjs`; otherwise skipped.

## Facts to keep straight
- All 12 Orion characters (timewilltell … sametimeig) and both Meshy_UN GLBs are **static meshes,
  0 bones, 0 animations**, 234,904–1,272,992 triangles each; 9,400,864 total.
- Meshy `.fbx`/`.obj` downloads are ZIP bundles (model + 4 PBR textures).
- The 3MF files are 75 mm miniatures in millimetres, Z-up.
- The v0.4.1 RenderWare suite's 3,240 "animations" are procedurally generated 3-keyframe clips on
  15 joints; its budget test asserts a hardcoded 75,030. Label them procedural; do not count them
  as authored animation.

## Next work, in order
1. Binary-FBX triangle reader in Python (or Blender) so the budget can be certified offline.
2. Decimation of the 14 characters to role budgets with FaceCore protection.
3. UAL65 rigging (Blender or template weight transfer) with pose-deformation checks.
4. Real keyframed clips on rigged characters; cutscene plans wired to them; Godot 4.4.1 / 4.7.2 import test.

Rules: measure before claiming, reproduce before fixing, no keys in files, no paid jobs without a cap.
