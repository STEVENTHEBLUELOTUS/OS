# V9.9: Council handoff v2, gutter dilation against the white triangles (Ezra, 2026-12-16)

**Status: local only.** Two local commits on `claude/edon-runner-packager-setup-u9923k`: 520027c (gutter
dilation) and the texture swap on top of it. They sit on V9.8 (ff5fc51) and V9.7 (b6682c6). None of these is pushed:
no push is approved ("No pushes without Steven").

**Proof on Edon's own files: none yet.** No real Meshy file is in this session.
- **Fixtures.** Everything about big3 comes from fixtures built in code (SYNTHETIC). They show the mechanism and the
  fix, not big3's numbers. They are test data, not training data.
- **Two real public models.** Two CC0 Khronos sample models, not Meshy files, show the code on real atlases (section
  "Real files").

## The handoff, checked
- **`Council_handoff_v2.zip`:** VERIFIED. `MANIFEST_SHA256.json` lists 28 files. All 28 match by byte count and
  SHA-256, and the zip holds nothing else.
- **`Council_handoff_zip.zip` (v1):** the same files minus the training V9 report, with an older HANDOFF and
  manifest. v2 replaces it.
- **The 19 grade zips (1,240,992,455 bytes):** listed by path and SHA-256 only. Neither upload holds any of them.
- **Ezra's lane:** "V9.8 real-file run + gutter dilation; WeightNet/garment integration; PINO Torch/PennyLane parity
  gate on real chaos rows before Kaggle. No pushes without Steven."
  - Gutter dilation ran here.
  - The other three need files that are not in the uploads. The last section names them.

## What was wrong
The cause comes from V9.6 lane 2, on synthetic files: big3's white triangles point at the texture cap, not the
collapse.
- **The cap's box filter mixes in the gutter.** It averages each UV island's border texels with the gutter, the
  texels no triangle covers. Meshy atlases leave the gutter white.
- **The result is a pale rim.** After a 2048 → 512 cap, the triangles along island borders sample a washed-out rim.
- **The mipmaps do it again.** The studio's minFilter 9984 (NEAREST_MIPMAP_NEAREST) samples mip levels the engine
  builds from the capped image by box-filtering it again.

**Reproduced on the old code (ff5fc51).** Fixture: a 256 × 256 white atlas with two light islands of 24 × 24 texels,
one quad per texel. At full size, 0 of its 2,304 triangles are near-white. The plain 256 → 32 cap turns **188** of
them near-white (`white_tris.py`).

## The fix: `edon_textures` gutter dilation
Before filtering, the gutter is filled from the islands. Sigma's facade atlas used the same idea ("edge-extended
padding against mip bleed").
1. **Coverage.** The islands come from the GLB's own UVs: every primitive that samples the image
   (`edon_uv_cover.coverage_mask`, which now also handles non-square images).
   - Seeds are texel centres inside a triangle.
   - Kept texels are the seeds plus the corner texels of thin triangles. Kept texels never change; only seeds feed
     the fill.
2. **Rings.** Each pass sets every unfilled gutter texel that has filled 4-neighbours to their mean. The ring is
   min(64, max(8, 4 × the shrink factor)) source texels deep. At 2048 → 512 that is 16 texels, so 4 texels survive
   the cap: the lane-4 spec's "≥ 4 texels at 512 (16 at 2048)".
3. **The rest.** The remaining gutter gets the islands' mean colour, so no white is left to bleed at any mip level.
4. **Then the V9.5 filter.** The same box filter runs as before. Island texels are never changed (tested, RGBA
   included).

**Skipped where dilation would be wrong.** The report gives the reason, and a skipped image gets the V9.5 bytes:
- UVs outside 0-1 (a tiling texture has no gutter);
- `KHR_texture_transform` on a texture that samples the image;
- any material extension slot samples the image (only the five core slots are understood);
- no primitive samples the image, or a primitive that samples it is not triangles or has no readable UVs;
- no numpy;
- no gutter, or no texel centre under a triangle;
- the cap does not filter the image (already at or under the cap).

**Defaults and rollback.** These follow the V9.8 pattern: the new behaviour is the command-line default, and the
old bytes stay one flag away.
- **Python API:** `downscale_glb_textures(..., gutter="off")` is the default, giving the V9.5 bytes.
- **Command line and runner:** `--gutter auto` is the default, in `edon_textures.py` and in
  `./run_edon.sh textures`.
- **Rollback:** `--gutter off`. VERIFIED byte for byte against ff5fc51's module, on both the Pillow and the stdlib
  path (`measurements/gutter_off_byte_identity.txt`).
- **Nothing delivered is overwritten.** The tool writes a new file and leaves the 76 delivered builds and masters as
  they are.
- **Steven's call:** if the cap's command-line default should stay V9.5 until a real-file grade, change one word
  (`default="auto"` to `"off"` in both parsers).

## Before / after (SYNTHETIC)
**Near-white triangles** (`white_tris.py`; `measurements/gutter_fixture_and_atlas.json`):

| File | Source | Plain cap (`--gutter off`) | Gutter dilation (default) |
|---|---|---|---|
| Fixture, 256 → 32, 2,304 triangles | 0 | **188** | **0** |
| Atlas, 2048 → 512, 12 islands, 4,376 triangles | 0 | 0 | 0 |

**Rim lightening** (`measurements/rim_deviation.json`). For each output texel that holds island texels: its colour
distance from that island's colour, as the maximum over channels, 0-255.

| File | Measure | Plain cap | Gutter dilation |
|---|---|---|---|
| Fixture | worst texel | 133 | 32 |
| Fixture | texels over 8 | 24 of 32 | 10 of 32 |
| Fixture | mean | 54.69 | 5.97 |
| 2048 atlas | worst texel | 119 | 9 |
| 2048 atlas | texels over 8 | 2,082 of 38,809 | 46 of 38,809 |
| 2048 atlas | mean | 3.33 | 0.04 |

- **The 2048 atlas has no white triangles even with the plain cap.** Its islands are 150-300 texels wide, so every
  triangle still samples mostly island colour. The rim is there all the same.
- **The fixture keeps 32 because it has no padding at all.** The white corner texels on the islands' far edges are
  kept texels, by design.

**The mip chain** (`measurements/mip_chain.json`, `probes/probe_mips.py`). A simulated chain: level k is the capped
GLB box-filtered by 2^k. Godot's own mip import is not run: there is no Godot here.

| File | Level | Plain cap: near-white triangles | Gutter dilation |
|---|---|---|---|
| Fixture | 0 (32 px) | 188 | 0 |
| Fixture | 1 (16 px) | 0 | 0 |
| Fixture | 2 (8 px) | 432 | 0 |
| Fixture | 3 (4 px) | 2,304 (all) | 0 |
| 2048 atlas | 0-2 (512-128 px) | 0 | 0 |
| 2048 atlas | 3 (64 px) | 22 | 0 |
| 2048 atlas | 4 (32 px) | 125 | 0 |
| 2048 atlas | 5 (16 px) | 461 | 0 |
| 2048 atlas | 6 (8 px) | 802 | 0 |
| 2048 atlas | 7 (4 px) | 2,988 of 4,376 | 0 |

With dilation, no texel at any level is near-white: 0 at every level of both files. The fill is in the texture bytes,
so an engine's mip chain inherits it. The handoff rule "verify mipmaps on every texture import (default-false
trap)" still applies on the import side.

**Other measurements:**
- **Khronos validator:** errors 0, warnings 0 on all four outputs, fixture and atlas, off and on
  (`measurements/khronos.txt`).
- **Time:** 0.27 s on the 256² fixture, 32 rings; 4.56 s on the 2048² atlas, 16 rings.
- **Gutter share:** the gutter is 0.98 of the fixture and 0.86 of the atlas.

## The texture swap: big3's check without Blender
The delivered 4,300 builds are already capped at 512, so capping them again filters nothing. Until now a real
before/after needed the build from before its texture cap, or a new Blender decimation.

`acceptance/texture_swap.py` puts the master's full-resolution texture back on its build. It needs only stdlib and
the studio's own modules, no Blender: VERIFIED by running it with numpy blocked.
- **Pairing:** images pair by the material slot that samples them (material index and slot), or by `--map` index.
- **What changes:** only the paired images' bytes and mimeType. Every other bufferView keeps its bytes; the tool
  re-reads its output to check, and writes nothing if the check fails.
- **Refused, nothing written:** another aspect ratio (another atlas), two donor images for one target image,
  image bytes outside the GLB, or no image paired.

The swapped build answers V9.6's open question, mesh or texture. If the white triangles are gone with the master's
texture on the same mesh, the cap made them. The swapped build is also the input for the re-cap, plain and dilated
(runbook below).

**On the fixture** (the master is the 256² atlas, the build its plain cap):
- near-white triangles: build 188, master's texture on it 0, re-capped plain 188, re-capped dilated 0;
- the plain re-cap gives the build's image byte for byte;
- the geometry bufferViews are byte-identical.
- Khronos validator: errors 0, warnings 0 on the swapped build, its dilated re-cap and the two-image swap
  (`measurements/khronos_texture_swap.txt`).

## Real files: two CC0 public models (not Meshy)
**The models.** Both come from Khronos `glTF-Sample-Assets` and are CC0 1.0 ("Microsoft for Everything"):
- **BoomBox:** 6,036 triangles, four 2048² PNG images. One image serves both the metallic-roughness and occlusion
  slots.
- **Avocado:** 682 triangles, three 2048² PNG images.

**How they were handled.** Each was downloaded into its own folder and read only through the studio's tools with
`python3 -I`. They are not committed; their SHA-256 values are in `measurements/real_cc0_models.json`.
DamagedHelmet was deleted unused: its license chain includes CC BY-NC 4.0, which is not license-clean for a studio.

**Their gutters are not white,** unlike Meshy's. BoomBox's is grey (mean 0.30), Avocado's dark green.

**The probe** (`probes/probe_real_cc0.py`): the 2048 → 512 cap, plain and dilated, then the swap back.

**Border bleed** (`measurements/real_cc0_models.json`). Mixed cells are output texels whose 4 × 4 source cell holds
island and gutter texels both. Bleed is the distance (max over channels, 0-255) between such a texel and the mean of
its cell's island texels, which is what the triangles there should sample. It works whatever colour the gutter is.

| Model, image | Mixed cells | Plain: worst | Plain: over 32 | Plain: mean | Dilated: worst | Dilated: over 32 | Dilated: mean |
|---|---|---|---|---|---|---|---|
| Avocado, base colour | 2,421 | 40 | 5 | 1.93 | 8 | 0 | 0.78 |
| Avocado, metallic-roughness | 2,421 | 8 | 0 | 0.91 | 2 | 0 | 0.41 |
| Avocado, normal | 2,421 | 12 | 0 | 1.4 | 9 | 0 | 0.75 |
| BoomBox, base colour | 4,599 | 96 | 88 | 2.18 | 17 | 0 | 0.44 |
| BoomBox, occlusion + metallic-roughness | 4,599 | 207 | 206 | 6.43 | 48 | 9 | 0.98 |
| BoomBox, normal | 4,599 | 28 | 0 | 0.38 | 22 | 0 | 0.29 |
| BoomBox, emissive | 4,599 | 0 | 0 | 0.0 | 0 | 0 | 0.0 |

What the measurements show:
- **Islands are untouched.** Every output texel whose cell lies wholly inside an island is identical in both
  modes: 168,363 of 168,363 in each Avocado image, 142,320 of 142,320 in each BoomBox image.
- **Bleed drops in every image that had any.** BoomBox's packed occlusion map keeps 9 cells over 32, down from 206.
  The residual sits mostly where an island covers only a sliver of a cell. Of the BoomBox cells over 8 after
  dilation, 18 of 18 in the base colour and 35 of 52 in the packed map hold at most 4 of 16 island texels. There the
  ring fill, an average along the border, outweighs those few texels. About half of these cells (9 of 18, 25 of 52)
  also lie within 16 texels of a second island (`measurements/real_cc0_residual.json`,
  `probes/probe_real_residual.py`).
- **Near-white triangles are not the measure on these files.** Avocado: 0 source, 0 plain, 0 dilated. BoomBox has
  light parts of its own: 808 at full size, 684 after the plain cap, 736 after dilation. The plain cap greys light
  borders with its grey gutter, and dilation stays closer to the source. The near-white count tracks gutter bleed
  only when the gutter is white, as on Meshy atlases. Border bleed works for any gutter.
- **Time.** Dilation takes 4.2-5.8 s per 2048² image here. A whole file takes 16.6 s (Avocado) and 20.6 s (BoomBox)
  against 1.6 s and 2.3 s plain. A tablet will be slower. A one-pass nearest-island fill (scipy distance transform)
  could cut this; it is not built.
- **The swap.** `texture_swap.py` puts every full-resolution image back by material slot: 3 pairs on Avocado, 4 on
  BoomBox, where the shared image pairs once. The image bytes equal the source's, and every other view is
  byte-identical.
- **Khronos validator:** errors 0, warnings 0 on both sources and all six outputs (`measurements/khronos_real_cc0.txt`).
  The 5 hints per file (BUFFER_VIEW_TARGET_MISSING) are in the sources.
- **A validator wrapper fix.** `tools/node/validate.mjs` printed every non-error message as "W", so "warnings 0" sat
  above five "W" lines. It now prints E/W/I/H. The test `test_validator_lines_carry_the_real_severity` fails on the
  old label.

## Tests
- **`tests/test_gutter_v99.py`, 9 tests,** with the fixture in `tests/gutter_synth.py`. On ff5fc51: 8 failed,
  1 passed (`measurements/v99_tests_on_old_code.txt`). The one that passes is the reproduction: the plain cap turns
  188 border triangles white. The tests cover:
  - white triangles 188 → 0;
  - seed, kept and filled texel counts;
  - cells inside an island are the plain box average;
  - island texels never change;
  - each skip reason, after which the output is the plain cap;
  - off is the default, and a bad mode is refused;
  - the Pillow path;
  - the CLI and the runner.
- **`tests/test_texture_swap_v99.py`, 6 tests.** On 520027c they stop at collection: "No module named
  'texture_swap'" (`measurements/v99_swap_tests_on_old_code.txt`). The tests cover:
  - the master's texture on the build, 188 → 0;
  - the plain and dilated re-caps;
  - pairing by material slot when the image order differs;
  - refusal for another atlas, with nothing written;
  - `--map` for an unsampled image, and a target image paired twice refused;
  - usage;
  - the validator wrapper's severity labels: fails on the old wrapper, which printed the hints as "W".
- **Full suite:** 384 passed in 160 s, exit 0 (`pytest_full.txt`). It was 376 at 520027c and 383 at 37ecdfb, before
  the validator-label test. V9.8 had 367. The 17 new ones are the 9 gutter tests, the 7 in the swap file (6 for the
  tool, 1 for the validator labels) and the kit's isolated-start test for `texture_swap.py`.

## The kit for Sigma: EDON_V9_9_1_KIT.zip
See `kit/`: `kit_pack.txt` lists the files and `kit_sha256.txt` the zip's SHA-256 (`a1172c7c…aa3defd6`).

It replaces the first V9.9 kit (9.9, `1256207f…4534985`, 26 files), which went out in the first V9.9 backup without
the swap tool.
- **Contents:** the V9.8 kit plus two new files, `tests/gutter_synth.py` and the tool `acceptance/texture_swap.py`.
  The texture cap now also needs `edon_uv_cover.py` and `edon_fit_rig.py`. The import closure found both, and both
  were already in the kit.
- **New self-test checks:**
  - `gutter`: `edon_textures.py --gutter off` leaves 188 near-white triangles on the fixture, and the default
    leaves 0;
  - `texture_swap`: the big3 runbook on the fixture. Capped build 188, master's texture on it 0, re-capped with
    gutter dilation 0.
- **`check --selftest` from a clean extraction:** PASS, 27 files, 0 changed, no gaps, every tool starts alone,
  self-test 8/8 (`kit/kit_check.txt`).
- **`doctor`:** OK, kit 9.9.1, 25 of 25 modules import (`kit/kit_doctor.txt`).

## Runbook: big3's real file
Run from an extracted kit or `edon_studio/`. Ids and SHA-256 are from `docs/evidence/v95_new_characters/delivery_manifest.json`:
- **big3's 4,300 build:** `b9eb6bf0…7e433f0` (4,009,124 bytes, 4,246 triangles).
- **Its master:** `4e0fe066…590b68` (43,002,296 bytes, 100,000 triangles).

**1. Measure the files as delivered.** This is the V9.6 lane-2 check.
```
python3 -I edon_studio/acceptance/white_tris.py BIG3_4300.glb --json big3_4300_white.json
python3 -I edon_studio/acceptance/white_tris.py BIG3_MASTER.glb --json big3_master_white.json
```

**2. Mesh or texture: the master's texture on the build.** The delivered build is already capped at 512, so
capping it again filters nothing: the report would say "image not filtered".
```
python3 -I edon_studio/acceptance/texture_swap.py BIG3_MASTER.glb BIG3_4300.glb big3_4300_master_tex.glb --json big3_swap.json
python3 -I edon_studio/acceptance/white_tris.py big3_4300_master_tex.glb --json big3_swap_white.json
```
- **Refused for another aspect ratio:** it is another atlas. Use the build from before its cap.
- **Refused because no image paired** (the materials differ): pair them by index with `--map TARGET:DONOR`.
- **No white triangles with the master's texture:** the cap made them.

**3. Re-cap, plain and dilated.**
```
python3 -I edon_studio/edon_textures.py big3_4300_master_tex.glb big3_off.glb --max-texture 512 --nearest --gutter off
python3 -I edon_studio/edon_textures.py big3_4300_master_tex.glb big3_auto.glb --max-texture 512 --nearest
python3 -I edon_studio/acceptance/white_tris.py big3_off.glb --json big3_off_white.json
python3 -I edon_studio/acceptance/white_tris.py big3_auto.glb --json big3_auto_white.json
```
- **`big3_off` should come close to the delivered build's count.** It is the V9.5 cap again, on the master's
  texture.
- **`big3_auto` is the fix.** The decimated build from before its cap, if one was kept, can stand in for the
  swapped file.

**4. Read the reports.** `big3_auto.textures.json` holds a `gutter` entry per image: dilated with its counts, or
skipped with the reason. Steven's visual grade decides.

## Blocked: what to supply
None of these files is in the two uploads.
1. **V9.8 real-file run (Sofia's back, arms and shoulders).** The list is in
   `docs/evidence/v98_sofia_shoulders/README.md`, "What Steven or Sigma needs to supply":
   - Sofia's 4,300 build, id 6d900c15 (`69773d6c…8dc8403`);
   - her master (`f79e321e…186532d`);
   - one elder's 4,300 build: e5a9ce0d (`ba0abf1e…74e93187`) or 909f751f (`d9129f12…8c897676`). Which elder is
     still open;
   - `UAL_65_Production_Template.glb`;
   - the V9.2 QA overlay folder with `edon_v92_qa.py`;
   - any garment GLBs fitted to her.
2. **Gutter dilation on a real file (big3).** Only big3's 4,300 build and master (above). Both were delivered, and
   with the texture swap nothing else is needed.
3. **PINO Torch/PennyLane parity gate.**
   - **`IPMAN_PINO_2026-12-16_GRADE.zip`** (17,750 bytes, `d977dfd4…f8d073`). Its report lists `ipman_pino.py`,
     `torch_pennylane_kaggle.py`, `test_ipman_pino.py`, `run_real_audit.py` and `metrics.json`.
   - **`VIEWSKIT_PINO_2026-12-16_GRADE.zip`** (49,401 bytes, `32cea0bf…2c901`), for the endianness map.
   - **The real chaos rows** the audit reads: x = 7,018 × 39, y = 7,018 × 1. The report does not name their file
     (UNVERIFIED). `GPU_DATA_V2.zip` (155,353,651 bytes, `77706d36…5fea5`, lane gpu_training_2026-12-14) is the
     likely one.
   - torch and PennyLane come from PyPI, which this session reaches. The gate (NumPy vs PennyLane expectations within
     ~1e-6 on the same weights and rows; TT torch vs NumPy; the Taylor–Green residual ~0) can then run here on CPU,
     before any Kaggle commit.
4. **WeightNet/garment integration.** All of these come from the Kaggle Version 9 output, which this session cannot
   reach:
   - `metrics_v8_merged.json`;
   - the v7b WeightNet and garment_verts checkpoints it names (merged best: top4_mass 0.990041, bal_acc 0.888293);
   - the notebook code that builds their input features.

   The training V9 report says to load the best checkpoint per net from that file, never the newest.

## Files
- **Changed:**
  - `edon_studio/edon_textures.py`: gutter dilation, `--gutter off|auto`, a per-image `gutter` row in the report,
    and `relay_bin` (the BIN re-lay, shared with the swap tool; off still gives the V9.5 bytes, rechecked after
    this change);
  - `edon_studio/edon_uv_cover.py`: non-square masks and the `corners` switch, backward compatible;
  - `edon_studio/edon_studio_runner.py`: `textures --gutter`;
  - `edon_studio/edon_kit.py`: kit 9.9.1;
  - `edon_studio/kit_selftest.py`: the `gutter` and `texture_swap` checks;
  - `edon_studio/tests/test_kit_v97.py`: `texture_swap.py` starts alone with `python3 -I`;
  - `edon_studio/tools/node/validate.mjs`: message lines carry their real severity (E/W/I/H);
  - `CLAUDE.md`.
- **New:**
  - `edon_studio/acceptance/texture_swap.py`;
  - `edon_studio/tests/gutter_synth.py`;
  - `edon_studio/tests/test_gutter_v99.py`;
  - `edon_studio/tests/test_texture_swap_v99.py`;
  - this folder: `measurements/`, `probes/` (probe_gutter, probe_rim, probe_mips, probe_real_cc0,
    probe_real_residual), `kit/` and `pytest_full.txt`.
