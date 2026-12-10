# V9.4 — Fix #11 end to end, the shape gate, and Sigma's 12-09 packs

Date: 2026-12-10. Code: commits `cda482c` (Fix #11 from Sigma's design), `2b6fb62` (tiny islands, tangents),
`9bfc998` (shape gate and shape re-plan), `930a3a0` (two-triangle slack for the face landing). Suite: 231 passed.
Measured here; nothing typed in from a handoff without a check. Sources are Steven's 38 static characters
(13,093 to 1,272,992 triangles). Budgets: 4,300 (Sigma's era hero budget) and 2,400 (top of the NPC role budget).

## 1. What Fix #11 is now (Sigma's design plus five V9.4 additions)

Sigma's design is implemented as written (`edon_studio/edon_region_alloc.py`, `acceptance/blender_region_decimate.py`):
region classifier (face core, hair, body in a 1.75 m frame), density normalization to 12x the budget, the planner
(face margin 1.10, face share up to 50%, body floor 35%, waterfill), per-region collapse with locked seams, the
floor-aware re-plan, and the gates (islands, face with the flagged dense-regime rule, hard budget). Running it on
all 38 characters found five problems, each reproduced first and fixed with a test:

| Found on | Problem | Fix |
|---|---|---|
| SEIS 4349400e | 62,394 micro-cracks (vertices a micron apart) stalled the collapse at 25,084 triangles | weld at 1e-6 of the height before anything else |
| 906200e5, 1443b1db | the collapse removed a 3-face, 15 mm piece; the island gate failed | islands of at most 64 triangles are locked whole |
| 18 of 30 rigs | the decimated GLB dropped TANGENT; Khronos warned on every normal-mapped rig | tangents exported whenever a normal map is used |
| 1fab24, 10a2a406 | the three gates PASSED bodies whose limbs had fused (figure below) | **shape gate** and **shape re-plan** (section 2) |
| 1fab24 (raised body floor); 00ede9e9, 0f91004e at 2,400 | the face landed 1 under its goal (577 of 578); after that fix, 1 over the budget (2,401) | face searched to reach its goal; every plan keeps 2 triangles of slack |

![shape gate](shape_gate_overlays.png)

Front silhouettes against the source (grey kept, red lost, blue added). Left: 1fab24 in the first run. The
body was collapsed to its measured floor, where Blender's collapse has no safe moves left. The arms fused to
the torso, the legs fused together, and hands and shoes were lost, yet the budget, island and face gates all
passed. Right: 10a2a406. The legs webbed together from the crotch down at a 1,910-triangle body.

## 2. The shape gate (FLAGGED: a gate addition; nothing is lowered)

`limb_gap_check`: the front silhouette of the welded source and of the result, compared in the source's frame,
row by row below 1.42 m (the head has the face and hair gates). A source gap at least 1.5 cm wide (between the
legs, between arm and torso) may close over at most 5 cm of body height. A source part at least 2 cm wide may
vanish over at most 8 cm (about half a hand). Calibration, measured on the first 4,300 run in the source's frame:
the two fused bodies closed 59.9 cm and 16.8 cm. Every other body closed at most 3.3 cm (a filled thumb web, a
rounded crotch top) and lost at most 4.6 cm (fingertips). The overlays of all borderline cases were viewed.
An earlier version of this measurement rescaled each result to its own height; that shifted every row and is
pinned by a test.

When the gate fails, the body takes triangles from the face, never below the face gate plus the decimator
tolerance. The largest body is tried first, then a bisection toward the smallest body that passes (at most 4
tries). If even the largest body fails, the build fails. Measured:

| Source | First result | After the shape re-plan |
|---|---|---|
| 1fab24 | body 2,271, face 1,819: 59.9 cm closed, 28.7 cm lost | body 2,977, face 1,053: 1.5 cm closed, 3.7 cm lost, PASS |
| 10a2a406 | body 1,910, face 2,030: 16.8 cm closed, 6.6 cm lost | body 2,058, face 1,840: 4.4 cm closed, 6.1 cm lost, PASS |

The synthetic test figures (two legs joined at the hip with surface noise, thin horns) did not fuse in the full
pipeline. The regression evidence for the shape gate is these two real runs. The gate has 7 unit tests, the
re-plan arithmetic 4, and the Blender stage reports the gate on the synthetic figure.

## 3. Results at 4,300 (all 38, `fix11_results_4300.json`)

- 32 PASS, 6 INFEASIBLE, 0 FAIL. Final triangles 4,210 to 4,300. Median 39 s per character, at most 217 s.
- Every island kept on every PASS (67 small islands locked). Shape re-plan needed by 1fab24 and 10a2a406 only.
  The worst final shape is 4.4 cm closed and 6.1 cm lost (10a2a406).
- 11 PASSes use the flagged dense-regime face rule; **none of them would fail the flat 30% rule**, so that gate
  change let nothing through here that the original gate would have stopped.
- The 6 INFEASIBLE ask for 4,541 to 5,298 triangles under the planner's flat minimums: 0e946acf (hair 25,630
  after normalization, its 8% minimum alone is 2,051), 46b155c3, 563ec8ab, 739516bc, 8d1926, d1994f43.
  **Decision for Steven and Sigma:** all six have face cores larger than the whole budget (5,805 to 11,359).
  That is the case the dense rule exists for, and the final gate already accepts it. But Sigma's design checks
  feasibility with the flat minimums (§5.2 step 2) and uses the dense rule only at the gate and in re-plans.
  Under the dense rule all six would fit (2,787 to 4,137). I left the design as written.
- The 4,300 run used the plan code before the 2-triangle slack (`930a3a0`); none of its builds exceeded the budget.

## 4. Results at 2,400

All 38 on the final code (`fix11_results_2400.json`, after the 2-triangle slack fix):

- 26 PASS, 8 INFEASIBLE, 4 FAIL. Final triangles 2,354 to 2,399.
- The shape re-plan repaired six more bodies here (4349400e, 437b28fe, 4ef0512c, 51142062, 810b5b0e, 906200e5).
- 12 PASSes use the dense face rule; none would fail the flat rule.
- FAIL, honestly: 10a2a406 and 1443b1db fail the shape gate even with the largest body the face gate allows (their
  limbs cannot stay apart at 2,400). 1fab24 and 97741a11 fail the floor re-plan: their measured collapse floors
  plus the gate minimums exceed 2,400.
- INFEASIBLE: 8 sources need 2,439 to 2,746 under the flat minimums. All eight have face cores larger than 2,400,
  and under the dense rule each would need 1,545 to 2,316 (the same planning question as at 4,300).
- Before the slack fix, 00ede9e9 and 0f91004e failed the budget at 2,401 (the earlier run is not used here).

## 5. The decimated characters rigged (fitted UAL65 rig, `rig_results_4300.json`)

All 32 PASS builds were rigged with the fitted UAL65 rig (`rig_batch.py --markers-dir`, the same code and markers
as the V9.3 full-resolution rigs). Per character: `rig_results_4300.json`.

- Khronos: 0 errors, 0 warnings on all 32 (before the tangent fix, 18 of 30 warned).
- Limb census (forearm and hand-chain vertices, gate 3 each): passes on all 32; the lowest forearm count is 10
  (mf_9b7c07, left).
- Screen (17 samples, pose holds): **1,332 of 1,376 at 4,300 against 1,307 for the same characters at full
  resolution.** Lower than full resolution: 0a646a6c 35 vs 43 (knee and crouch clips on the coarser mesh, see
  section 7), 906200e5 39 vs 43, 1fab24 36 vs 39, 10a2a406 42 vs 43. Higher: the poncho man 8abe461a 22 vs 9,
  4689a989 42 vs 32, mf_5e87c5 43 vs 35, and 1-2 clips on eight others.
- Fewer, longer edges can hide stretch from the screen, so the renders were viewed: the poncho man at 4,231
  triangles animates like its full-resolution rig (only the horn hair is more faceted), and the two densest
  characters keep their textures and faces.

![poncho](poncho_full_res_vs_4300.jpg)

![dense](scorecards_4300_wicks_and_1fab24.jpg)

## 6. Sigma's 12-09 packs, checked (`sigma_1209_packs_review.json`)

**Poncho and teal fix pack** (3 GLBs). Hashes match `SHA256SUMS.txt`. All three have 65 joints in the
template's order and 43 clips, with triangle counts equal to our sources. Khronos: the teals have 0 errors and
0 warnings; the poncho has 0 errors and 44 warnings (joints used with zero weight). Our 17-sample screen (all
vertices, pose holds):

| Character | Sigma (their 5-sample, 3,000-vertex screen) | Sigma (our screen) | Ezra V9.3 (our screen) |
|---|---|---|---|
| Patterned Poncho Male (8abe461a) | 20/43 | 11/43 | 9/43 |
| Teal Jacket Female (906200e5) | 1/43 | 1/43 | 43/43 (hands locked in pockets) |
| Teal Shirt Male (cffb1a87) | 1/43 | 1/43 | 43/43 (hands locked in pockets) |

![poncho](poncho_ezra_vs_sigma_scorecards.jpg)

Sigma pins the poncho to the chest and clavicles, which is the right idea and passes 2 more clips. But its
forearms and hands stretch into spikes in Punch_Jab, Spell and Sprint. That shows both in Blender (above,
bottom row) and in Sigma's own software-skinned renders. Its arms are weighted from hand-placed polylines and
only outside the poncho, so the upper arm stays pinned while the forearm moves. Our V9.3 arms stay clean
(top row), and our poncho panel stretches with them instead. The poncho, torso and arms are one fused surface
(10,672 triangles), so any pin creates a stretch zone where the arm leaves the poncho: still Steven's call
(re-generate, cloth simulation later, or pin). **The poncho texture carries a repeating letter-and-star
monogram resembling a luxury fashion brand's print, plus a red cartoon graphic: it must be retextured before
anything ships.** Sigma flagged this too.

The teal characters, three ways (ours with the hands locked, our fitted rig with the lock removed, Sigma's
freed hands). Removing the lock in our rig scores 0/43 (Teal Jacket Female) and 5/43 (Teal Shirt Male): the arm
drags a sheet of shirt and jeans out of the pocket. Sigma's freed hands come out shredded. The hands are modelled
inside the pockets, so no weighting can free them cleanly. Keep them locked until the models are re-generated
in an A-pose.

![teal](teal_locked_vs_unlocked.jpg)

**Cuff/shoe fix renders** (Leo, 43-clip roster copy). The fixed GLB is not in the zip, so Sigma's numbers stay
Sigma's: cuff hem 63.4 to 0.0 mm and shoe 31.3 to 0.0 mm off rigid at 55° plantarflexion, screen 28 to 29 of 43.
I confirmed the problem on our 68-clip Leo at the real Muay Thai kick peak (Fight_MuayThai_B frame 120, right
foot at a 156° shin-foot angle): the cuff wraps the shoe heel. Sigma's after renders show a frayed seam where
the surface was cut, plus a fan-shaped plug in the collar. I tried the same separation with weights only
(`edon_studio/acceptance/shoe_cuff.py`, kept as an experiment; `leo_shoe_cuff_experiment.json`, below). The shoe becomes rigid (8.4 to 0.0 mm) and the hem drag falls from
27.6 to 9.6 mm mean, but the join frays at the kick peak. A wider blend drags the cuff over the heel again (hem
42.1 mm). Not shipped. A clean fix needs either a smooth cut with a proper cap or separately modelled shoes:
Steven's call.

![cuff](leo_kick_peak_cuff_before_after.jpg)

**Era recreation comparisons.** Renders and reports only, with no GLBs or module code, so I reviewed the
composites. The faces are softer and the eyes fainter than the originals. The caps are smooth shells and the
mouths lack teeth. The kick tiles are ~8 KB placeholders because the 43-clip contract has no kick. Sigma's own
delta list matches what the renders show.

## 7. Found while checking

- The studio look says NEAREST samplers (9728/9984). No code in the suite sets them. Our V9.3 rigs and the
  Fix #11 outputs carry LINEAR (9729/9987), and Sigma's GLBs carry none. Only the old V9.2 global decimator set
  "PS2 NEAREST, 256 px". Fix #11 keeps the full texture (4.2 MB on 9acb89cd). Texture size for game builds is
  an art call; the sampler can be set at packaging.
- Decimation does not know where the joints are. On some characters the knee and crouch clips flag on the
  coarser mesh (section 5); a joint-aware density (more triangles at knees and elbows) is the next step.

## 8. Open decisions for Steven

1. Which 65-bone list is the standard (template vs packager `UAL65_BONES`, 13 names differ)?
2. The poncho man: re-generate, cloth simulation later, or pin (Sigma's pin plus our arms, with the stretch zone)?
3. The teal pocket characters: I recommend keeping the hands locked (43/43). Freeing them tears the mesh in our rig
   (0/43, 5/43) and in Sigma's (1/43). Re-generating them in an A-pose is the real fix.
4. Leo's shoes: smooth cut with a cap, or separately modelled shoes?
5. Should the planner use the dense face rule when a face core exceeds the budget (6 more characters fit at 4,300,
   8 more at 2,400)?
6. Texture size and NEAREST samplers for game builds.
