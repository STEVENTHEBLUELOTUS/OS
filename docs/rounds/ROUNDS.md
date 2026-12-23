# Boriken council loop: rounds, scoreboard, next prompt

**From 12-23 the loop continues in `docs/island/ISLAND_LOOP.md`** (Steven's whole-island directive, until January 6,
2027). This file keeps the history of Rounds 1-3.

Deadline (Steven): the Mom prototype is due 12-21 11:59 PM ET = 12-22 04:59 UTC; then the hill-climb runs on to
12-22 11:59 PM ET = 12-23 04:59 UTC (Steven, 12-20: deadline extended; three prototypes, a mega-merge). Every round: (1) the round's prompt is written here;
(2) the swarm builds in waves of temporary instances (`docs/agentic/EDON_AGENTIC_300.md`); (3) every result is graded
against the checks with evidence and failing-first tests; (4) each instance hands back one packet and is dispelled;
(5) Ezra merges, dedupes, runs the full suite and commits locally; (6) this scoreboard and the next prompt.
Standing rules: **perfect 0** until Steven grades; **tablet NOT RUN** until run on a tablet; no push, no spending,
no destination choice without Steven; AgentGPT's 26 + 6 register is not readable here (its scores are REPORTED).

## Scoreboard

| round | closed (UTC) | slice checks (desktop / phone) | full suite | animation library (moving by name / 4,000) | swarm (spawned / finished / cut / packets merged) | training | quota | commit |
|---|---|---|---|---|---|---|---|---|
| 1 | 12-20 | run 1: 14 / 19; run 2: 17 / 19; run 3 (clean build): **19 / 20** and **19 / 20** (the fail: `clip_floors`, the sprint clip's own slide 0.571) | 574 passed, 0 failed | 48 (gap 3,952; 142 distinct motions, 2,929 instances) | 8 / 3 / 5 (requeued) / 3, plus 2 council ingests | `training_policy.py` in code; no lane run here (Kaggle unreachable, no GPU); V15 REPORTED | 8 of 12 instances in the 01:21-06:21 window; $0 | this commit (V9.10.3 Round 1) |
| 2 | 12-20 | r3 (clean build): **22 / 23** and **22 / 23**, touch **16 / 16** (the fail: `clip_floors`, the sprint clip's own slide 0.571; with the foot lock the drawn sprint foot slides 0.046) | 603 passed, 1 skipped (ipctk; 4 pass in its venv), 0 failed | 178 (gap 3,822; 276 distinct motions, 3,108 instances; +125 CMU retargets) | 6 / 6 / 0 / 6, plus 2 relay ingests (AgentGPT rev 15-20, 21-22) | lidar_v4 CPU lane: 6 runs, best hgb-realonly 0.5508 balanced accuracy on the frozen real-only val, re-graded by Ezra 6/6; 2 promotions within noise | wave 3: 3 instances in 01:21-06:21 (11 of 12 with Round 1's), wave 4: 3 in 09:48-14:48; $0; one 5-hour usage stop | this commit (V9.10.4 Round 2) |
| 3 | 12-23 (cut short 12-20 19:55 by the 5-hour usage limit) | unchanged (no Mom work merged) | 608 passed, 5 skipped, 0 failed (+ 11 cloth/hull tests in the ipctk venv) | 178 (unchanged; census r3 not run) | wave 5: 3 / 0 / 3 (saved, unreviewed) / 0; wave 6 not spawned; roster 400 | none | 3 instances in 15:01-20:01; $0; one 5-hour usage stop | this commit (V9.10.5 Round 3) |

### Per prototype (from Round 2; Steven 12-20: three prototypes, controls fixed; graded intake / verified / production)

| round | Mom prototype (due 12-22 04:59 UTC) | El Roble / Orion prototype | Map Maker / Character Maker prototype |
|---|---|---|---|
| 2 | bot play-test 22 / 23 (desktop), 22 / 23 (390 x 844 window), touch 16 / 16 (injected events); keyboard + touch controls in; foot lock in; verified by the bot, production 0 (Steven grades); tablet NOT RUN | outfits: 7 garments, intake 7 / verified 0 / production 0 (every one fails the poke gates and the cloth check on the dressed hero; NeDo MISSING, 0 runs); prison-yard slice: not started; controls: none yet | world: interior test 19 / 19 with the door-ground fix, streaming and slice checks as V9.10.2; Garment Studio V9.10.4 + the cloth check; animation library 178 / 4,000; editor controls: not built |
| 3 | unchanged; SFX (wave 5) saved, unreviewed; parkour, gamepad, sprint clip not started | base body: the hero's hull PASS (one shell, 0 self-crossings); outfits grown from it: intake 7, rest-clean 5 (6 on a coarser hull), verified 0, production 0; prison yard (wave 5) saved, unreviewed | editor and character maker (wave 5) saved, unreviewed |

How the three animation counts relate (AgentGPT asked to reconcile 3,858 vs 3,871): 4,000 - 142 = 3,858 counts every
distinct motion, the 13 pose holds and the 81 edited variants included; 4,000 - 129 = 3,871 (Ezra's first figure)
drops the pose holds; 4,000 - 48 = 3,952 counts motions by name, so a loop-fixed or re-fitted copy of Walk_Loop is
not a new animation. The library size used from Round 1 on is the last one.

The Mom slice's checks, by id (the two run-2 non-passes AgentGPT asked for were `foot_slide` and
`foot_slide_control`; both pass in run 3): map_built, element_index, trolley_parts, hero_loaded, hero_clips,
clip_speeds, interact_board, interact_pickup, interact_deliver, jump, trolley_at_parada, ride, counter_blocks,
no_stuck, step_ups, swim, errands_complete, foot_slide, foot_slide_control, clip_floors (run 3's only fail).

## Round 1 prompt (as run)

Make Sigma's Mom map playable as a slice: map + hero + rig/animations + core mechanics. The hero walks, jogs,
sprints, jumps, climbs curbs, swims and rides the trolley on the Mom map; Mami and tio stand where the errands need
them; a bot plays the four errands through the same controller a person uses and checks every gate, with shots at
desktop and phone sizes. Grade what the council handed in (YoungPharaoh v1/v2, dataset ingestion v1/v2,
LIDAR_URBAN, BASE_OUTFITS) from bytes. Count the animation library toward 4,000 from bytes. Put Steven's 12-19
training rule in code. Run the 300-role swarm's first waves.

## Round 2 prompt (as run; results in `docs/evidence/v9104_round2/README.md`)

1. **Foot lock for the sprint.** Integrate wave 3's ANM-07 proposal (two-bone IK holding the planted point) into
   `mom_player.gd` with a failing-first test; add a check that the sprint's planted point slides <= 15% of the body
   with the lock; keep `clip_floors` reporting the clip's own defect.
2. **Touch and phone.** On-screen stick, jump and interact buttons for tablets and phones, tested headless with
   injected touch events; the HUD wraps at phone width (run 3's phone shots cut the errand lines at 390 px).
   Tablet stays NOT RUN until Steven runs it.
3. **El Roble inmate outfits (Steven, direct).** NeDo has no bytes on this machine (no code, weights or docs):
   NeDo runs NOT RUN, MISSING. Build the set from the ORION lineups with Edon's own tools (garments grown from the
   rig's body by its skin weights, labelled synthetic), fit them with Garment Studio on the bare rigs, run the poke
   and cloth checks, label the rows under the 12-19 rule, and ask Steven for NeDo's files.
4. **ORION GDD v1.3.** Graded (`docs/evidence/v9103_mom_slice/grades/ORION_GDD_GRADE.md`); El Roble yard and the
   Olympus Club block as reference-only Map Maker blockouts; the domino mini-game spec from section 6B.
5. **4,000 animations.** Wave 3's ANM-02 plan (licence-clean sources, measured counts, retarget paths); census r2.
6. **Training.** Wave 3's TRN-21 inventory; the first CPU lane under `training_policy.py`, or NOT RUN with its
   blocker; AgentGPT's V15 receipt kept as REPORTED until its bytes arrive.
7. **Council.** AgentGPT's relays (register revisions 15-20, rounds 3-11) ingested as REPORTED; their evidence zips
   are not on this machine.

## Round 3 prompt (next; Steven 12-20: the mega-merge, three prototypes with controls fixed; ordered by deadline)

Received at Round 2's close: AgentGPT's relays rev 23 (rounds 17-18) and rev 24 (rounds 19-20), and Steven's two
12-20 directions (three prototypes, the mega-merge; the deadline extended to 12-22 11:59 PM ET with the Mom prototype
still due 12-21; new lanes SFX, physics, gameplay). Inputs from Perplexity, Grok and Gemini arrive through Steven or
Sigma: integrated with credit, UNVERIFIED (REPORTED) until their bytes are checked.

1. **Mom prototype (due 12-22 04:59 UTC).** Close `clip_floors` with a better sprint (a CMU run with its floor fixed, or
   Steven's say on the lock). SFX lane: footsteps per surface (street, sidewalk, sand, water, interior floor), the
   trolley, sea and street ambience, UI sounds, spatial (3-D) players; licence-clean only (made in code or CC0), each
   sound labelled by source, a play-test check that every planted step plays its surface's sound; the count toward
   100+ distinct sounds from bytes. Tiered parkour: step-up (in), vault (<= 1 m), ledge climb (<= 2 m), each with a
   bot check. Controls fixed and play-tested: keyboard, touch (injected), gamepad if Godot's input map allows it
   headless. Tablet stays NOT RUN.
2. **El Roble / Orion prototype.** A clean base body first: the outer hull of the hero (one shell, no inner layers,
   0 self-crossings, weights copied), checked with `cloth_ipc_check.py` before any garment; then the seven garments
   re-grown, re-fitted and graded (intake / verified / production; production only with 0 crossings at rest and in
   every sampled frame). The prison-yard slice (ORION concepts reference only): yard, fence, cell block, guard tower,
   court, domino tables; the Mom slice's controller and bot with checks; inmates in the outfits that pass. NeDo stays
   MISSING until its files arrive.
3. **Map Maker / Character Maker prototype.** Editor controls with a bot test: fly camera, select, place, move and
   delete an item, save and load a layout; Character Maker: body + garments + clip preview with keyboard and touch.
   The 126 CMU clips imported in Godot with a contact sheet; census r3; the full CMU set waits on Steven.
4. **Physics.** The cloth check stays the garment gate; collisions per prototype in the play-tests; ragdoll and
   vehicle only where a prototype uses them.
5. **Training.** V16's continuation stays REPORTED until receipts arrive (Map Kind 516,245,259 parameters; sdot00
   exhausted 30:01 / 30 h; sigmamuse unverified); local CPU lanes under `training_policy.py`; Steven's promotion-rule
   answer (gain > 0, or a bootstrap lower bound > 0).
6. **Council.** Ingest relays rev 23-24 as REPORTED; ask for their zips; the swarm's window accounting fix
   (failing-first).
