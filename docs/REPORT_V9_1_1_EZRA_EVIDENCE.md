# Edon 3-D Labs & Studio v9.1.1 — evidence report (audit fixed, FBX measured)

Studio triangle ceiling used throughout: **200,000,000** (Steven raised it from 20,000,000 on 2026-12-07; it is one setting, `STUDIO_TRI_CEILING` in `edon_audit.py`, overridable with `--ceiling`).

Date: 2026-12-07. Everything below was measured on real files or re-derived from your uploaded
`evidence.zip`; each number says how it was checked.

## 1. Claude Code's review of the first evidence zip — verified

| Claim | Result | How I checked |
|---|---|---|
| 9,081,007 triangles is the sum of every row | **True, and misleading.** 1,578 rows add up to it | re-added `audit_report.json` |
| Same files counted many times | **True.** 936 distinct files (by SHA-256) hold **3,339,814** triangles; **5,741,193** triangles are duplicates | grouped all 1,578 rows by `sha256` |
| All FBX counted as 0 | **True.** 593 FBX rows = 483 distinct files, every one has 0 vertices and 0 triangles; 32 rows are `parsed: false`, the rest are `parsed: true` with 0 geometry | per-row check |
| "Within the ceiling" is not valid | **True, for a different reason than size.** It was computed with every FBX at 0, so it certified an unknown total. At 200M the answer may well be "yes", but it has to be measured | see section 3 |
| Fixture named `ual65` is not a rig | **True.** 1 node, 12 triangles, no skin, no joints | parsed the GLB JSON |
| 339 rows with a skin, 157 with exactly 65 joints | **True as rows.** As distinct files: **135** with a skin, **31** with 65 joints | counted rows and distinct SHA-256 |
| `NUANCE_API_Key.zip` contains a `.env` | **True** (the name is in `sample_non_3d_files`). No contents were recorded | read the report |

The old `audit_report.json` and `AUDIT_SUMMARY.md` are **not** in this zip, because they list the key
file's name. Keep them out of git.

## 2. What changed (v9.1.0 → v9.1.1)

| File | Change |
|---|---|
| `edon_fbx_reader.py` (new) | Offline FBX measurement, binary 7.x (32- and 64-bit offsets, zlib arrays), ASCII, and Meshy ZIP bundles. Raises `FBXError` instead of returning a zero. Reports unique and per-use triangles, bones, skin clusters, animation stacks |
| `edon_audit.py` (new) | One engine for measuring GLB/glTF/OBJ/3MF/FBX, SHA-256 de-duplication, key-file skipping, `certified` rule, schema `edon.audit.evidence.v2`, re-audit of old reports |
| `edon_fixtures.py` (new) | A real UAL65 test rig: 65 joints named like `UAL65_BONES`, human hierarchy, 65 inverse bind matrices, rigid weights. Khronos validator: 0 errors, 0 warnings |
| `edon_3d_studio_packager.py` | Uses the audit engine and one shared ceiling (200,000,000). `budget_summary` counts each distinct model once; `discover_models(..., skipped=)` never opens key files; assets carry `sha256`, `model_sha256`, `error` |
| `edon_studio_runner.py` | `audit` (v2 report, `--strict` exit code 3 when uncertified), `reaudit`, `fbx`, `fixture` |

The four rules the code now enforces: unmeasured is `null` never `0`; each distinct model counts once;
`certified` is true only if every distinct model was measured and the total fits; key and secret files
are never opened or listed.

## 3. Measurements

### 3.1 FBX reader against three.js FBXLoader (independent)
36 real, distinct FBX files (1.47 GB; 29 at FBX 7400, 7 at 7500; 20 of them are Meshy ZIP bundles).
**Triangle count matches three.js on 36 of 36 files**, 11,320,827 triangles in total
(`evidence/fbx_reader_vs_threejs.txt`). Bone counts match except `cop.fbx`: 108 bone nodes but only
36 distinct bone names (three copies of one skeleton). The reader reports both numbers.

### 3.2 The old FBX rows were probably ZIPs
20 of the 36 `.fbx` files are ZIP archives holding the real FBX plus textures. Their raw bytes contain
the FBX header, which is how my first reader version misread them as ASCII. The first audit most likely
hit the same thing and filed them as "needs Blender". They need no Blender: unwrap and measure.

### 3.3 Fresh audit of everything uploaded to this session
142 zips, 712 model entries, **172 distinct models, all measured**: **23,731,325 triangles, certified
under the 200,000,000 ceiling (176,268,675 headroom).** By format: FBX 11,317,175 (34) · GLB 6,495,143 (72) · OBJ 2,538,545 (45) ·
3MF 1,899,552 (2) · glTF 1,480,910 (19). 31 distinct models have a skin; 20 have exactly 65 joints.
Cross-check with trimesh on 14 GLB/OBJ files (the 6 largest + 8 random): **14 of 14 match**.
One archive could not be opened (`Edon_3D_Labs_Orion_Complete_Pack_20261207_015422.zip` is not a valid
ZIP) and is listed under `scan_errors`.

### 3.4 Your old report, re-audited (`legacy_report_reaudited.json`)
- Non-FBX rows: where a file is in both the old report and my fresh audit (72 files, by SHA-256) the
  triangle counts agree on **72 of 72**. The old GLB/glTF/OBJ numbers hold up.
- FBX rows: 25 of your 483 distinct FBX files are among the files I could measure: **8,536,366 triangles**.
- **458 FBX files remain unmeasured** (315 MB; mostly Downtown City MegaKit 306, Quaternius gun pack 52,
  ActorCore and motion files; 410 are under 2 MB). They are listed in `unmeasured_fbx_manifest.csv`.
- Result: 936 distinct models, **at least 11,876,180 triangles, NOT certified** (unmeasured files, not size).

### 3.5 Both sets together
Deduplicated by SHA-256: 1,011 distinct models, **at least 24,393,338 triangles, 458 FBX still unmeasured,
NOT certified** (175,606,662 triangles of headroom under 200M). Only 4 of 160 model families appear in more
than one format, so duplicate formats are not a big factor.

Rough size of the gap, **an estimate and not a measurement**: the 458 unmeasured files are 315 MB. Using
the bytes-per-triangle seen on the 36 measured FBX files, they would add about 3.4M triangles at the
median ratio and at most about 10.6M at the densest ratio seen
(`unmeasured_fbx_rough_estimate.json`). That puts the whole library near 28-35M, far under 200M, but
certification needs the on-device run.

## 4. What this means for the budget
At 200,000,000 the library fits with large headroom, so the ceiling is not the constraint today. The
constraint is **measurement**: the budget only certifies once all 458 FBX files are measured. The ceiling
still matters per role: characters target 1,200-2,400 triangles, and the current Meshy characters are
235k-1.27M each, so decimation is a quality task, not a budget task.

## 5. Bugs found in my own new code while testing (all fixed, all have tests)
1. ZIP bundles matched my ASCII-FBX check (their stored bytes contain the FBX header) → now unwrapped first.
2. A file with the FBX magic followed by zeros returned "measured, 0 triangles" → now an error
   (implausible version, no `Objects` section). An older v9.1 test caught this.
3. `id_rsa` slipped past the key-file filter → fixed. `female_secretary.zip` is correctly *not* flagged.

## 6. Tests
77 pass (`evidence/pytest_v911.txt`). 4 of them (`test_packager_regressions_v911.py`) fail on the v9.1.0
packager and pass now (`evidence/regressions_failed_on_v910.txt`). Khronos validator and the three.js
probe tests run only if `tools/node` dependencies are installed (`npm install` in `tools/node`).

## 7. Not done / limits
- The 458 unmeasured FBX files are not on this machine; run `audit` on the device.
- Reader versions: FBX 7400 and 7500 verified on real files; 7100/7200/7700 follow the same
  structure but were not tested. ASCII FBX is tested only on this project's own converter output.
- FBX `joints` = distinct `LimbNode` names. It does not prove a UAL65 skeleton; check names against `UAL65_BONES`.
- Triangles count geometry, not textures or materials. No Blender/Godot/Android checks were made here.
- Characters are still static meshes: no decimation, rigging or animation was done in this step.

## 8. Reproduce
```
python3 edon_studio/edon_studio_runner.py test
python3 edon_studio/edon_studio_runner.py audit --scan <folder> --out audit_v2.json --strict   # add --ceiling N to change it
python3 edon_studio/edon_studio_runner.py fbx some_model.fbx
python3 edon_studio/edon_studio_runner.py reaudit OLD_audit_report.json --fresh audit_v2.json
```
