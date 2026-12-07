# Edon 3-D Labs & Studio — v9.1 packager audit and fixes (Ezra, 2026-12-07)

Every number here was measured from the uploaded files. "Claimed" means a value from the v9.0
handoff's `edon_3d_studio_packager.py` that was typed into its `CHARACTER_CATALOG`.

## 1. The real Orion / Meshy archives (measured)

Each Orion `.fbx` member is a ZIP bundle (Meshy export) holding a binary FBX plus 4 PBR
textures. The inner FBX files were parsed with three.js `FBXLoader` (the HUD's own loader).

| Archive | Real model | Triangles | Bones | Animations | Claimed (v9.0 catalog) |
|---|---|---:|---:|---:|---|
| timewilltell.zip | FBX in bundle | 1,272,992 | 0 | 0 | 21,500 verts, 28 joints, 1 anim |
| bootspus.zip | FBX in bundle | 551,790 | 0 | 0 | 19,200 verts, 28 joints, 1 anim |
| near.zip | FBX in bundle | 765,276 | 0 | 0 | 21,800 verts, 28 joints, 1 anim |
| deux.zip | FBX in bundle | 322,004 | 0 | 0 | 18,500 verts, 28 joints, 1 anim |
| damntre.zip | FBX in bundle | 622,618 | 0 | 0 | 22,100 verts, 28 joints, 1 anim |
| idk.zip | FBX in bundle | 682,744 | 0 | 0 | 17,900 verts, 28 joints, 1 anim |
| otracua.zip | FBX in bundle | 322,872 | 0 | 0 | 18,100 verts, 28 joints, 1 anim |
| odaroom.zip | FBX in bundle | 234,904 | 0 | 0 | 17,400 verts, 28 joints, 1 anim |
| toxic.zip | FBX in bundle | 404,630 | 0 | 0 | 17,350 verts, 28 joints, 1 anim |
| zinc.zip | FBX in bundle | 850,420 | 0 | 0 | 24,800 verts, 32 joints, 1 anim |
| 2weeksish.zip | FBX in bundle | 948,240 | 0 | 0 | 20,400 verts, 28 joints, 1 anim |
| sametimeig.zip | FBX in bundle | 628,756 | 0 | 0 | 19,100 verts, 28 joints, 1 anim |
| Meshy_UN.zip | GLB 4a28d8 | 904,614 (547,061 v) | 0 | 0 | 14,200 verts, 24 joints, 2 anims |
| Meshy_UN.zip | GLB 762cb3 | 889,004 (539,922 v) | 0 | 0 | (same entry) |

All 12 FBX characters stand about 190 file units tall (most likely centimetres; the unit
scale was not checked). Every character is a static, unrigged mesh.
Total for these 14 models: **9,400,864 triangles** (7,607,246 FBX + 1,793,618 GLB), about 47%
of the 20,000,000 ceiling, before any decimation.

The two 3MF print packages in `Meshy_UNO.zip`:

| File | Vertices | Triangles | Size (mm, X×Y×Z) | Unit / up axis |
|---|---:|---:|---|---|
| export_Meshy_AI_2026-12-04_5e87c5.3mf | 362,679 | 725,364 | 72.13 × 15.53 × 75.00 | millimetre, Z-up |
| export_Meshy_AI_2026-12-04_9b7c07.3mf | 587,045 | 1,174,188 | 44.98 × 15.73 × 75.00 | millimetre, Z-up |

Not uploaded, so not checked: `GTA_SA_PR_Baseball_Blue_Male.zip`, `SmartRig_Mixamo_GLB_Pack.zip`,
`SmartRigArmature_Mixamo.zip`. Their catalog values (11,047 v, 36 or 65 joints, 6 anims) are unverified,
and the two SmartRig entries contradict each other (36 vs 65 joints for the same file).

## 2. Bugs in the v9.0 packager (each reproduced)

| # | Bug | Evidence | Fix in v9.1 |
|---|---|---|---|
| 1 | GLB buffer views swapped: indices read position bytes and vice versa | Khronos validator: 8 errors; an index of 1,065,353,216 (= float 1.0 bits) | Correct layout, validated: 0 errors, 0 warnings on the real 725,364-tri 3MF |
| 2 | Malformed 3MF silently becomes a 1.75 m box | Garbage input returned 8 verts / 12 tris, no error | Raises `Mesh3MFError` |
| 3 | 3MF indices offset per .model file, not per `<mesh>` | Code review; multi-object files break | Offset per `<mesh>`, tested with 2 objects |
| 4 | 3MF units and Z-up ignored | Real files are mm, Z-up | Converted to metres, Y-up, feet on y=0; optional `--target-height` |
| 5 | ASCII FBX had no Geometry object or Connections | three.js FBXLoader loaded 0 meshes, 0 triangles | Geometry + Model + Connections (FBX 7.4) |
| 6 | Catalog values invented | See section 1 | Removed. Discovery measures GLB counts from the file; FBX counts are `None` until the HUD's loader measures them in the browser |
| 7 | Meshy bundles (ZIP named .fbx) streamed to FBXLoader | Every Orion member starts with `PK\x03\x04` | Discovery unwraps the bundle and streams the real FBX |
| 8 | HUD importmap and printed URL contained Markdown links | `"[https://...](https://...)"` in JSON and URL | Plain URLs; tested |
| 9 | Labels injected into the HUD's `<script>` unescaped | Code review | `</` escaped; tested |
| 10 | Every original (70-105 MB each) copied into the output zip | Code review | Off by default; `--include-originals` keeps `_dupN` naming |
| 11 | Rig/animation outputs presented as rigs and clips | They are name lists only | Labelled `plan_only` |

## 3. Files

- `edon_studio/edon_mesh_convert.py`: 3MF → OBJ / GLB / FBX converter (stdlib only).
- `edon_studio/edon_3d_studio_packager.py`: discovery, conversion, manifest, HUD, packaging (stdlib only).
- `edon_studio/tests/test_edon_studio_v91.py`: test suite.
- `converted_3mf/`: the two real 3MF files converted to OBJ, GLB and FBX, with per-file reports.
- `evidence/`: measurement outputs (archive inventory, FBX probe, validator logs).
- `CLAUDE_CODE_HANDOFF.md`: corrected handoff for the next session.

## 4. Test and validation results

**Test suite: 23 passed, 0 failed** (`evidence/pytest_v91.txt`). The first run found one real bug:
three.js FBXLoader rejected the new FBX as "Unknown format" because of an extra comment line in
the header. Fixed by using the standard exporter header; the test now passes.

**The two real 3MF files, converted** (`converted_3mf/`), each output checked by an independent tool:

| File | Vertices | Triangles | Size (m) | GLB: Khronos | FBX: three.js FBXLoader | OBJ: trimesh |
|---|---:|---:|---|---|---|---|
| 5e87c5 | 362,679 | 725,364 | 0.072 × 0.075 × 0.016 | 0 errors, 0 warnings | 1 mesh, 725,364 tris | 362,679 v / 725,364 f |
| 9b7c07 | 587,045 | 1,174,188 | 0.045 × 0.075 × 0.016 | 0 errors, 0 warnings | 1 mesh, 1,174,188 tris | 587,045 v / 1,174,188 f |

Conversion time: 4.6 s and 6.9 s. Models keep true miniature size (75 mm); use
`--target-height 1.75` for game scale.

**Reproductions of the v9.0 bugs:** original GLB writer on a tetrahedron → 8 Khronos errors;
original FBX writer → FBXLoader loads 0 meshes; garbage 3MF input → 1.75 m box with no error.

**Runner audit on the real data** (`evidence/runner_audit.json`): 12 Orion FBX models + 2 3MF files
found; FBX counts reported as unmeasured, budget **not** certified, which is the correct result.

**Orion's draft runner** (pasted 2026-12-07) has a header-parsing bug: `struct.unpack("<4I", data[:16])`
reads the `glTF` magic as the version, so the JSON branch never runs and every GLB measures
0 triangles (checked on a real GLB: "chunk_type" read as 0x38c, the JSON length). Its `package`
command also passes flags the v9.1 packager does not have. `edon_studio/edon_studio_runner.py`
keeps its short-command idea but measures through the tested v9.1 code.

## 5. Still open

1. Rigging: every character is static. Rigging needs Blender (or a template weight-transfer
   run) and the meshes first need decimation from 235k-1.27M triangles to the character budget.
2. FBX triangle counts in Python: three.js measures them in the browser/Node; a stdlib
   binary-FBX reader would let the packager certify the budget offline.
3. The three SmartRig/GTA archives named in the catalog were not uploaded.
