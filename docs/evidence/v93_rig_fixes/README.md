# V9.3 — arm bend, kick knees and ankles, pocket hands, poncho; 38 characters; compared with Codex's V9.3 rigs

Steven's V9.3 feedback: "the arm looks bent now", "the legs look glitchy in the kick still", the teal
clothes woman "seems to have her hands in her pockets to start with", on the horned poncho man ("horn wicks")
"rib and arms merging", "make sure all of the animations look good", and "Codex made them all rigged and
animated as well, so if the way they did it will help us we blend and mix". Everything below was measured in
this session; rigged GLBs are not committed. Nothing is certified beyond Tier 1 numbers: **Tier 2 (Steven's
visual sign-off) is open for every character.**

**How to read the screen numbers.** The V9.2 deformation screen samples every clip 17 times and checks every
triangle edge: a clip is flagged when the worst 1% of edges stretch past 2x (p99 > 2.0) or the worst 1% shrink
below 0.35x, or when the body does not move at all. The template's three `Pistol_Aim_*` clips are single held
poses, so the screen flags them as "no motion" on every rig (all 28 of Codex's too); on every character at 40 of 43
their stretch stays under the limit (1.2-1.8x). **40 of 43 therefore means every moving clip passes**, and it is
the best any character can score on this screen.

## 1. What was wrong and what changed (`edon_studio/edon_fit_rig.py`, `acceptance/rig_batch.py`)
- **The bent arm.** The elbow was placed with the template's proportions (upper arm as long as the forearm, 36%
  of shoulder→fingertip). Real upper arms are longer, so the joint sat at the sleeve hem: arms folded above the
  real elbow and, when straightened (T-pose), carried the mesh's own elbow bend inside the "forearm" bone.
  Elbow and wrist now use human proportions (Drillis & Contini: upper arm 0.186, forearm 0.146, hand 0.108 of
  stature) and the knee sits at the middle of hip→ankle. `arm_fix_guard.jpg` shows the flexed arm before/after.
- **Glitchy kick knees.** Bone heat plus smoothing spread the knee over a long stretch, so a chambered kick
  folded like a rubber hose (`knee_fix_chamber.jpg`). New **hinge blends** re-share each hinge's two bones as a
  smooth, ring-uniform function of distance along the limb. The knee width was measured on Leo, not guessed
  (`knee_search.txt`, re-run before the ankle change, which does not reach the knee region: triangles within 10%
  of height of the knees, 8 chambered-kick and crouch frames; "collapsed" = area below 0.25x, "over-stretched" =
  area above 3x):

  | Knee blend half-width (of height) | Collapsed | Over-stretched |
  |---|---:|---:|
  | no knee hinge | 2.30% | 0.09% |
  | 1.2% | 0.57% | 3.38% |
  | 2.2% | 1.18% | 0.98% |
  | 3.2% | 1.07% | 0.02% |
  | 4.5% (chosen) | 1.43% | 0.00% |
  | 6.0% | 2.16% | 0.00% |

  4.5% of height was chosen: it collapses 38% less than no knee blend (1.43% vs 2.30%) with no over-stretch, and
  on Leo's 43-clip screen it scores the same as no knee blend. 3.2% collapses least, but that build (made without
  the elbow blend) flagged Crouch_Fwd_Loop, Jump_Start and Push_Loop; 4.0% flagged Jump_Start.
- **Glitchy kick ankles and shoes.** Shoes move as one rigid piece with the foot: the toe (ball) bone's weight is
  folded into the foot, so the clips' toe bends no longer crease the shoe. The ankle blend is **4.5% of height,
  centred on the joint** (`ankle_fix_kicks.jpg`). The first V9.3 build used 2.5%, which packed a pointed foot's
  bend into a narrow ring at the shoe collar: in Leo's kicks the heel collar curled up behind the ankle, and his
  four kick clips, kneeling and landing stretched past the screen's limit (36 of 47 clips with the kicks). 4.5%
  and 6% both score 43 of 47. With no ankle blend the screen also scores 43, but bone heat alone squeezed the
  shoe into the trouser cuff (the V9.2.11 look). Moving the blend into the shoe folded the shoe upper; moving it
  up the shin dragged the cuff onto the instep.
- **Codex's continuous top-4, kept where it helps.** Codex subtracts the 5th weight before normalising, so a
  vertex whose 4th/5th influences swap rank cannot jump. Within four influences, continuity has a cost: where
  several small weights are nearly equal (long dreads over the shoulders, dense 3MF prints), the near-tied bones
  must be dropped, which sharpens the blend. On those characters the plain top-4 (V9.2.11) screens far better
  (long-dread 3MF man 30 → 37 of 43, T-pose 3MF man 22 → 33, Bandeau Flares 30 → 39). On low-poly meshes the
  plain top-4's small jumps land on long edges (Dreadlock Male Black Tee 40 → 35). The batch therefore builds
  both and keeps the one with more screen passes; a tie keeps Codex's version, and both scores are recorded
  (`results_38_characters.json`).
- **Bone heat failures.** Blender's heat solve had failed on 13 of the 36 V9.2.11 characters (every vertex
  unweighted) and once returned a partial solve (37 empty bones: calves, feet, toes, one hand). Both silently
  fell back to 10-pass template weights. Now the heat script removes floating proxy islands and retries voxel
  sizes until all 24 major bones carry weight, and the builder refuses any solve with an empty major bone. This
  was the real cause of the poncho man's arms merging with his body: his rig had been running on fallback
  weights.
- **Hands modelled inside pockets** (Teal Jacket Female `906200e5`, Teal Shirt Male `cffb1a87`):
  `acceptance/pocket_lock.py` rewrites every clip with two-bone IK so the hands stay in the pockets (carried by
  the pelvis) while the body still plays the clip. The Teal Shirt Male's right hand is fused to his jeans, so
  bone heat cannot give it its own region; his markers file allows that one bone to stay empty
  (`heat_allow_missing`), and both hands are locked.
- **Low-poly hands** (under 3,000 hand vertices) become rigid mittens: their few long finger triangles tore when
  clips curled the fingers. Detailed hands keep finger animation.
- **Two more characters** from Codex's packs (the Meshy_TRES zip Ezra never received): the hoodie/crossbody
  male `1fab24` and the tuxedo male `8d1926`, recovered from Codex's GLBs with `acceptance/glb_strip_static.py`
  (their static mesh bytes are the GLB prefix) and rigged with this pipeline: 38 characters in total.

## 2. How the first V9.3 build was checked and corrected
The first full V9.3 batch (ankle 2.5%, Codex's top-4 everywhere) scored 1,412 of 1,634 clip checks, with lower
scores than V9.2.11 on five characters, and Leo's 68-clip file fell from 58 to 53. Each change was then switched
off on its own, rebuilt from the same heat solve and screened again (`ablation_v93_final.json`; the rebuild of
an unchanged setting is byte-identical to the batch's):
- Leo's drop came from the 2.5% ankle blend (all four kick clips, Fixing_Kneeling, Jump_Land); the knee blend
  cost nothing; the elbow blend cost Sword_Attack only together with the narrow ankle.
- The long-dread 3MF man's drop (37 → 30) came from the continuous top-4: with the plain top-4 he scores 37 again,
  with the new elbow position and the new heat solve, so neither of those caused it. Switching the hinge blends
  off changed nothing (30), and V9.2.11's heat proxy settings (1 cm voxels, islands kept) scored 29.
- Bandeau Flares (33 → 30) and PR Baseball (40 → 39) were not like-for-like: their V9.2.11 heat solves had
  failed, so their V9.2.11 scores came from heavily smoothed fallback weights, the same fallback that merged the
  poncho man's ribs into his arms. With real bone heat, the 4.5% ankle and the per-character top-4 they now
  score 39 and 40.
- An earlier note blamed "seam slivers" for the hoodie man (`1fab24`) and "micro-sliver print triangles" for
  `4689a989`. Measured, that was wrong: the edges past the limit have the same length distribution as all
  edges; the stretch is at the shoulders and hips in the most extreme clips (Swim, Roll, Sword_Attack, Push).
Over all 38 characters: 1,412 (first build) → 1,422 (4.5% ankle) → 1,440 (4.5% ankle, plain top-4 everywhere)
→ 1,451 (4.5% ankle, better top-4 per character).

## 3. Results: 38 characters (`results_38_characters.json`)
Every character has the full 65-joint UAL65 skeleton and all 43 template clips, keeps every triangle of its
static model (no decimation), and passes the Khronos glTF validator with no errors and no warnings.

- **38 characters**, every one with 65 joints and 43 clips, every static triangle kept (18,695,647 triangles in total), Khronos **errors 0 warnings 0 on all 38**.
- Screen: **1,451 of 1,634** clip checks pass; **25 characters at 40 of 43** (every moving clip passes). On the 36 characters also rigged in V9.2.11: 1,170 → 1,375, and none scores lower than in V9.2.11.
- Top-4: 33 characters kept Codex's continuous top-4, 5 the plain one (both scores in the table).

| Character | Id | Triangles (static = rigged) | Khronos | Screen V9.2.11 | Screen V9.3 | Top-4 kept (continuous / plain) | Notes |
|---|---|---:|---|---:|---:|---|---|
| White Tee Male Jeans (low poly) | `00ede9e9` | 13,626 | errors 0 warnings 0 | 13/43 | 40/43 | continuous (40 / 40) | rigid low-poly hands |
| Blue Outfit Male | `0a646a6c` | 234,904 | errors 0 warnings 0 | 39/43 | 40/43 | continuous (40 / 39) |  |
| Female Floral Blouse | `0e946acf` | 707,820 | errors 0 warnings 0 | 40/43 | 40/43 | continuous (40 / 40) |  |
| Leather Jacket Female (low poly) | `0f91004e` | 15,668 | errors 0 warnings 0 | 39/43 | 39/43 | continuous (39 / 39) | rigid low-poly hands |
| Brown Tracksuit Wicks | `10a2a406` | 1,272,992 | errors 0 warnings 0 | 40/43 | 40/43 | continuous (40 / 40) |  |
| Dreadlock Male Jeans (low poly) | `1443b1db` | 13,710 | errors 0 warnings 0 | 40/43 | 40/43 | continuous (40 / 40) | rigid low-poly hands |
| PR Baseball Blue Male | `1e197bb8` | 682,744 | errors 0 warnings 0 | 40/43 | 40/43 | continuous (40 / 40) |  |
| Hoodie Crossbody Male (from Codex's pack) | `1fab24` | 975,722 | errors 0 warnings 0 | - | 36/43 | continuous (36 / 36) |  |
| Dragon Suit Male (low poly) | `2852fefd` | 14,688 | errors 0 warnings 0 | 40/43 | 40/43 | continuous (40 / 40) | rigid low-poly hands |
| White Tee Grey Sweats | `2a1240f5` | 322,004 | errors 0 warnings 0 | 40/43 | 40/43 | continuous (40 / 40) |  |
| Boricua Jeans Male | `35ef6652` | 322,872 | errors 0 warnings 0 | 40/43 | 40/43 | continuous (40 / 39) |  |
| Boricua flag shirt, cargo shorts, Jordans (SEIS 158c8f) | `4349400e` | 707,006 | errors 0 warnings 0 | 40/43 | 40/43 | continuous (40 / 40) |  |
| Black Tee Cargo Boots Male (low poly) | `434d8f07` | 13,518 | errors 0 warnings 0 | 40/43 | 40/43 | continuous (40 / 40) | rigid low-poly hands |
| Red Shirt Hat Male | `437b28fe` | 551,790 | errors 0 warnings 0 | 40/43 | 40/43 | continuous (40 / 40) |  |
| Floral shirt male (DOS d910e4) | `4689a989` | 429,380 | errors 0 warnings 0 | 28/43 | 31/43 | plain (30 / 31) |  |
| Shirtless Tattoo Wicks | `46b155c3` | 850,420 | errors 0 warnings 0 | 40/43 | 40/43 | continuous (40 / 40) |  |
| Chef NPC | `4ef0512c` | 936,228 | errors 0 warnings 0 | 33/43 | 40/43 | continuous (40 / 40) |  |
| Boricua Male Dancer | `4fe38d21` | 499,938 | errors 0 warnings 0 | 40/43 | 40/43 | continuous (40 / 40) |  |
| Spiked Hair Male Cargo (low poly) | `51142062` | 14,206 | errors 0 warnings 0 | 23/43 | 40/43 | continuous (40 / 40) | rigid low-poly hands |
| Wicks Chains Male | `563ec8ab` | 622,618 | errors 0 warnings 0 | 38/43 | 40/43 | continuous (40 / 40) |  |
| Boricua Sofia | `6d900c15` | 772,966 | errors 0 warnings 0 | 37/43 | 40/43 | plain (39 / 40) |  |
| Female, Meshy_UN 4a28d8 | `739516bc` | 904,614 | errors 0 warnings 0 | 28/43 | 34/43 | continuous (34 / 32) |  |
| Dreadlock Male Black Tee (low poly) | `7a6a2903` | 14,868 | errors 0 warnings 0 | 40/43 | 40/43 | continuous (40 / 35) | rigid low-poly hands |
| Leo Brown Shirt | `810b5b0e` | 948,240 | errors 0 warnings 0 | 31/43 | 38/43 | continuous (38 / 38) |  |
| Leo Plaid Cargo | `82d42b1e` | 404,630 | errors 0 warnings 0 | 38/43 | 39/43 | continuous (39 / 38) |  |
| Crop Tank Cargo Female (low poly) | `85985cd4` | 13,534 | errors 0 warnings 0 | 39/43 | 39/43 | continuous (39 / 39) | rigid low-poly hands |
| Female Bandeau Flares | `863e5b59` | 628,756 | errors 0 warnings 0 | 33/43 | 39/43 | plain (30 / 39) |  |
| Patterned Poncho Male (low poly) | `8abe461a` | 13,834 | errors 0 warnings 0 | 2/43 | 9/43 | continuous (9 / 9) | arm markers; rigid low-poly hands |
| Tuxedo Male (from Codex's pack) | `8d1926` | 476,666 | errors 0 warnings 0 | - | 40/43 | continuous (40 / 40) |  |
| Teal Jacket Female (low poly) | `906200e5` | 13,093 | errors 0 warnings 0 | 0/43 | 40/43 | continuous (40 / 40) | arm markers; pocket lock l+r; rigid low-poly hands |
| Elderly Man Guayabera | `909f751f` | 325,154 | errors 0 warnings 0 | 38/43 | 38/43 | continuous (38 / 38) |  |
| Female, Meshy_UN 762cb3 | `97741a11` | 889,004 | errors 0 warnings 0 | 24/43 | 40/43 | continuous (40 / 39) |  |
| ps2 gta wick locs character | `9acb89cd` | 983,826 | errors 0 warnings 0 | 39/43 | 39/43 | continuous (39 / 39) |  |
| Teal Shirt Male (low poly) | `cffb1a87` | 15,010 | errors 0 warnings 0 | 1/43 | 40/43 | continuous (40 / 40) | arm markers; pocket lock l+r; rigid low-poly hands; fused hand_r allowed empty |
| Female Beige Mini Dress | `d1994f43` | 765,276 | errors 0 warnings 0 | 37/43 | 40/43 | continuous (40 / 40) |  |
| Elderly Female | `e5a9ce0d` | 424,786 | errors 0 warnings 0 | 40/43 | 40/43 | continuous (40 / 40) |  |
| Spiky-dread male, untextured 3MF print model (T-pose) | `mf_5e87c5` | 725,354 | errors 0 warnings 0 | 13/43 | 33/43 | plain (22 / 33) | arm markers |
| Long-dread male, untextured 3MF print model | `mf_9b7c07` | 1,174,182 | errors 0 warnings 0 | 37/43 | 37/43 | plain (30 / 37) |  |

## 4. Leo (Plaid Cargo) with 68 clips
`LEO_PLAID_CARGO_UAL65_68CLIPS.glb` (53,587,188 bytes, SHA-256 `9d3b56dc37bb424c...`, not committed): the final fitted
rig (404,630 triangles, 65 joints) with the 43 template clips plus 25 appended clips (5 fight styles, 15 Mixamo
retargets, 5 sport clips; `leo_appended_clips.json`).
- Khronos: errors 0 warnings 0.
- Screen (`leo_68clips_screen.json`): **60 of 68** (V9.2.11: 58; first V9.3 build: 53). Still flagged: the three
  `Pistol_Aim_*` holds (no motion), Roll (2.03) and four Mixamo retargets (Drop_Kick 2.12,
  Flying_Knee_Punch_Combo 2.26, Golf_Pre_Putt 2.07, Jump 2.07). Every fight-style clip, every sport clip and
  Sword_Attack pass; nothing that passed in V9.2.11 is flagged now.
- Godot 4.4.1 headless playback (`leo_godot_compare.json`): all 68 clips play; joint positions match Blender within
  2.79 µm at shared keys and 2.07 mm between keys (passed).
- Kicks (`leo_kicks_v9211_vs_v93.jpg`, the same five highest-foot frames and cameras as V9.2.11's `../v9211_rig_all/leo_kicks.jpg`):
  the knees fold at the joint instead of curving like a hose (Taekwondo, Karate) and the shoes keep their shape.
  In the Muay Thai frame the baggy trouser cuff still wraps the back of the shoe: the cuff and the shoe are one
  connected surface that overlaps in height, so no weighting by height can separate them.

## 5. Codex's V9.3 rigs on the same screen (`codex_comparison.json`)
Codex rigged 27 of the same characters plus PR Flag. Their GLBs were run through the same full screen (17 samples
per clip, every triangle) and the Khronos validator here. Codex's own screen sampled 5 poses and at most 1,000
triangles, and their packs did not run Khronos; every Codex GLB has one Khronos warning (an unused accessor).

| Character (Codex's file) | Id | Codex: Khronos | Codex: screen | Ezra: Khronos | Ezra: screen |
|---|---|---|---:|---|---:|
| Black_Tee_Cargo_Boots_Male | `434d8f07` | 1 warning (unused accessor) | 37/43 | errors 0 warnings 0 | 40/43 |
| Crop_Tank_Cargo_Female_2026-12-04_b6a268 | `85985cd4` | 1 warning (unused accessor) | 38/43 | errors 0 warnings 0 | 39/43 |
| LEO_BROWN_SHIRT | `810b5b0e` | 1 warning (unused accessor) | 25/43 | errors 0 warnings 0 | 38/43 |
| LEO_PLAID_CARGO | `82d42b1e` | 1 warning (unused accessor) | 28/43 | errors 0 warnings 0 | 39/43 |
| PR_FLAG | `None` | 1 warning (unused accessor) | 42/44 | - | - |
| Blue_Outfit_Male | `0a646a6c` | 1 warning (unused accessor) | 40/43 | errors 0 warnings 0 | 40/43 |
| Boricua_Jeans_Male | `35ef6652` | 1 warning (unused accessor) | 39/43 | errors 0 warnings 0 | 40/43 |
| Boricua_Male_Dancer | `4fe38d21` | 1 warning (unused accessor) | 27/43 | errors 0 warnings 0 | 40/43 |
| Brown_Tracksuit_Wicks | `10a2a406` | 1 warning (unused accessor) | 35/43 | errors 0 warnings 0 | 40/43 |
| Elderly_Female | `e5a9ce0d` | 1 warning (unused accessor) | 20/43 | errors 0 warnings 0 | 40/43 |
| Elderly_Man_Guayabera | `909f751f` | 1 warning (unused accessor) | 37/43 | errors 0 warnings 0 | 38/43 |
| Female_Bandeau_Flares | `863e5b59` | 1 warning (unused accessor) | 30/43 | errors 0 warnings 0 | 39/43 |
| Female_Beige_Mini_Dress | `d1994f43` | 1 warning (unused accessor) | 9/43 | errors 0 warnings 0 | 40/43 |
| PR_Baseball_Blue_Male | `1e197bb8` | 1 warning (unused accessor) | 36/43 | errors 0 warnings 0 | 40/43 |
| Red_Shirt_Hat_Male | `437b28fe` | 1 warning (unused accessor) | 40/43 | errors 0 warnings 0 | 40/43 |
| Shirtless_Tattoo_Wicks | `46b155c3` | 1 warning (unused accessor) | 14/43 | errors 0 warnings 0 | 40/43 |
| White_Tee_Grey_Sweats | `2a1240f5` | 1 warning (unused accessor) | 39/43 | errors 0 warnings 0 | 40/43 |
| Wicks_Chains_Male | `563ec8ab` | 1 warning (unused accessor) | 37/43 | errors 0 warnings 0 | 40/43 |
| Teal_Jacket_Female | `906200e5` | 1 warning (unused accessor) | 20/43 | errors 0 warnings 0 | 40/43 |
| Teal_Shirt_Male | `cffb1a87` | 1 warning (unused accessor) | 25/43 | errors 0 warnings 0 | 40/43 |
| White_Tee_Male_Jeans | `00ede9e9` | 1 warning (unused accessor) | 38/43 | errors 0 warnings 0 | 40/43 |
| export_2026-12-03_158c8f | `4349400e` | 1 warning (unused accessor) | 39/43 | errors 0 warnings 0 | 40/43 |
| export_2026-12-04_1fab24 | `1fab24` | 1 warning (unused accessor) | 16/43 | errors 0 warnings 0 | 36/43 |
| export_2026-12-04_8d1926 | `8d1926` | 1 warning (unused accessor) | 40/43 | errors 0 warnings 0 | 40/43 |
| export_2026-12-04_d910e4 | `4689a989` | 1 warning (unused accessor) | 33/43 | errors 0 warnings 0 | 31/43 |
| export_2026-12-06_4a28d8 | `739516bc` | 1 warning (unused accessor) | 4/43 | errors 0 warnings 0 | 34/43 |
| export_2026-12-06_762cb3 | `97741a11` | 1 warning (unused accessor) | 22/43 | errors 0 warnings 0 | 40/43 |
| ps2_gta_wick_locs_character | `9acb89cd` | 1 warning (unused accessor) | 12/43 | errors 0 warnings 0 | 39/43 |

On the 27 characters both pipelines rigged: Codex 780 vs Ezra 1053 screen passes; Ezra higher on 23, Codex higher on 1 (`4689a989`, the floral shirt male: 33 vs 31), equal on 3. PR Flag is Codex's own rig (42 of 44 here); this pipeline did not rig it.

Taken from Codex: the continuous top-4 (kept per character where it screens at least as well). Kept from this
pipeline: bone heat on a voxel proxy (Codex interpolated a warped template over the 32 nearest template
vertices), and the arm/leg landmarks from the silhouette, plus markers where the arms are hidden.

## 6. What is still open
- **Tier 2: Steven's visual sign-off** on every character (`gallery_1.jpg` to `gallery_3.jpg`, the kick and close-up
  images). The screen is numerical and cannot see everything a person sees.
- **13 characters are below 40 of 43.** Eleven of them have one to nine flagged clips, mostly the most extreme
  ones (Roll, Swim_Fwd_Loop, Sword_Attack, Push_Loop, Fixing_Kneeling, Death01), with the worst 1% of edges
  stretched just past the limit (2.0-2.44x) at the shoulders and hips; the floral shirt male (`4689a989`, 31) also
  flags Crouch_Fwd_Loop, Jump_Land and Punch_Cross, and the skirt (`739516bc`, 34) Jog and Sprint (cloth between
  the legs). The T-pose 3MF man (`mf_5e87c5`, 33) is bound in a T-pose, so arms-down clips turn his
  shoulders about 90 degrees instead of 45.
- **The poncho man (`8abe461a`) is 9 of 43.** His ribs no longer merge with his arms (his rig now has real bone
  heat), but the poncho is cloth draped over the arms and skinned to them, so every arm move stretches it (up to
  3.6x in Swim). Rigging cannot fix that: the options are cloth simulation, a re-generated model with the arms
  outside the poncho, or skinning the poncho to the chest so it stays put while the arms move under it (the arms
  would then show through it in big moves). Steven's call.
- **The two pocket characters** keep their hands in their pockets in every clip, punches and waves included; a
  re-generated A-pose model would let their arms play the clips.
- Queued, not started: wrist "flick" pendulum physics; MAREA renames (with Perplexity); the fight-lab gates
  re-run with this Leo.

## Reproduce (from `edon_studio/`)
```
python3 -I acceptance/glb_strip_static.py CODEX_RIGGED.glb STATIC.glb
blender -b --factory-startup --python acceptance/blender_to_static_glb.py -- OUT.glb STATIC.glb
python3 -I acceptance/rig_batch.py TEMPLATE.glb STATIC_DIR OUT_DIR QA_DIR --jobs 3 --markers-dir MARKERS_DIR
./run_edon.sh test -q
```
The markers used are in `markers/` (arm markers for the poncho man, the two pocket characters and the T-pose
3MF model; `pocket_lock` and `heat_allow_missing` where set). `hinge_ablation.json` holds the earlier hinge-width
tests on Blue Outfit Male and Leo.
