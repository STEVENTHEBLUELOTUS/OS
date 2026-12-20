# Boriken council loop: rounds, scoreboard, next prompt

Deadline (Steven): 12-21 11:59 PM ET = 12-22 04:59 UTC. Every round: (1) the round's prompt is written here;
(2) the swarm builds in waves of temporary instances (`docs/agentic/EDON_AGENTIC_300.md`); (3) every result is graded
against the checks with evidence and failing-first tests; (4) each instance hands back one packet and is dispelled;
(5) Ezra merges, dedupes, runs the full suite and commits locally; (6) this scoreboard and the next prompt.
Standing rules: **perfect 0** until Steven grades; **tablet NOT RUN** until run on a tablet; no push, no spending,
no destination choice without Steven; AgentGPT's 26 + 6 register is not readable here (its scores are REPORTED).

## Scoreboard

| round | closed (UTC) | slice checks (desktop / phone) | full suite | animation library (moving by name / 4,000) | swarm (spawned / finished / cut / packets merged) | training | quota | commit |
|---|---|---|---|---|---|---|---|---|
| 1 | 12-20 | run 1: 14 / 19; run 2: 17 / 19; run 3 (clean build): **19 / 20** and **19 / 20** (the fail: `clip_floors`, the sprint clip's own slide 0.571) | 574 passed, 0 failed | 48 (gap 3,952; 142 distinct motions, 2,929 instances) | 8 / 3 / 5 (requeued) / 3, plus 2 council ingests | `training_policy.py` in code; no lane run here (Kaggle unreachable, no GPU); V15 REPORTED | 8 of 12 instances in the 01:21-06:21 window; $0 | this commit (V9.10.3 Round 1) |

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

## Round 2 prompt (next; ordered by deadline impact)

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
