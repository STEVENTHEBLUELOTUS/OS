# Edon 3-D Labs & Studio — V9.5: texture downscale for the PS2 look (2026-12-11)

Plan item: `CLAUDE_CODE_NEXT_V9_1_4.md` item 1 ("Texture downscale for the PS2 look") and CLAUDE.md next work 2
("texture size + NEAREST samplers for game builds").

## Base
- Branch `claude/edon-runner-packager-setup-u9923k`, HEAD `9e5c24d` (V9.4 evidence). The branch has moved past
  the v9.1.4 plan: the v9.1.3/v9.1.4 patches (skeleton profiles, pure-Python `decimate`) are not on it, and
  decimation is now Blender's Fix #11. So the cap is a standalone `textures` command that runs on any GLB,
  including a Fix #11 output, rather than a `--max-texture` flag on the old `decimate`.
- Suite on the base, re-run here: **216 passed, 15 skipped** (all 15 need Blender). With scipy missing the
  limb-census test fails (1 failed, 182 passed, 25 skipped) until `pip install scipy` and the Node validators
  are installed. 216 + 15 = 231, matching the V9.4 README's "231 passed" (that run had Blender).

## Added
- `edon_studio/edon_textures.py` (stdlib only):
  - `png_decode` — PNG to 8-bit samples: grey, grey+alpha, RGB, RGBA, palette (+tRNS), 1–16 bit, all five row
    filters. Adam7 interlaced PNGs are refused with a reason (Pillow handles them).
  - `box_downscale` — area average; non-integer factors still cover every source pixel; round half up.
  - `png_encode` — 8-bit PNG, Up filter, zlib 9.
  - `downscale_glb_textures(data, max_texture, use_pillow=None, nearest=False)` — caps every embedded image
    (bufferView or data URI) at `max_texture` on the longer side, aspect kept, output PNG. Geometry views
    keep their bytes and accessors are unchanged; buffer 0 is re-laid 4-byte aligned. Images under the cap
    are left byte-identical. External image files and external buffers are reported, not touched.
  - `--nearest` sets every sampler to magFilter 9728 / minFilter 9984 and gives textures without a sampler one.
  - Pillow is optional. With it: JPEG/PNG decode and `Image.BOX` resize. Without it: PNG via the stdlib
    path; JPEG is left as it was and the report says `textures_resized: false` with the reason.
- Runner: `./run_edon.sh textures IN.glb OUT.glb --max-texture 256|512 [--nearest] [--no-pillow] [--report R]`.
  Refuses to overwrite its input (exit 2). Exit 3 when any over-cap image could not be resized; the GLB and
  report are still written. Report: per-image size/bytes before and after, method, reason; input/output SHA-256.
- `edon_studio/tests/test_textures_v95.py` — 20 tests, written first; they failed with
  `ModuleNotFoundError: No module named 'edon_textures'` (`docs/evidence/v95_textures/pytest_before_fix.txt`).

## Verified (this container: Python 3.13, Pillow 13.0 installed for cross-checks, Node 22, no Blender)
- New tests: **20 passed**. Full suite: **236 passed, 15 skipped** (Blender) (`pytest_full_suite.txt`).
- Stdlib decoder output equals Pillow's on PNGs Pillow wrote with adaptive filters (L, LA, RGB, RGBA, palette+tRNS).
- Stdlib box filter vs Pillow `Image.BOX` on two 2048² → 256² textures: max difference 1 level, mean 0.02–0.03
  (rounding) (`stdlib_vs_pillow.txt`).
- Khronos validator on every output: **0 errors, 0 warnings** (`cli_run.txt`; the two UNUSED_OBJECT lines are
  infos from the test fixture, whose material uses only texture 0).

## Measured (synthetic, Meshy-shaped)
One quad with three 2048² textures (base colour JPEG q90, normal PNG, ORM PNG), built from a repo render
(`synthetic_meshy_shaped_measurements.json`, `cli_*_report.json`):

| Cap | Path | Time | GLB bytes | textures_resized |
|---|---|---|---|---|
| 256 | stdlib only | 4.8 s | 2,677,888 → 514,392 | false (JPEG kept, reason given) |
| 256 | Pillow | 0.2 s | 2,677,888 → 117,364 | true |
| 512 | stdlib only | 5.1 s | 2,677,888 → 654,264 | false (JPEG kept, reason given) |
| 512 | Pillow | 0.4 s | 2,677,888 → 379,044 | true |

Stdlib PNG decode of a 2048² RGBA noise PNG: 1.2 s; box filter to 256²: 0.4 s (desktop CPU).

## Not run / open
- **No real Meshy texture was measured.** Every Meshy file in Drive (the Dec 8 GLB, 39.5 MB, and the export
  zips, 70–105 MB) is over the 10 MB limit of the Drive connector used here, and the V9.1.4 zip (28 MB, with
  patch 0002 and `decimate_158c8f_reports.json`) could not be downloaded either. The byte savings above are on
  synthetic textures, which compress far better than real ones; real numbers will differ.
- **Not timed on the phone.** Pure-Python PNG decode will be several times slower in Pydroid than on this CPU.
- Most Meshy base-colour textures are JPEG: on a device without Pillow they stay 2048² and the command exits 3.
  Pillow is the one optional dependency that makes the cap complete.
- Box filter averages stored sRGB values (no linear-light conversion, no alpha premultiply); for normal maps the
  averaged vectors are not renormalised. Fine for the PS2 look; noted in case a sharper result is wanted.
- Not tested inside Godot or Blender.

## On-device check (one Meshy GLB)
```
cd edon_studio
./run_edon.sh textures /path/Meshy_char.glb build/Meshy_char_256.glb --max-texture 256 --nearest
node tools/node/validate.mjs build/Meshy_char_256.glb      # target errors 0
```
The report `build/Meshy_char_256.textures.json` lists every image's size and bytes before and after.

## Verified on real Meshy characters (Ezra, Claude Code, 2026-12-12)
Applied on top of `c3f4125`. In this container (Blender 4.0.2, Pillow, Node validators): the 20 new tests pass,
full suite **257 passed** (no skips). Then run on five real rigged Meshy characters at 256 and 512 with
`--nearest` (`evidence/v95_textures/real_meshy_measurements.json`): every image was 2048² or 4096² (PNG and JPEG),
every run resized all of them with Pillow (exit 0) in 0.3 to 3.0 s, and Khronos reads 0 errors, 0 warnings on all
10 outputs.

| File | Before | 256 | 512 |
|---|---:|---:|---:|
| Leather Jacket Female (full-res rig, 43 clips) | 7,631,920 | 3,552,460 | 3,805,484 |
| Teal Shirt Male A-pose (full-res rig) | 40,478,480 | 3,485,708 | 4,063,856 |
| big5 (100k-triangle rig) | 46,882,080 | 8,993,220 | 9,639,852 |
| 9acb89cd (Fix #11 4,300 rig) | 6,942,960 | 3,069,768 | 3,352,288 |
| Leo Plaid Cargo (404,630 triangles, 68 clips) | 53,587,188 | 31,865,128 | 32,368,060 |

Leo stays large because its geometry and 68 clips, not its textures, are most of the file. Rendered
(`evidence/v95_textures/teal_a_pose_full_vs_256_nearest.jpg`): at full-body distance 256 NEAREST is close to the
4096 original; the face close-up shows the PS2 pixel blocks and a light streak at the hairline, where the box
filter averages across texture-atlas island edges (no edge padding). 512 is the safer cap for faces.
