# V9.10.5: council loop Round 3 (cut short by a usage limit on 12-20; closed 12-23 as a checkpoint)

Round 3 of the three-prototype plan ran on 12-20 until the swarm's 5-hour usage limit stopped it at about 19:55 UTC.
The container then stayed idle; it restarted on 12-23 at 21:00 UTC with every file intact. Steven's 12-23 directive
(work until January 6, 2027 on one seamless, playable island) replaces Round 3's remaining lanes: the next loop is in
`docs/island/ISLAND_LOOP.md`. This folder closes what Round 3 finished.

| what | result | evidence |
|---|---|---|
| El Roble base body (`acceptance/body_hull.py`, new) | **PASS**: one closed shell, 0 self-crossings (the hero: 368), 5,994 faces | `el_roble/hull_build.json` |
| El Roble outfits grown from the hull | 7 garments: intake 7, rest-clean 5 (6 on a 3,500-face hull), **verified 0**, production 0 | `el_roble/EL_ROBLE_GRADES_r3.json` |
| Cloth check took the garment for the body | fixed, failing test first (`edon_anim.Rig(mesh=)`, `cloth_ipc_check.py`) | `failing_first/FAILING_FIRST_body_pick.txt` |
| Swarm: a merge after a window closed opened a new usage window | fixed, failing test first (`agentic/core.py`) | `failing_first/FAILING_FIRST_window.txt` |
| Swarm roster | 300 -> 400 roles (SFX, physics, gameplay and editor squads of 25) | `tests/test_agentic_lanes_v9105.py` |
| Wave 5 (3 instances) | **interrupted, not merged, UNREVIEWED**; their own counts: SFX 115 sounds, 13 tests pass; prison yard 10 tests pass, touch 16/16; editor 23/23 and character maker 17/17 | saved in the swarm run folder (scratchpad) |
| Wave 6 (parkour, gamepad, sprint clip) | not started | |
| AgentGPT relay rev 25 | REPORTED, no files received | `relay_rev25_REPORTED.json` |

Tests: full suite **608 passed, 5 skipped** (`./run_edon.sh test -q`, 12-23); the cloth and hull tests in the ipctk venv
**11 passed**. Perfect stays 0 until Steven grades; tablet NOT RUN; no push; $0 spent.

### El Roble: a clean base body (the hull) and the outfits grown from it

Round 2 found the cause of every El Roble failure: the playtest hero (b16822f959c5) is a dressed figure with inner
layers. Round 3 builds the base body Round 2 asked for: `acceptance/body_hull.py`, the hero's outside as one closed
shell, skinned with the hero's own weights.

How the hull is made (all from the hero's bytes; no learning, no download):
1. Voxels of 7.5 mm that touch the hero's surface; cracks narrower than one voxel closed; the outside air
   flood-filled from the grid's corner; everything else solid, then eroded back by one voxel.
2. The solid smoothed (Gaussian, 0.6 voxel) and cut at 0.5 by marching cubes (scikit-image 0.26.0).
3. Quadric decimation to 6,000 faces (fast-simplification 0.2.0). A decimation fold leaves the same triangle twice
   with opposite windings; all 6 such faces were removed. No bubble was pinched off.
4. Weights from the hero's outer faces (closest point, barycentric, top 4).

| measure | the hero | its hull |
|---|---|---|
| faces | 4,075 | 5,994 |
| edge shells | 5 (body 4,022 + pendant 41 + three 4-face bits) | 1 |
| edges not on exactly 2 faces | (open hems, inner layers) | 0 (Euler 2, genus 0) |
| self-crossings at rest (ipctk) | 368 (welded) | 0 |
| faces no outside air reaches | 464 of 4,075 | (left out) |
| hero surface outside the hull by > 1 mm | | 0.59% of 584,772 samples; max 19.8 mm (the pendant; the body shell max 6.5 mm, head and dreadlocks) |
| hull outside the hero (median) | | 4.6 mm |

The repo tool rebuilds the scratch hull exactly (positions, faces, weights and joints equal). Two variants were
tried and not kept:
- Inflating the hull 2 mm past every hero sample: max push 37 mm, 37 self-crossings (worse).
- A 30 mm slot carved between the legs below 0.80 m, with each leg's weights kept on its own side: the hull's own
  motion self-crossing hits at the left leg fell from 41,168 to 30,720 (thigh_l) and from 27,827 to 24,582 (calf_l),
  but the hero's body outside the hull rose to 2.0% (the slot cuts the jeans), and the garments grown from it are
  worse at rest: pants 42 crossings / 146 self, jumpsuit 72 / 122 (the uncarved hull: 0 / 0 and 0 / 28).

**The garments.** The same seven garments were grown from the hull with `garment_grow.py` (`--wrap 12`, the setting
written for a single-surface body, and `--wrap 0`), then fitted on the hero with Garment Studio (CLI defaults plus
`--cull`), then checked with `cloth_ipc_check.py` at rest and in 368 sampled frames of 43 clips.

| garment | Round 2: rest crossings / self | Round 3 hull, wrap 12: rest crossings / self | Garment Studio, Round 3 | frames crossing (of 368), Round 2 -> 3 | max crossings in a pose, Round 2 -> 3 |
|---|---|---|---|---|---|
| tee | 110 / 69 | 0 / 0 | poke_poses fails | 368 -> 367 | 402 -> 237 |
| tank | 107 / 57 | 0 / 0 | poke_poses fails | 368 -> 346 | 385 -> 209 |
| long shirt | 89 / 84 | 0 / 0 | poke_poses fails | 368 -> 297 | 440 -> 169 |
| pants | 141 / 109 | 0 / 0 | poke_poses fails | 368 -> 367 | 783 -> 350 |
| shorts | 57 / 47 | 0 / 0 | poke_poses fails | 368 -> 367 | 354 -> 244 |
| jumpsuit | 165 / 169 | 0 / 28 | poke_poses fails | 368 -> 367 | 835 -> 387 |
| shoes | 241 / 67 | 4 / 0 | poke_poses fails | 368 -> 368 | 561 -> 175 |

Round 2's pants and jumpsuit also failed `hems_closed` (5 open loops) and the knee rule; grown from the hull, no
garment fails them. Grades, with Round 2's rule unchanged (verified = Garment Studio PASS and cloth check PASS at rest
and in every sampled frame; production = Steven's grade):
**intake 7, rest-clean 5, verified 0, production 0.** Rest-clean is a new, separate column (Garment Studio's rest
gate, 0 crossings and 0 self-crossings at rest); it is not "verified".

In the walk, the Round 2 pants and jumpsuit showed the jeans through the orange; grown from the hull they read as
solid cloth (`el_roble/shots/el_roble_r2_vs_r3_walk.png`). A web of cloth still hangs between the legs in the stride.

**A coarser hull (3,500 faces, max 22 mm outside).** All seven garments again, wrap 12: rest-clean 6 of 7 (the shoes
join; the jumpsuit still crosses itself 30 times at rest), fewer triangles (pants 1,712 vs 2,844) but more body
vertices poking through in the poses for every garment (Garment Studio: pants 32 vs 25, jumpsuit 68 vs 47). Verified
stays 0.

**Why motion still fails.** The hero's own skin crosses itself. With its inner layers left out, the hero's outer
surface has 272 self-crossings at rest (dreadlocks, pelvis) and 383, 724 and 706 in single frames of A_TPose,
Walk_Loop and Idle_Loop (dreadlocks, fingers, pelvis, legs; `el_roble/hero_outer_motion.json`). The hull, skinned
with the hero's weights, crosses itself in every clip too: least in Spell_Simple_Shoot (81), most in Pistol_Aim_Down
(819); mostly the left leg and the fingers it wraps into mittens (`el_roble/hull_motion.json`). The hero wears very
baggy, sagging jeans: the inner faces of the two legs come within 18 mm of each other at 0.7 m. The low crotch is
weighted about half to each thigh (up to 46% from the other leg; one left-calf vertex carries 28.7% calf_r). A garment
that follows this body by skinning inherits all of it. The production gate (0 crossings in every frame) needs a clean
rigged base body, or a cloth simulation with collisions; neither exists here.

Bug found and fixed on the way (failing-first: `failing_first/FAILING_FIRST_body_pick.txt`): the cloth check took the jumpsuit for the body. Garment
Studio's `--cull` keeps the body's vertex count, and the jumpsuit (1,951 vertices) outnumbered the hero.

NeDo: 0 runs. No NeDo file has arrived since Round 2's search (MISSING). The garments are labelled `source_type:
synthetic`; no network was trained on them.
