# V9.10.3: Round 1 of the council loop: the playable Mom slice

Local commit only (not pushed: push, spending and the animals' destination are Steven's decisions). Deadline set by
Steven: 12-21 11:59 PM ET (12-22 04:59 UTC). **Perfect: 0** until Steven grades it. **Tablet: NOT RUN** (no tablet
here; the phone-size run below is a 390 x 844 window on this machine, not a device). AgentGPT's 26 + 6 gate register
is not readable from here: its score (6/26 + 1/6) is UNVERIFIED (REPORTED); the checks below are the slice's own.

Labels: VERIFIED (measured here, file cited), CONTRADICTED (a claim the bytes do not give), ARITHMETIC ONLY,
UNVERIFIED (REPORTED), NOT RUN, MISSING.

## 1. Round 1 in one table

| item | value |
|---|---|
| round | 1 (12-19 evening to 12-20 morning, UTC) |
| prompt | make Sigma's Mom map playable: map + hero + rig/animations + core mechanics, checked by a bot play-test with shots at desktop and phone sizes; grade what the council handed in (YoungPharaoh v1/v2, dataset ingestion v1/v2, LIDAR_URBAN, BASE_OUTFITS); count the animation library toward 4,000; put Steven's 12-19 training rule in code; run the 300-role swarm (`docs/rounds/ROUNDS.md` holds the prompt in full) |
| swarm | waves 1-2: 8 instances spawned; wave 1's 5 were cut by the 5-hour usage limit (36 files salvaged, tasks requeued), wave 2's 3 finished; 3 packets merged (103 new ledger results, 0 conflicts), 2 council packets ingested (Ezra 29 results, AgentGPT relay 14 REPORTED); 8 of 8 instances dispelled; $0 spent. Wave 3 (3 instances) was started for Round 2 before this commit |
| slice checks | run 1: 14 of 19; run 2: 17 of 19; run 3 (clean rebuild): 19 of 20 at desktop and at phone size; the one fail, `clip_floors`, is the sprint clip's own foot slide (0.571 of the body at its matched speed), flagged on purpose (section 2.3) |
| tests | full suite 574 passed, 0 failed (with `EDON_GODOT` set, so the Godot contact test ran); new this round: 7 + 6 + 5 + 7 + 13 + 11 (slice fixes, slice build, census, training policy, swarm, outfit fixes) |
| animation library | 48 moving motions by name of 4,000 (gap 3,952); 142 distinct motions; 2,929 clip instances in 116 files (section 4) |
| training | rule in code (`training_policy.py`, 7 tests); no lane trained here this round: Kaggle not reachable, no GPU, AgentGPT's V15 run UNKNOWN (section 5) |
| quota | this machine: 8 swarm instances in the usage window 01:21-06:21 UTC (budget 12), $0; AgentGPT relayed Meshy 279 credits, ChatGPT 13% of 5 h / 86% weekly (UNVERIFIED (REPORTED)) |

## 2. The Mom slice

`edon_studio/map_maker/mom_slice.py build` copies Sigma's Mom Godot project (never edited in place; refused if any
texture import does not generate mipmaps, so it is built from Ezra's mipmap-fixed copy) and points the copy's main
scene at `map_maker/godot/mom/mom_slice.gd`. Sigma's `map_loader.gd` builds the city unchanged (12,773 elements,
1,692 colliders). The slice adds:

- the hero (`hero_sagging.glb`, sha256 b16822f959c5..., 65 joints, 43 clips) on a CharacterBody3D with its fitted
  capsule (0.43 x 1.80 m, V9.10.2) and `mom_player.gd`: walk / jog / sprint at the speed each clip steps at, jump,
  step-ups (curbs, the colmado step), swimming at the hero's waterline, riding on a socket;
- the trolley (41 parts) on Calle Loiza with a ride socket, which pulls in at the parada and carries the hero 44 m;
- Mami and tio: two dressed mannequin rigs (sha256 e22bbb565b02..., abd0b06fff83...), placed idle. They are
  QUARANTINED stand-ins (their garments fail the poke gates: `grades/LIDAR_OUTFITS_GRADE.md`). Their body primitive
  has no material in the GLB, and Godot's importer gives such a primitive a white default material, so the slice
  paints that one surface skin (slice only; the GLBs are not changed);
- the errands "Los mandados de Mami": ride the trolley, buy bread at the colmado, bring it to tio (the lifeguard),
  swim to the buoy; a HUD with the list and a prompt.

Human controls: W A S D or arrows, Shift sprint, Ctrl walk, Space jump, E interact, Q or the mouse turns the camera.
No touch controls yet (Round 2).

`run` imports the copy and plays it with the bot (`--mom-play-test`), under xvfb with `--fixed-fps 60`; the bot uses
the same controller as a person. `verify REPORT.json` exits 0 only if every check passed.

```
cd edon_studio
python3 -I map_maker/mom_slice.py build MOM_GODOT_PROJECT HERO.glb OUT --npc mami=MAMI.glb --npc tio=TIO.glb
python3 -I map_maker/mom_slice.py run OUT --godot GODOT_4_4_1 --resolution 1280x720 --tag desktop
python3 -I map_maker/mom_slice.py run OUT --godot GODOT_4_4_1 --resolution 390x844 --tag phone
python3 -I map_maker/mom_slice.py verify OUT/runs/desktop/REPORT.json
```

### 2.1 Checks, run by run

| check | rule | run 1 | run 2 | run 3 desktop 1280x720 | run 3 phone 390x844 | run 3 value |
|---|---|---|---|---|---|---|
| map_built | >= 12773 / 1692 (Sigma's counts) | PASS | PASS | PASS | PASS | 12773 elements, 1692 colliders |
| element_index | every element's node found in Sigma's build order | PASS | PASS | PASS | PASS | 0 |
| trolley_parts | moving trolley parts regrouped | PASS | PASS | PASS | PASS | 41 |
| hero_loaded | the hero GLB loads | PASS | PASS | PASS | PASS | None |
| hero_clips | 65 bones and every clip the slice plays | PASS | PASS | PASS | PASS | 11 of 11 needed, 65 joints, 43 clips |
| clip_speeds | stance-foot speed measured per clip (m/s) | PASS | PASS | PASS | PASS | Jog 5.78 m/s, Sprint 4.93 m/s, Walk 0.98 m/s |
| interact_board | the interaction happens where the errand says | PASS | PASS | PASS | PASS | board |
| interact_pickup | the interaction happens where the errand says | PASS | PASS | PASS | PASS | pickup |
| interact_deliver | the interaction happens where the errand says | PASS | PASS | PASS | PASS | deliver |
| jump | apex >= 0.45 m, back down within 1.6 s | FAIL | PASS | PASS | PASS | apex 0.952 m, 0.883 s |
| trolley_at_parada | the trolley pulls in and stops at the parada | PASS | PASS | PASS | PASS | None |
| ride | the hero rides the socket the whole way (>= 40 m) | FAIL | PASS | PASS | PASS | 44.0 m, socket error 0.0 m, 678 ticks |
| counter_blocks | walking into the counter: through it by <= 3 cm | PASS | PASS | PASS | PASS | 0.0 |
| no_stuck | the bot never stalls on a route step | FAIL | PASS | PASS | PASS | 0 stalls |
| step_ups | curbs and shop steps climbed | PASS | PASS | PASS | PASS | 3 |
| swim | swims at the waterline within 3 cm | PASS | PASS | PASS | PASS | 646 ticks, waterline error 0.0014 m |
| errands_complete | all four errands | PASS | PASS | PASS | PASS | 4 of 4 |
| foot_slide | walking straight, speed-matched: the planted point slides <= max(15%, the clip's own floor + 10 points) of the body | FAIL | FAIL | PASS | PASS | walk 0.117, jog 0.100, sprint 0.509 of the body (bounds 0.15 / 0.15 / 0.671) |
| foot_slide_control | the same walk at 1.45x without speed matching slides more (the fix is what keeps the foot planted) | FAIL | FAIL | PASS | PASS | walk at 1.45x unmatched 0.3098 (391 samples) |
| clip_floors | each locomotion clip can be planted by speed alone: its own slide at the matched speed <= 15% (else the clip needs foot-lock IK or a better clip) | - | - | FAIL | FAIL | Jog 0.0476, Sprint 0.5706, Walk 0.0409 |

Run 1 and run 2 were the first build (19 checks; run 1's report was replaced by run 2's, its results are from the log). Run 3 is the clean rebuild whose PROVENANCE.json matches the committed scripts (`play/`). Frame wall time under xvfb software GL (not a device measurement): desktop p50 80.689 ms, p95 176.324 ms; phone p50 48.035 ms, p95 128.725 ms. In run 3's phone shots the HUD's errand lines run past the 390 px edge: a Round 2 defect.

### 2.2 What each failure was, and the fix (each fix has a test that fails on the code before it)

| run | failure | cause | fix | test / evidence |
|---|---|---|---|---|
| 0 | parse error, then a silent hang | `player` untyped (`player.skel` unparsable); a `CharacterBody3D.new()` put into a typed `PlayerScript` variable failed inside `_make_player` and `_ready` went on, flooding nil errors | `var player: PlayerScript`, `PlayerScript.new()`; `ready_ok` checks every object; a wall-time limit; progress lines; the log streamed | both scripts pass `--check-only`; run 1 completes |
| 1 | jump read 0 | the check took the landing after the spawn drop | the first landing after a jump event | run 2: apex 0.952 m, 0.883 s in the air |
| 1 | ride error 0.10 m | measured after the trolley moved that tick (one tick of motion) | measured before the trolley moves | run 2: 0.0 m over 678 ticks, 44 m |
| 1 | camera inside the trolley and the hero (shot 03) | the ride camera's yaw mirrored; the spring arm hit the hero | yaw PI/2 - 0.6, the hero excluded from the arm | shot 03 of runs 2 and 3 |
| 1 | stuck at a sidewalk edge (0.08 m) | the capsule meets the edge at ~51 degrees (> 46 floor angle); the step-up probe was shorter than the capsule radius | probe past the radius + 6 cm, lift by the measured step height | run 2: no stalls, 2 step-ups |
| 1 | walk slide 1.43 (about root 2) | `end_ride` kept the socket's rotation: the hero walked at an angle to its facing after the ride | the body's basis reset at the ride's end | `test_end_ride_drops_the_socket_rotation`; run 2 walk without it |
| 2 | Mami and tio white | the paint looked for surfaces with no material; Godot had given them its white default | detect the importer default (unnamed, untextured, white) | `test_npc_paint_finds_the_importer_default_material`; run 3 notes and shots 01, 05 |
| 2 | foot slide measured wrong: the 1.45x control slid less than the matched walk (0.40 vs 0.48) | the game took the lower ankle on every tick, flight and toe-off included; the calibration took ankles only, so the walk's toe-off (ball planted, ankle lifting) read as 31% slide and the walk's speed as 0.83 m/s | one rule for both: the planted point is each foot's ankle or ball, whichever is nearest its own lowest height in the clip, within 3.5 cm (`pick_contact`); ticks with no planted point are not slide; turning ticks are reported apart | `test_calibration_uses_the_planted_point_not_the_ankle`, `test_game_measures_slide_with_the_calibration_rule`, `test_pick_contact_runs_in_godot`; offline table in 2.3 |
| 2 | jog speed picked the sprint clip | clips chosen by speed thresholds; measured by the planted point, the sprint clip steps slower (5.23 m/s) than the jog (5.82) | the clip is chosen by gait; the sprint is kept 15% faster than the jog (its clip plays faster to match) | `test_clip_is_chosen_by_gait_and_the_sprint_is_faster_than_the_jog` |

The five text tests were run against the pre-fix scripts (rebuilt by undoing this round's exact edits): 5 of 5 fail
there and pass now. The Godot test (`EDON_GODOT=<binary>`) fails on the old code too (`pick_contact` did not exist).

### 2.3 The clips' own foot slide (offline, numpy forward kinematics, 120 Hz)

The planted point's mean |velocity + body velocity| over the contacts, divided by the body speed, at the speed that
matches the clip: what speed matching cannot remove.

| clip | ankle only: speed, floor | ankle or ball: speed, floor | contact time per loop |
|---|---|---|---|
| Walk_Loop | 0.827 m/s, 0.317 | 0.981 m/s, 0.033 | 1.292 s (97% of the loop) |
| Jog_Fwd_Loop | 5.450 m/s, 0.066 | 5.816 m/s, 0.049 | 0.300 s (33%; the rest is flight) |
| Sprint_Loop | 4.675 m/s, 0.642 | 5.234 m/s, 0.630 | 0.250 s (38%) |

The walk and the jog can be planted by speed alone. The sprint cannot: its planted foot first moves slowly and then
whips back (about -2 m/s, then -8 to -9 m/s), a clip defect. `clip_floors` fails on it on purpose; the fix is a foot
lock (two-bone IK holding the planted point), which wave 3's ANM-07 instance is building as a proposal for Round 2.

## 3. Grades of what the council handed in

- YoungPharaoh v1 and YoungPharaohOS v2: `grades/YP_GRADE.md` (17 PASS / 11 FAIL; AgentGPT's 0.15% penetration,
  0.002 m and 1.30 figures are in neither archive; v2 did not fix the 3-D cloth, the edge test or reproducibility; the
  Portcullis bypass is confirmed and a patch proposed).
- Dataset ingestion v1 and v2: `grades/DS_GRADE.md` (v2 supersedes v1 only for the 12-19 rule; five v2 claims
  CONTRADICTED; a patch with a failing-first test is proposed; the rule itself is now `training_policy.py`).
- LIDAR_URBAN and BASE_OUTFITS: `grades/LIDAR_OUTFITS_GRADE.md` (lidar intake PASS, production QUARANTINE; outfits
  inside out as delivered, 2 of 11 garments pass every gate after this round's garment fixes).

## 4. Animation library toward 4,000 (`acceptance/anim_census.py`)

Every glTF animation in every GLB on this machine (the scratch folder and the uploads), counted from bytes:
`census/census_r1.json`, labels `census/labels_r1.json`.

| count | value |
|---|---|
| files with clips (distinct by sha256) | 116 (147 more are byte duplicates) |
| clip instances | 2,929 |
| distinct by bytes | 1,610 |
| distinct motions (rotation curves, 1 ms / 1e-3) | 142 (129 moving, 13 pose holds) |
| distinct names | 53 |
| **moving motions by name (the library size)** | **48** |
| edited variants of a named motion (loop fixes, re-fits) | 81 |
| target / gap | 4,000 / 3,952 |
| by source type | UNLABELLED 2,494 instances, 129 motions (the 43 UAL clips: their capture method is not stated anywhere here); synthetic 435 instances, 13 motions (the 10 procedural screen clips of the V9.2/V9.8 QA) |

The same 43 clips on 56 rigs are 2,400-odd instances and still 43 animations; the census never counts instances
toward the target. The plan to 4,000 (licence-clean sources, measured counts, retarget paths) is wave 3's ANM-02
task; every round re-runs the census.

## 5. Training (Steven 12-19)

Steven's rule, verbatim: "real + synthetic + simulated + integrated-reality training ALL allowed, provided every
example is labeled by source type, validation stays frozen real-only, promotion only on measured improvement, and
no regression ever replaces the best checkpoint/model."

`edon_studio/training_policy.py` is that rule in code: `label()` takes each row's source type from the registry (a
row that states another type, an unknown source, a missing group or a repeated id is refused); `FrozenVal.freeze()`
picks whole groups of real rows (sha256 of seed and group), writes the manifest once with the hashes of its groups
and rows, never overwrites it, and `split()` refuses a val row that is missing, not real, or in a moved group, and
an edited manifest; `Registry.propose()` promotes only a strictly better measurement on the same frozen val and
metric (verdicts PROMOTED_BASELINE, PROMOTED, REJECTED_TIE, REJECTED_REGRESSION, REFUSED_VAL_MISMATCH,
REFUSED_METRIC_MISMATCH, REFUSED_NO_MEASUREMENT); checkpoints are content-addressed and never overwritten, the best
pointer is replaced atomically, the history is append-only. 7 tests.

Lanes: none trained on this machine this round. Kaggle is not reachable from here (its host is not in this
sandbox's network allowlist); there is no GPU; AgentGPT's V15 run 20261219T202010Z is UNKNOWN (no bytes here). Wave 3's
TRN-21 instance is listing which lane could start on this CPU under the rule, with its real-only val groups.

## 6. The swarm (`docs/agentic/EDON_AGENTIC_300.md`)

300 roles (12 squads of 25), run as waves of temporary instances: a brief per instance, heartbeats, one packet
(`edon.packet/1`) each, a merge that dedupes and flags conflicts, then the instance is dispelled. Designed vs run is
in the design doc; the run's state for this round: `agentic/status.json`, `agentic/instances_run1219.json`,
`agentic/ledger_run1219.json` (136 results with their labels and sources, 11 open questions, 35 lessons, 21
decisions). 60,000 is the factory's role capacity (200 x 300), not a number of agents run: 8 instances ran in Round 1,
at most 3 at once, within the usage window's budget of 12.

## 7. Not run / open

- Tablet: NOT RUN. Android build and frame times on a device: NOT RUN (no Android SDK host reachable here).
- Frame times here are xvfb software GL on 4 cores (p50/p95 in each REPORT.json): not a device measurement.
- The sprint's own slide (clip defect): foot-lock IK, Round 2.
- Touch controls, footsteps per surface and the audio departments (Gemini): Round 2 prompt; the roster has no audio
  squad yet (a design decision for Steven and Sigma).
- Mami and tio stay quarantined stand-ins; their idle clips and garment repairs are open.
- AgentGPT's 26 + 6 register: not readable here.

## 8. Files

New:
- `edon_studio/map_maker/mom_slice.py`, `edon_studio/map_maker/godot/mom/mom_slice.gd`, `mom_player.gd`
- `edon_studio/acceptance/anim_census.py`, `edon_studio/acceptance/outfit_prep.py`, `edon_studio/training_policy.py`
- `edon_studio/agentic/` (`roster.py`, `core.py`, `edon_agents.py`, `__init__.py`), `docs/agentic/EDON_AGENTIC_300.md`
- tests: `test_mom_contact_v9103.py` (7), `test_mom_slice_v9103.py` (6), `test_anim_census_v9103.py` (5),
  `test_training_policy_v9103.py` (7), `test_agentic_v9103.py` (13), `test_outfit_fixes_v9103.py` (11)
- `docs/rounds/ROUNDS.md`; this folder: `play/` (run 3's REPORT.json and shots at both sizes, PROVENANCE.json),
  `census/` (census_r1.json, labels_r1.json), `grades/` (YP, DS, LIDAR_OUTFITS, ORION), `agentic/` (status,
  instances, ledger export)

Changed: `edon_studio/edon_garment.py` (orient_outward, push_out; the Python `fit` keeps V9.10.2), 
`edon_studio/acceptance/garment_studio.py` (CLI defaults on), `edon_studio/tests/test_garment_v97.py` (pins
`--no-push-out` for the V9.7 case), `CLAUDE.md` (V9.10.3 pointer and layout).

Not committed (scratch only): the slice builds and their Godot imports, the NPC and hero GLBs (by SHA-256 above),
the uploads, the swarm's workspaces.
