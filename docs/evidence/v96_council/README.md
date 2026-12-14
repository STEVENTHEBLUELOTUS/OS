# V9.6 — Sigma council brief 2026-12-13, Ezra's four lanes

Brief (relayed by Steven): Steven graded 70%. Bodies and variation are mastered; face sculpting, hands and clothes
are next; keep and refine the buck-teeth bowl-cut concept. Plaza de la Salsa is Sigma's scene and Mon Frere verifies it;
**no plaza file was opened or edited here.** Ezra's lanes: (1) get the 76 game GLBs onto Sigma's disk, (2) a
seam-aware decimator for big3's hands, neck and knees, (3) a repair plan for finger weights (0/76) compared with the
preset 30/30 donor, (4) face, hands and clothes specs for the preset cast. "No verified without bytes" applies
throughout: every number below was measured from a file in this folder, or it is labelled.

Suite: **287 passed** (`pytest_final.txt`; the V9.5 baseline here was 257). Added: 12 transfer, 11 decimation
and 7 finger-donor tests. Khronos validator: `errors 0 warnings 0` on the donor tool's output.

## Lane 1 — the 76 GLBs to Sigma (`lane1_transfer/`)

`edon_transfer.py` is one stdlib file that runs in Pydroid 3, in Sigma's sandbox, or in any Python 3.8+. On the
phone it checks the delivered zip against the delivery record (121,629,886 bytes, SHA-256 `b2a282e7...c913`, and every
member's CRC) and repacks it into parts under 24 MiB. In Sigma's sandbox it rebuilds the 76 GLBs and checks each one:
SHA-256, size, GLB header, triangles, 65 joints and 43 clips, against the delivery manifest built into the script.
That manifest is byte-identical to the delivered `MANIFEST.csv`. The steps for Steven are in
**`lane1_transfer/STEVEN_STEPS.md`**. Verified here: 12 tests and a full-scale dry run (6 parts, 4.2 s).
**Not verified:** the real zip, which is not on this machine. Lane 1 is done when Sigma prints `VERIFY PASS: 76 of 76`.

Also found in the delivery manifest: 8 of the 38 "12-12 uploads" match an original in master triangles and vertices
(within 5) and in their 4,300 results. For example, big_1211_1 matches 0a646a6c and big2 matches 909f751f. That makes
about 68 distinct designs, not 76. This is UNVERIFIED as geometry (no bytes here), so compare the SHA-256 of the
masters before counting them as two characters.

## Lane 2 — joint zones and UV seams in the decimator (`lane2_seams_zones/`)

Files: `edon_joint_zones.py`, `edon_region_alloc.zone_goals`, `edon_uv_cover.py`,
`acceptance/blender_region_decimate.py` (V9.6 flags), `acceptance/white_tris.py`, `tests/seam_synth.py` (the
fixture), `tests/test_decimate_v96.py`.

**Joint zones (`--joint-zones on`, the new default; `off` keeps V9.5).** The finder works on the source, in the
planner frame, with no template. It finds the hands (the last 13% of the height along each traced arm), the neck (the
narrowest central run above the armpits) and the knees (midway from hip to ankle). The body goal is then split: each
hand gets 4.9% of the budget (at least 60 triangles), the neck and each knee 2.5% (at least 24). A zone never gets
less than a uniform collapse would leave it, all zones together take at most 45% of the body goal, and every zone
collapses on its own with welded borders. Gate `zones`: each zone reaches its goal or keeps everything it has.

| synthetic figure, budget | mode | hand triangles l/r | fingers separate (runs at mid-finger) | zones gate |
|---|---|---|---|---|
| seam figure 65,312 tris, 4,300 | V9.5 (`off off`) | 111 / 111 | 4 / 4 | — |
| same | zones on | **139 / 140** (zone 212 / 211) | 4 / 4 | pass |
| hem figure 65,312 tris, 4,300 | V9.5 | 109 / 111 | 4 / 4 | — |
| same | zones + guard | **162 / 161** (zone 211 / 212) | 4 / 4 | pass |
| small hem figure 24k tris, 2,400 (pytest) | V9.5 | 158 / 160 | 4 / 4 | — |
| same | default (zones on) | **288 / 288** (zone 366 / 366) | 4 / 4 | pass |

The zone finder lands within 3% of the height of the synthetic figure's real knee, wrist and neck joints (test). On
the rig-fit figure, the 3,000-triangle run passed every gate, zones included (`fitrig_fig_3000_report.json`: 2,940 triangles).
**Not run on big3:** its source is not here. Command once its static GLB is on disk:
`blender -b --factory-startup --python acceptance/blender_region_decimate.py -- big3_static.glb big3_4300.glb big3_rep.json --budget 4300`
(or `acceptance/decimate_fit.py` to raise the budget until every gate passes). Then run `rig_batch`, the limb
census and the screen. Big3's V9.5 hand chain was 10 / 14 vertices. The census gate is 3 today; raise it to 60 per
side. Nine of the 61 decimated rigs are under 60 today (`v95_new_characters/new_characters.json`,
`v94_fix11/rig_results_4300.json`).

**UV seams: the white-triangle claim was not reproduced, and the data says the decimator is probably not the
cause.** Measured on two synthetic figures:
- Blender's collapse keeps every triangle's UVs inside one island: its loop UVs are interpolated only between equal
  UVs. **0 triangles spanned two atlas cells in all 8 runs that produced a mesh.**
- `edon_uv_cover` rasterizes the source's islands at 512 (the shipped texture size, 1 texel of bleed) and counts
  result triangles with ≥ 20% of their interior on the gutter. V9.5 gave **0 on all three figures**, including
  sawtooth hem seams built to provoke it. Guard gave 5 at 4,300 (0.035% of the surface area), zones + guard 0 (0.019%),
  and every 2,400 run gave 0.
- What the collapse does instead is shrink islands: their borders are pulled inward. Median UV area kept is
  0.96-0.99, but the worst island keeps 0.10-0.40 (`island_uv_area_kept.json`). That shows as smeared texture, not white.
- **lock** (seam vertices weight 0) failed every run, and honestly: the seam figure at 4,300 (11.75% of its vertices
  on seams) and the small hem figure at 2,400. A closed 4,300-triangle mesh has about 2,150 vertex positions (Euler:
  V ≈ F / 2); the seam figure has 3,033 seam vertices. Nothing is lowered. **guard** (weight 0.001 × factor 1000: seams are collapsed last) is
  feasible. It cuts the islands that lose more than half their area from 6 to 2, but changes little else at 4,300. So `--uv-seams` stays `off` by default. `guard` and `lock` are opt-in.

Re-running is not byte-deterministic (`determinism.json`). Four runs of the same command on the same input gave
PASS, 4,250 triangles and identical region counts every time, but four different SHA-256 values (V9.5 path, flags
off). When re-running the Blender stage, compare counts and gates, never hashes. Delivered files are checked by
their own hashes (Lane 1).

Likelier cause, to be checked on big3's bytes: the texture cap. A 2048 → 512 box filter, and the mipmaps of
`NEAREST_MIPMAP_NEAREST`, mix gutter colour into the texels along island borders. A light gutter then shows as pale
seams. **`acceptance/white_tris.py`** counts this from bytes, no render needed. It finds triangles whose UV footprint
samples near-white texels, splits them into on-seam and interior, and reports the gutter's mean colour. Run it on
big3's 4,300 build and on its master. Then swap the textures (master texture on the 4,300 mesh) to tell the mesh
from the texture. If the texture is the cause, the fix is to dilate island colours into the gutter before shrinking
(spec in Lane 4; not built).

## Lane 3 — finger weights (`lane3_fingers/`)

Why 0/76: `edon_fit_rig.rigid_low_poly_hands(below=3000)` folds every finger weight into the hand bone when a hand
has under 3,000 dominant vertices. That makes every 4,300 build a mitten by design. This follows from the code path;
the 76 files themselves were not checked here (not on disk).

**`acceptance/finger_donor.py DONOR.glb TARGET.glb OUT.glb REPORT.json`**:
- It finds hand vertices: mostly hand and finger weight, and within 0.6% of the height of the donor surface. It
  gives them the donor's hand and finger weights at the nearest surface point (barycentric) and keeps the wrist blend.
- It writes only the JOINTS_0 / WEIGHTS_0 bytes. Every other byte of the GLB is identical, and the report checks it.
- It refuses when the two skeletons disagree by more than 2% of the height at the hand or fingers.
- Gates: weighted non-leaf finger joints after ≥ the donor's count, cross-finger bleed ≤ 2%, and the byte check.

Measured on synthetic rigs (7 tests):
- Five boxed fingers per side: 0 → **15 / 15 per side (30/30)**, 0 bleed, cuff vertices 3 cm off the donor surface keep
  their weights, forearm bytes unchanged, Khronos 0/0.
- Real `edon_fit_rig.build` output (mitten rig vs `rigid_hands_below=0` rig of the same figure): 0 → 1 / 1. That
  equals the donor, because the synthetic template has one finger chain. A skeleton shifted by 10 cm writes nothing (exit 3).

**Repair plan for the 76** (in order; Sigma's sandbox once Lane 1 lands):
1. Re-decimate with zones (Lane 2). The fingers came off because the hands were rebuilt from too few triangles, and
   finger weights on 10-vertex hands would tear in the curl clips. That is the reason the fold exists.
2. Rig as now, with `rigid_hands_below=0` where the hand zone has ≥ 60 vertices per side.
3. `finger_donor.py MASTER_rig.glb BUILD_4300.glb ...` with the character's own full-resolution rig as donor. The
   masters and builds come from the same static source, so the frames should agree, and the tool checks it.
4. Khronos, then the screen. Keep the finger build only if the screen is no worse than the mitten build.

**Per-character donor vs Sigma's preset 30/30 donor.** The preset donor copies weights by vertex ID from one fully
weighted base. That is exact and 30/30 by construction, but only while every preset keeps the base topology:
decimation or re-sculpting breaks the IDs. The per-character donor works for any Meshy character, but it can only
give back what the master has. The V9.4 high-res rigs carry 11-28 of 40 finger joints (leaves included), and fused
Meshy fingers cap it. Recommendation:
- Presets: Sigma's vertex-ID donor. Use `finger_donor.py` as the independent check (count, bleed, untouched bytes).
- Meshy builds: the per-character master. Where a master has fused fingers, the preset hand as donor needs a
  hand-alignment step first. That is not built; Lane 4 has the spec.

## Lane 4 — preset cast specs (`lane4_preset_cast_spec.md`)

Face, hands and clothes, each with gates measured by tools in this repo, and the buck-teeth bowl-cut kept and
refined. **No preset-cast bytes are on this machine, so every number there is a target, not a measurement.**

Update from Sigma, 2026-12-14 (reported, not verified here; neither name is in this repo's manifests): Jay's
identity drift is fixed and the redhead is a separate character. Lanes for modeled clothes, hair and teeth are
launched, and an identity audit is running. The spec now gives those lanes' acceptance targets (section 4) and
identity cards for the audit (section 5): provenance by SHA-256, hair colour and skin tone from texels, silhouettes,
signature features, and a separation check between cards.

## Not run / open
- The 76 GLBs, big3's source, the masters, the production template `UAL_65_Production_Template.glb` and the V9.2
  QA overlay (`edon_v92_qa.py`, so no deformation screen) are not on this machine. No phone and no Godot either.
- The white-triangle cause on big3 is open until `white_tris.py` runs on its bytes.
- Sigma's identity audit and the modeled clothes/hair/teeth lanes: Mon Frere checks them against the files (Jay's
  builds against Jay's master, the redhead's against the redhead's, then the two cards against each other).
- Gutter dilation for textures and the hand-alignment step for preset donors onto Meshy hands are specs, not code.

## Files
New: `edon_transfer.py`, `edon_joint_zones.py`, `edon_uv_cover.py`, `acceptance/white_tris.py`,
`acceptance/finger_donor.py`, `tests/seam_synth.py`, `tests/test_transfer_v95.py`, `tests/test_decimate_v96.py`,
`tests/test_finger_donor_v96.py`, this folder. Changed: `edon_region_alloc.py` (zone_goals, appended),
`acceptance/blender_region_decimate.py` (V9.6 flags, zones, UV seam modes and metrics; `--uv-seams off --joint-zones off`
is the V9.5 path), `CLAUDE.md` (pointers).
Reproduce a Lane 2 run, from `edon_studio/` (W = any empty folder):
`python3 -c "import sys, json; sys.path[:0]=['tests','.']; import seam_synth as s; g,i=s.character(hems=(0.5,4,3)); open('W/hem_fig.glb','wb').write(g); open('W/hem_fig_info.json','w').write(json.dumps(i))"`, then
`FIG=hem_fig python3 ../docs/evidence/v96_council/lane2_seams_zones/run_mode.py W NAME 4300 --uv-seams off --joint-zones off`
(the figure without hems is `s.character()`, saved as `seam_fig`).
