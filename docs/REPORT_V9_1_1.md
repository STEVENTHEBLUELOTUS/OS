# Edon 3-D Labs & Studio — v9.1.1: runner, wrapper and repo baseline (2026-12-07)

Builds on Ezra's v9.1 report (`docs/REPORT_V9_1.md`). Everything below was run in this session.

## Verified
- **pytest: 32 passed, 0 failed, 0 skipped** (`docs/evidence/pytest_v9_1_1.md`): the 23 v9.1 tests
  plus 9 runner tests. The two Node checks ran for real this time: they were skipped before
  because the validator tools were not shipped. They are now in `edon_studio/tools/node/`.
- Without Node tools installed, the original v9.1 suite gives 21 passed, 2 skipped; with them,
  23 passed. That matches the v9.1 claim of "23 passed".
- End to end through `./run_edon.sh` (`docs/evidence/validators_v9_1_1.txt`): `test`, `audit`,
  `convert` (3MF fixture → GLB: Khronos **0 errors, 0 warnings**; FBX: FBXLoader 1 mesh,
  4 triangles, 1.75 m tall) and `package` (zip + SHA-256 `MANIFEST.json` + `RELEASE.json`).
- Audit of the 5 uploaded zip files (v0.4.0, v0.5.0, v0.6.0, V8.9.0, V8.9.2): **0 models
  found**. They contain code and reports, not 3-D files.

## Fixed (each reproduced first)
| # | Bug | Reproduction | Fix |
|---|---|---|---|
| 1 | The draft runner's `inspect_glb` unpacked `<4I` from byte 0, so it read the `glTF` magic as the version and the JSON length as the chunk type. Every GLB measured 0 triangles | On a real GLB: chunk_type read as `0x2d0`, JSON branch not taken | Measurement goes through the packager's tested `probe_glb`. Test: `test_draft_glb_header_bug_reproduced_and_runner_measures_real_counts` |
| 2 | The draft `package` passed `--input --source-units mm --source-up Z`; the v9.1 packager rejects them | `error: unrecognized arguments` | Calls `build_pack()` directly. 3MF unit and axis come from the file |
| 3 | The draft audit said `within_budget: true` while FBX models were unmeasured; Meshy bundles were never unwrapped | Fixture with a bundled FBX | Reports `certified` only when every model is measured. An empty scan is not certified either |
| 4 | The packager summary printed `tris ?` for 3MF files it had just converted | Pack of a 3MF fixture | Counts are written back to the asset; the budget still counts each 3MF once (test asserts the total) |
| 5 | The test suite pointed at `/home/claude/tools/gv`, a path from another machine | The 2 Node tests always skipped | Defaults to `edon_studio/tools/node` (override with `EDON_NODE_TOOLS`) |

## Measured vs claimed (master handoff v9.1)
| Claim | Result |
|---|---|
| v9.1 suite: 23 passed | VERIFIED (23/23 with Node tools) |
| `edon_studio_runner.py` has audit/test/convert/package | CONTRADICTED for the draft that was supplied: it had no `convert`, plus bugs 1–3. Rewritten |
| Orion/Meshy counts (9,400,864 tris), 3MF counts | UNVERIFIED here: those asset files were not uploaded to this session. Treat Ezra's v9.1 measurements as the reference |
| v9.0 production core / Boricua cast GLBs, SmartRig, GTA archives | UNVERIFIED: not uploaded |

## Not run / open
- No real Orion/Meshy/3MF character files were available, so the real-asset numbers were not
  re-measured. Run `./run_edon.sh audit --scan <folder>` on the device that holds them.
- No Blender or Godot here, so no rigging, decimation or engine-import tests were run.
- I did not review `YoungPharaohOS_SwissCheese_Ip-Man_Sensei_Engine.py` (two identical copies,
  1,112 lines), the v8.9 markdown pipelines, or the v0.4.1 suite. The v0.4.1 note from v9.1
  still applies: its 3,240 clips are procedural 3-keyframe curves.

## Files
- `edon_studio/edon_studio_runner.py` (new), `edon_studio/run_edon.sh` (new)
- `edon_studio/tests/test_runner.py` (new); `tests/test_edon_studio_v91.py` (tool path, budget assert)
- `edon_studio/edon_3d_studio_packager.py` (bug 4, version 9.1.1); `edon_mesh_convert.py` (v9.1, unchanged)
- `edon_studio/tools/node/` (`package.json`, `validate.mjs`, `fbx_probe.mjs`)
- `CLAUDE.md`, `README.md`, `.gitignore`, `docs/` (reports, handoffs, evidence)
