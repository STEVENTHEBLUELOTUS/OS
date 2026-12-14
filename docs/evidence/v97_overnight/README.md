# V9.7 overnight: Sigma's 12-14 brief (relayed by Steven)

The brief asked for three things: (1) supply the modules white_tris is missing, (2) Garment Studio V1, (3) animation
fluidity audit tools ("lady Sofia should move fluid like the elder").

**Status: local only.** Nothing is committed or pushed; the brief approves no pushes. Everything here was run on
synthetic files. No character GLB (Sofia, the elders, the 76 builds) is in this container.

Full suite: **339 passed**, 0 failed, 0 skipped (`pytest_full.txt`). That is 287 before V9.7 plus 52 new tests. The
Khronos validator tests ran.

## Item 1: the "missing modules" (EDON_V9_7_KIT.zip)

**Reproduced.** The V9.6 council zip held only files that were new or changed in V9.6. Run on its own:
- `white_tris.py` stops with `No module named 'edon_textures'`;
- `finger_donor.py` stops with `No module named 'edon_fit_rig'`.

See `tests/test_kit_v97.py::test_v96_zip_layout_without_the_old_modules_fails_like_sigma` and
`item1_kit/pytest_before_kit.txt`.

**Supplied: `EDON_V9_7_KIT.zip`, 18 files** (sha256 in `item1_kit/kit_sha256.txt`; manifest in `item1_kit/KIT.json`).
- **The five tools:** white_tris, finger_donor, fluidity_audit, fluidity_fix, garment_studio.
- **The edon_textures command.**
- **Every module these import:** edon_textures, edon_fit_rig, edon_gltf_fix, edon_uv_cover, edon_anim, edon_garment.
  The import closure is read from the source, including imports inside functions.
- **The kit tool itself:** `edon_kit.py`, with its self-test `kit_selftest.py` and five synthetic fixture modules.

Outside packages: numpy (always), scipy and Pillow (only some functions).

**Check, from a clean extraction:**
`python3 -I edon_studio/edon_kit.py check EDON_V9_7_KIT.zip --selftest` gives **PASS**:
- 0 files changed and no import gaps;
- every tool starts alone with `python3 -I` in an empty folder;
- self-test 5/5. white_tris finds its 1 near-white triangle on a seam. finger_donor goes 0 → 15 finger joints per
  side. fluidity_audit calls plain against continuous correctly. fluidity_fix writes a gated repair. garment_studio
  passes clean trousers and fails a poke.

See `item1_kit/kit_check.txt`.

**Found and fixed.** Run directly as `python3 -I edon_studio/edon_textures.py`, the module stopped on
`No module named 'edon_gltf_fix'`. On Python 3.11+, `-I` keeps the script's folder off the import path. It worked
through `run_edon.sh` and when imported by white_tris, so the suite never saw it.
`test_each_kit_tool_starts_alone_with_isolated_python[edon_textures.py]` failed before the one-line fix and passes now.

**On Sigma's side:** unzip into an empty folder, then from that folder run:
```
python3 -I edon_studio/edon_kit.py doctor
python3 -I edon_studio/acceptance/white_tris.py MODEL.glb --json white.json
```
The first prints the Python and package versions and imports every module. The second needs no other files.

## Item 3: fluidity (Sofia against the elder)

**What the records say.** V9.3 `results_38_characters.json` covers the full-resolution masters:
- Boricua Sofia's rig kept **plain** top-4 (screen 40 plain against 39 continuous);
- both elders kept **continuous** (Elderly Man Guayabera 38/38, Elderly Female 40/40).

Plain top-4 switches a bone off in one step where a fifth bone overtakes the fourth. The V9.3 notes found those jumps
show on low-poly meshes. `rig_results_4300.json` does not record which mode the 4,300 builds kept. **That plain-top-4
jumps cause Sofia's stiffness is a hypothesis.** It is UNVERIFIED until the tools below run on her file.

**Built:**
- **`edon_studio/edon_anim.py`:** numpy glTF animation sampling and skinning by the spec. LINEAR rotation uses
  shortest-path slerp, STEP holds, CUBICSPLINE uses Hermite tangents. The rest pose reproduces the bind pose to 1e-5.
- **`acceptance/fluidity_audit.py audit RIG.glb`** measures three things.
  - Curves: sign flips, STEP channels, keys per second, kinks at keys, how smooth the hand, foot, head and pelvis paths
    are (LDLJ), the loop gap and bone stretch.
  - Skin: weight steps across edges, top-4 drops against the bone's own slope (plain-like / continuous-like /
    unclear), UV-seam weight mismatches, and the blend width per hinge.
  - Deformation in every clip: stretch, folded triangles, how much of the bending the sharpest 1% of edges carry, and
    transform disagreement across edges.
- **`fluidity_audit.py compare A.glb B.glb`** checks whether clips with the same name have the same rotation curves,
  then ranks where A is worse.
- **`acceptance/fluidity_fix.py RIG.glb OUT.glb`:** a gated repair. It relaxes the weights near plain top-4 drops,
  then re-cuts them with continuous top-4. Rigid vertices and finger vertices are left alone. Only weight bytes
  change. It tries 3 band sizes and writes the best one only if every gate passes. The gates are: fewer or smaller
  jumps, no deformation metric worse by more than 1% in any clip, no extra folded or over-stretched triangles, the rest
  pose unchanged, and no byte outside the weights changed.

**Measured on synthetic rigs** (a 1.2 m tube on six bones; files in `item3_fluidity/`):
- **Defects.** Each injected defect raises its own flag; the clean rig raises none (`defect_matrix.json`). The
  defects: sign flips, STEP, 4 keys per second, 3° key jitter, an 8° loop pop, 10% bone stretch, a seam mismatch and
  rigid hinges (the rigid rig folds 20 triangles, sharpest crease 166.8°).
- **Same curves, different skin** (`compare_plain_vs_continuous.json`). Compare reports "1 of 1 clips with the same
  name have the same rotation curves: what differs is the skin and the mesh". The plain rig is ranked worse on:
  - top-4 drops of 0.05 or more: 128 against 0;
  - jump ratio: 3.26 against 0.48;
  - sharpest crease: 27.9° against 8.1°;
  - share of bending on the sharpest 1% of edges: 0.24 against 0.09.
- **The top-4 call** (`top4_calibration_grid.json`, 16 densities × blend widths).
  - Continuous is called continuous-like 16 of 16 times; the largest median ratio is 0.755, against the plain
    threshold of 1.6.
  - Plain is called plain-like 7 times, unclear 4 times and continuous-like 5 times. The continuous-like calls are on
    coarse meshes or narrow blends, where the drop is no larger than one edge of slope, so the two cuts look alike.
- **The repair** (`fix_grid.json`). It PASSES on 4 of 7 plain rigs, the ones with large drops. Transform disagreement
  (p99):

  | before | after | continuous reference |
  |---|---|---|
  | 0.63 | 0.38 | 0.27 |
  | 0.92 | 0.45 | 0.32 |
  | 0.77 | 0.52 | 0.26 |
  | 1.03 | 0.50 | 0.34 |

  It REFUSES the other 3 and writes nothing: on those, some metric got worse. Khronos on a repaired rig: 0 errors,
  0 warnings.

**What Sigma runs next** (file names stay local):
```
python3 -I edon_studio/acceptance/fluidity_audit.py compare SOFIA_4300.glb ELDER_4300.glb --names Sofia,Elder --json sofia_vs_elder.json
python3 -I edon_studio/acceptance/fluidity_fix.py SOFIA_4300.glb SOFIA_4300_fluid.glb --json sofia_fix.json
python3 -I edon_studio/acceptance/fluidity_audit.py compare SOFIA_4300_fluid.glb ELDER_4300.glb --names Sofia-fixed,Elder --json after.json
```
A repaired file still needs the deformation screen and a human look before it replaces anything.

The cleaner fix, if Blender and Sofia's static 4,300 source are at hand, is to re-rig her with
`rig_batch.py --top4 continuous`.

## Item 2: Garment Studio V1

**Built:** `edon_studio/edon_garment.py`, with `acceptance/garment_studio.py fit | variant | swatch`. It covers the
clothes rules of `v96_council/lane4_preset_cast_spec.md`.
- **Weights** come from the body's nearest surface point, are relaxed along the garment, and are cut with continuous
  top-4.
- **Poke-through** is measured at rest and in every sampled pose of every clip, with body and garment both skinned.
- **`--cull`** deletes body faces under the garment interior.
- **Hems** must be closed loops of at least 12 vertices; with `--source`, each must lie within 0.5% of the height of a
  source hem.
- **Knees:** where the garment covers a knee, at least 108 triangles and at least 3 vertex rings. The ring count
  approximates edge loops.
- **Names:** "GTA_SA" anywhere in the output, or in its file name, fails.
- **Output:** the body plus the garment as a second mesh node on the same skin, with its materials and textures.
- **`variant`** swaps the garment's base-colour PNG. Every vertex, index and weight byte is kept.

**Measured** (`item2_garment/garment_summary.json`; a leg tube on thigh_l/calf_l/foot_l, trousers cut from it):

| case | result | why |
|---|---|---|
| clean trousers, `--cull` | PASS | 0 pokes at rest and in poses, hems 16/16 closed, knee 128 triangles / 5 rings, 1,024 body faces culled |
| 1 cm inward patch | FAIL | 25 body vertices poke out at rest and in poses |
| same patch, `--cull` | PASS | the faces under it are culled |
| coarse leg (25 rings) | FAIL | knee 64 triangles (rule: 108) |
| 2 mm tight trousers on a 13-ring leg | FAIL | 57 vertices poke in poses (none at rest) |
| hem 6 cm off the source | FAIL | `hems_match_source` |
| sleeveless shirt on the capsule figure | FAIL | its arm capsules pierce the shirt (75 pokes); the cut is jagged (2 open hems, a 3-vertex hole) |

Khronos (`khronos_clean_fit.txt`):
- clean fit: 0 errors, 0 warnings;
- texture variant: 0 errors, 0 warnings, 1 info (the garment's first material is left unused);
- capsule fit: 0 errors, 0 warnings.

Validation found one bug: zero-length garment normals. They are now replaced before writing.

**Not in V1:**
- cloth simulation;
- automatic re-fitting to remove pokes (V1 measures and culls);
- gutter dilation (`edon_textures --dilate-gutters` is still to build);
- a check that UV seams sit on side and inner edges;
- identity cards.

No real garment was run on a real character here, because there are none in this container.

## Sigma's status lines (not verified here)
- **"VERIFY PASS 76/76":** reported only. Please send the `verify.json` from `edon_transfer.py` to record it.
- **"Finger rescue: 53/76 aligned variant":** Sigma's run, not reproduced here.
- **"Tri cap dropped":** unclear. No code default was changed for it here.

## Open question
Which elder is the reference: Elderly Female (e5a9ce0d) or Elderly Man Guayabera (909f751f)? Both kept continuous top-4
at V9.3, and compare works with either.

## Files
New:
- `edon_studio/edon_anim.py`, `edon_garment.py`, `edon_kit.py`, `kit_selftest.py`;
- `acceptance/fluidity_audit.py`, `fluidity_fix.py`, `garment_studio.py`;
- tests: `test_kit_v97.py`, `test_fluidity_v97.py`, `test_fluidity_fix_v97.py`, `test_garment_v97.py`;
- fixtures: `anim_synth.py`, `garment_synth.py`, `tex_synth.py`, `finger_synth.py`. The last two were moved out of the
  V9.6 tests so the kit can ship them.

Changed:
- `edon_textures.py`: the import-path line;
- `tests/test_decimate_v96.py` and `tests/test_finger_donor_v96.py`: they import the moved fixtures.
