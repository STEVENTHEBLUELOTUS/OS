# Edon 3-D Labs & Studios — notes for Claude Code (and Ezra / Mifrenzi)

Read `docs/REPORT_V9_1_1.md` first, then `docs/handoffs/` for history. If the
`edon-3d-studio-engineer` skill is available, use it.

## Rules
- Measure before claiming. Counts come from file bytes or a loader; if you cannot measure, store `None`.
  Handoffs routinely contain typed-in vertex/joint/clip/test counts: check them before repeating them.
- Reproduce a bug (failing test) before fixing it. Every fix gets a test that fails on the old code.
- Budget: 20,000,000 triangles. It is certified only when every model has a measured count.
- Skeleton: UAL65 (65 bones, `root` .. `twist_calf_r`). Look: PS2/RenderWare, samplers NEAREST (9728/9984).
- Never open, print, commit or package key files (`*Meshy_API*`, `.env`). No paid API jobs without a cost cap.
- Keep shell commands short: use `./run_edon.sh`, not long inline scripts.

## Commands (run from `edon_studio/`)
```
./run_edon.sh test -q                                  # pytest; summary in build/test_report/
./run_edon.sh audit --scan DIR --out build/audit.json  # measure models; exit 3 if over budget
./run_edon.sh convert model.3mf --target-height 1.75   # 3MF -> OBJ/GLB/FBX in build/converted/
./run_edon.sh package --scan DIR --out build           # workspace, HUD, release zip, MANIFEST.json
```
Independent validators (the two Node tests run automatically once installed):
```
cd tools/node && npm install          # gltf-validator + three@0.160.0
node tools/node/validate.mjs out.glb  # Khronos: target "errors 0 warnings 0"
node tools/node/fbx_probe.mjs out.fbx # three.js FBXLoader: meshes/triangles/bones/animations
```

## Layout
- `edon_studio/edon_mesh_convert.py` — 3MF parser (mm, Z-up -> m, Y-up) and OBJ/GLB/FBX writers.
- `edon_studio/edon_3d_studio_packager.py` — discovery (unwraps Meshy ZIP bundles), manifest, budget, HUD, pack.
- `edon_studio/edon_studio_runner.py` + `run_edon.sh` — the short-command CLI.
- `edon_studio/tests/` — pytest suite. `edon_studio/tools/node/` — validator scripts.

## Next work, in order
1. `edon_fbx_probe.py`: stdlib binary-FBX reader (vertices, polygons, deformers, anim stacks) so the
   budget can be certified offline. Check it against `tools/node/fbx_probe.mjs` on real Orion files.
2. FaceCore-protected decimation of the 14 static characters (235k-1.27M tris) to role budgets.
3. UAL65 rigging (Blender or template weight transfer) with a pose-deformation gate.
4. Real keyframed clips; cutscene plans wired to rigs; Godot 4.4.1 / 4.7.2 import tests.
5. Zx-Ea-OS / Ip-Man_Sensei: sandboxed change -> tests + benchmarks -> keep or roll back.
