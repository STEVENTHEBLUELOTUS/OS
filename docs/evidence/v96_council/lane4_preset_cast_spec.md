# Preset cast: face, hands and clothes (V9.6 spec, Lane 4)

Status: **SPEC.** No preset-cast bytes are on this machine, so every number below is a target, not a measurement.
Sigma owns the preset cast and the Plaza de la Salsa scene, and Mon Frere verifies them. This spec touches no plaza
file. It says what "better" means for Steven's next 30% (face sculpting, hands, clothes), in numbers that tools in
this repo can measure from the GLB bytes. "Tool exists" means it is in the repo and tested; "to build" means not yet.

Update from Sigma, 2026-12-14 (reported, **not verified here**: no files from these lanes are on this machine, and
neither name appears in this repo's manifests): Jay's identity drift is fixed and the redhead is now a separate
character. Lanes for modeled clothes, hair and teeth are launched, and an identity audit is running. Sections 4 and 5
give the acceptance targets for those lanes and the identity checks the audit can be held to.

## 0. One budget, split on purpose (game build, 4,300 triangles)

| region | target at 4,300 | measured by |
|---|---|---|
| face core | ≥ 1,290 (30%, the face gate's flat rule) | decimator report `achieved.face_core`, gate `face` (exists) |
| hair (bowl cut) | 150-300 | `achieved.hair` (exists) |
| each hand | ≥ 210 (4.9%) | zone `hand_l/r`, gate `zones` (exists, V9.6) |
| neck, each knee | ≥ 108 (2.5%) | zones `neck`, `knee_l/r` (exists, V9.6) |
| rest of the body and clothes | the remainder (≥ 35% body floor) | planner (exists) |

NPC versions stay in the studio role budget of 1,200-2,400 triangles, with the same split.

## 1. Face sculpting

Presets share one base topology, so face features can be checked by vertex-ID lists of the base. That is exact; a
Meshy face is not.
- **Feature loops on the base:** 2 concentric loops per eye (inner ≥ 8 vertices), a lip-line loop (≥ 12) and an
  outer mouth loop, a nose bridge, tip and two nostril wings, one jaw loop from ear to chin, a brow-ridge loop. Gate:
  every listed vertex ID survives into the 4,300 build. Presets should ship hand-authored LODs or decimate with the
  face core locked (to build: an ID-list check).
- **Profile and front silhouettes in the head box:** IoU ≥ 0.95 (side: brow, nose, lips, chin) and ≥ 0.97 (front:
  cheeks, ears) between the source and the 4,300 build. This extends the V9.4 shape gate (`ra.limb_gap_check`, which
  is whole-body) to the head box (to build).
- **Eyes** are their own islands. The ≤ 64-triangle island lock keeps them whole, and the `islands` gate fails if one
  vanishes (exists).
- **Symmetry:** mirrored vertices within 0.3% of the height, except where asymmetry is the design (the teeth).
- **Texture:** the face gets ≥ 25% of the 512 atlas area (UV area share, measurable from TEXCOORD_0), NEAREST samplers.

### Buck teeth and bowl cut (keep, refine)

Steven loved it. These rules keep the identity and make it robust at 4,300:
- **Teeth:** two upper incisors as one closed island of 24-48 triangles. They survive whole (island lock + `islands`
  gate) and are weighted 100% to `head` (the production template has no jaw bone). They stand 0.6-1.0% of the height in
  front of the lower lip and show in the front silhouette at mouth height. Texture: off-white with a 1-texel darker
  outline at 512 (reads at PS2 distance). Give the teeth their own material, so `acceptance/white_tris.py` can report
  them apart from accidental white (per-material split: to build).
- **Bowl cut:** a hair shell island, 150-300 triangles. The fringe is one straight loop at brow height: its height
  varies ≤ 0.5% of the height across the forehead. The shell rim has ≥ 24 vertices around the head. The shell sits
  0.5-1.5% of the height off the scalp (≥ 0.3% everywhere, so no z-fighting) and is weighted 100% to `head`.
  2-3 tone bands in the texture, NEAREST.
- **Refinements:** the brow loop stays visible under the fringe (≥ 0.4% of the height of skin between them),
  sideburns end above the ear lobe, and the one allowed asymmetry is the teeth.

## 2. Hands

- **Triangles:** ≥ 210 per hand at 4,300 (`zones` gate). The V9.5 builds gave big3 10 / 14 hand-chain vertices.
- **Five separable fingers:** the cross-section at mid-finger shows ≥ 4 gaps (5 runs) wherever the source does.
  `tests/seam_synth.finger_runs` measures it on fixtures; an acceptance tool that cuts along the rig's hand bone is to
  build. The thumb separates from the palm at `thumb_02`.
- **Weights: 30/30.** All 30 non-leaf finger joints carry weight ≥ 0.01. Each finger's vertices follow their own chain,
  with cross-finger bleed ≤ 2%. Measured by `acceptance/finger_donor.py`'s report (exists). Hand-chain census ≥ 60
  vertices per side: `acceptance/limb_census.py` GATE_MIN goes from 3 to 60 (a one-line change, opt-in until Steven
  agrees). Nine of 61 decimated rigs are under 60 today.
- **Donor:** presets use Sigma's vertex-ID copy from the base (exact, 30/30 by construction), with `finger_donor.py` as
  the independent check. Meshy builds use their own master (Lane 3). The preset hand as donor for Meshy hands needs a
  hand-alignment step (wrist + finger-tip landmarks, then a similarity fit) before the nearest-surface transfer (to build).
- **Deformation:** fist (70° per finger joint) and spread (15°) poses with no inverted triangle and no edge stretched
  over 1.5×; the screen's finger checks pass in all 43 clips. A mitten is an explicit per-character opt-in, written in
  the report, never a silent fold.
- **UV:** the palm/back seam runs along the side edge of the hand, never across the back.

## 3. Clothes

- **Openings (hems, cuffs, collars):** each is a closed edge loop of ≥ 12 vertices at 4,300, within 0.5% of the
  height of the source's hem line (to build: a loop-distance check).
- **No poke-through:** no body vertex outside the cloth in rest pose or in the screen poses. On layered presets,
  delete the body faces under cloth. That saves triangles and removes the problem.
- **Knees and elbows:** knee zone ≥ 108 triangles with ≥ 3 edge loops across the joint (hinge blend 4.5% of height,
  V9.3). Folds go in the texture, not the geometry. Shoes rigid, no toe hinge (V9.3).
- **UV seams:** on side and inner edges (inside of arms and legs, under the arm, garment sides), never across the
  chest, back or front of the thighs. Gates: `white_tris.py` on-seam white triangles = 0 and `edon_uv_cover`
  off-island triangles = 0 at 512 (both exist). The gutter gets island colours dilated ≥ 4 texels at 512 (16 at 2048)
  before the texture cap. That stops border texels and mipmaps picking up the gutter colour, the likely source of
  big3's white seams (to build: `edon_textures --dilate-gutters`, using `edon_uv_cover.coverage_mask`).
- **Variation:** clothes vary by material and texture swaps on shared garment topology. That keeps vertex-ID donors
  (30/30) and the face ID lists valid across the whole cast.
- **Names:** no `GTA_SA` in any shipped file, node or material name (Council rule: rename before ship). To build:
  a packager gate.

## 4. Modeled clothes, hair and teeth (Sigma's lanes, launched 2026-12-14)

Modeled means geometry, not paint: each part must appear as its own island or region in the build's report. Their
targets are the ones above:
- **Teeth lane:** one closed island of 24-48 triangles. The decimator locks islands of 64 or fewer triangles whole, so
  the teeth survive at 4,300 unchanged. Weighted 100% to `head`, own material.
- **Hair lane:** a shell of 150-300 triangles that `edon_region_alloc.classify_regions` counts as hair, off the scalp
  (0.3% of the height at least), fringe loop at brow height.
- **Clothes lane:** closed hem loops (≥ 12 vertices), body faces deleted under cloth, seams on side and inner edges,
  `white_tris.py` on-seam white = 0 and `edon_uv_cover` off-island = 0.
Each lane's first build goes through `blender_region_decimate.py --budget 4300` and `white_tris.py` before it is
called done.

## 5. Identity (for the identity audit)

One identity card per character (JSON, versioned), written once and checked on every build, so drift is caught by
numbers, not by eye:
- **Provenance:** the master's SHA-256 and the SHA-256 of every build made from it. A build whose master is not on its
  card has drifted.
- **Hair colour:** the mean base-colour texel under hair-region triangles, as hue, saturation and value. Jay and the
  redhead must differ in hue by a margin set from their real textures, not typed in.
- **Skin tone:** the mean texel under the face core, eyes and teeth excluded.
- **Shape:** front and side silhouettes in the planner frame. Every build overlaps its card's by IoU ≥ 0.95.
- **Signature features as checks:** the teeth island for the buck-teeth character, the fringe loop for the bowl cut.
- **Separation:** two cards may not match on hair, skin, shape and features all at once. A pair that does is either
  one identity or needs a distinguishing feature. The 8 suspected re-uploads from Lane 1 (same master counts, same
  4,300 results; for example big_1211_1 and 0a646a6c) go through this check.
The parts exist: `classify_regions`, `front_silhouette`, texture sampling (`acceptance/white_tris.py`) and SHA-256
(`edon_audit`). The card writer and checker is to build, with a failing test first: two synthetic characters that
differ only in hair hue must be told apart, and a build with a swapped texture must fail its own card.

## 6. Gates at a glance

| gate | tool | target | status |
|---|---|---|---|
| face core | `blender_region_decimate.py` gate `face` | ≥ 30% at 4,300 | exists |
| hands / neck / knees | gate `zones` (V9.6) | ≥ 210 / 108 / 108 | exists |
| islands (eyes, teeth) | gate `islands` + island lock | all survive | exists |
| modeled parts present | islands gate + hair region count | teeth island, hair shell | exists |
| identity cards | card writer + checker | no drift, no two cards alike | to build |
| 30/30 fingers, bleed | `finger_donor.py` report | 30, ≤ 2% | exists |
| hand chain | `limb_census.py` | ≥ 60 per side | threshold change |
| white / off-island | `white_tris.py`, `edon_uv_cover` | 0 on seams, 0 off-island | exists |
| head silhouettes | shape gate in the head box | IoU ≥ 0.95 / 0.97 | to build |
| face loops | vertex-ID list check | all IDs survive | to build |
| hem loops | loop-distance check | ≥ 12 vertices, ≤ 0.5% H | to build |
| gutter dilation | `edon_textures` | ≥ 4 texels at 512 | to build |
| GTA_SA names | packager | none | to build |
| deformation | V9.2 screen (QA overlay) | no worse than now | exists (not on this machine) |

Order: Sigma tags the base's ID lists (face loops, teeth, fringe) and applies the 30/30 donor. Ezra builds the
"to build" checks, identity cards first, with a failing test first for each. Mon Frere verifies with the bytes. Every row is reported as
measured / not measured, never as a typed-in number.
