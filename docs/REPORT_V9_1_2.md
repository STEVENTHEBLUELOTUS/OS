# Edon 3-D Labs & Studio — v9.1.2: Ezra's audit + FBX reader merged and re-checked (2026-12-07)

v9.1.2 = Claude Code's v9.1.1 repo baseline + Ezra's v9.1.1 evidence package
(`docs/REPORT_V9_1_1_EZRA_EVIDENCE.md`). Everything below was run in this session.

## Verified
- **pytest: 88 passed, 0 failed, 0 skipped**. That is Ezra's 77 (re-run here: 77 passed), plus
  my runner tests adapted to the new report format, plus 2 new FBX cross-check tests.
- **FBX reader vs three.js FBXLoader, independent check: 6/6 match**
  (`docs/evidence/v912/fbx_reader_vs_threejs_synthetic.txt`). Covers binary 7400 and 7500, zlib and
  raw arrays, mixed triangles/quads, two meshes, one geometry drawn by three models (288 unique →
  864 drawn, both tools agree), and the ASCII FBX from our 3MF converter. This is synthetic data.
  Ezra's 36-real-file comparison (`docs/evidence/v911/fbx_reader_vs_threejs.txt`) could not be re-run
  because those files are not in this session.
- **Re-audit of the on-device `audit_report.json`, reproduced exactly:**
  - Legacy report only: 936 distinct, 3,339,814 triangles, 483 unmeasured.
  - With Ezra's fresh measurements: 936 distinct, 478 measured, 458 unmeasured, 11,876,180
    triangles. Every field matches `legacy_report_reaudited.json`.
- **Combined total reproduced exactly:** 1,011 distinct, 553 measured, 458 unmeasured,
  **24,393,338** triangles (`union_budget.json`). The join must match on either the outer-file or
  inner-model SHA-256: the old report hashed Meshy bundles, while the new one hashes the model
  inside. My first join used only one key and double-counted the 12 Orion FBX characters
  (+7,607,246); Ezra's join was right.
- UAL65 fixture: 65 joints, Khronos validator **0 errors, 0 warnings**.

## Fixed during the merge
| # | Problem | Evidence | Fix |
|---|---|---|---|
| 1 | Ezra's `budget_from_assets` certified an empty scan (0 models → "Certified"), a regression of a v9.1.1 fix | `test_empty_scan_is_not_certified` failed | `certified` needs at least one model |
| 2 | `test_audit_v911.py` pointed at `/home/claude/tools/gv` (another machine), so its Khronos test always skipped | 1 skipped | Defaults to `edon_studio/tools/node` |
| 3 | The runners diverged: Ezra's had audit/reaudit/fbx/fixture; mine had test summaries, safe names, MANIFEST/RELEASE | — | Merged into one runner (v9.1.2) with all commands |
| 4 | Test FBX files had no root links or footer, so three.js could not load most of them (it stops 176 bytes before the end) | 2/6 loaded | `fbx_builder(root_links=True)` adds both. Unit tests are unchanged |

## Measured vs claimed (Ezra's v9.1.1 evidence)
| Claim | Result |
|---|---|
| 77 tests pass | VERIFIED (77/77 here) |
| FBX reader matches three.js | VERIFIED on 6 synthetic cases; the 36-real-file match is UNVERIFIED here (files absent) |
| Old report: 936 distinct, 3,339,814 tris, duplicates inflated 9.08M | VERIFIED |
| Combined: 1,011 distinct, ≥24,393,338 tris, 458 FBX unmeasured, not certified | VERIFIED from the two reports |
| Uploads: 172 distinct, 23,731,325 tris, certified | Internally consistent; files not here to re-measure |
| +3.4M typical / +10.6M max for the 458 FBX | ESTIMATE (file size ÷ bytes per triangle), not a measurement |
| Ceiling 200M | Owner decision; now the single setting in `edon_audit.py` |

## Not run / open
- The 458 FBX files are on Steven's device. Next step: run `audit` on that folder, then `reaudit`.
- No Blender or Godot here: no decimation, rigging or engine-import tests.

## Files
- New from Ezra: `edon_audit.py`, `edon_fbx_reader.py`, `edon_fixtures.py`, `tests/test_audit_v911.py`,
  `tests/test_packager_regressions_v911.py`, `tests/fbx_builder.py`; packager replaced (discovery
  now in `edon_audit`).
- Changed: `edon_studio_runner.py` (merged), `edon_audit.py` (fix 1), `tests/test_runner.py`,
  `tests/test_edon_studio_v91.py`, `tests/test_audit_v911.py`, `tests/fbx_builder.py`,
  `tools/node/fbx_probe.mjs` (adds vertices, skins and clip names).
- New: `tests/test_fbx_crosscheck.py`, `docs/evidence/v911/` (Ezra's evidence, no key names),
  `docs/evidence/v912/`, this report.
