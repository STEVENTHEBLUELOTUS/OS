# EDON sport lab V9.2.6: results

Pre-registration: `PREREGISTRATION_SPORT_V926.md` (sha256 f38936b9...a1120, written before any clip).
Tool: `edon_studio/sport_lab/sport_author.py` (Blender 4.0.2), physics `sport_physics.py`, props
`props_glb.py`. Clips are **synthetic** (keyframed IK, 60 fps), not motion capture. Props follow analytic
tracks: hand-, foot- or bat-driven while in contact, then projectile flight with floor bounces (g = 9.81 m/s^2,
no drag, no spin). Hands are placed on props by a closed loop on the measured mesh gap.

## Results (each clip on each character; `<character>/<clip>/sport_report.json`, renders in `sequence.png`)

| clip | PR Flag | Leo |
|---|---|---|
| Sport_Soccer_Kick | **all gates pass** | **all gates pass** |
| Sport_Basketball_Dribble | **all gates pass** | **all gates pass** |
| Sport_Basketball_Shot | **all gates pass** | fails S4 (release ratio 0.76) |
| Sport_Baseball_Pitch | fails S2 (fingers 2.6 cm into the ball), S4 (ratio 1.34) | fails S2 (2.6 cm), S4 (1.47) |
| Sport_Baseball_Swing | fails S2 (grip 2.0 cm into the handle) | fails S2 (1.6 cm), S3 (bat 6.0 cm into the head, follow-through) |

**5 of 10 clips pass every lab gate.** The V9.2 deformation screen (in the final files, `../final/qa/`) passes all
five sport clips on PR Flag; on Leo only the dribble (his arm part `LeoV16#2` and leg part `LeoV16#4` exceed the
screen, as many of his own template clips do). Tier 1 (lab gates + screen + export checks): PR Flag kick,
dribble and free throw; Leo dribble. **4 sport clips are Tier 1.**

| | kick | dribble | shot | pitch | swing |
|---|---|---|---|---|---|
| S1 contact gap (<= 3 cm) | 0.3 cm | 0.2 / 0.6 cm | n/a | n/a | 0.2 cm (bat-ball) |
| S2 worst hold penetration (<= 1.5 cm) | n/a | 0.0 | 0.25 / 0.0 cm | 2.6 cm | 2.0 / 1.6 cm |
| S3 prop-body overlap (<= 1 cm) | 0.0 | 0.0 | 0.5 / 0.0 cm | 0.0 | 0.2 / 6.0 cm |
| S4 launch ratio | 1.20 (strike) | 1.03 / 1.09 | 0.98 / 0.76 | 1.34 / 1.47 | 1.45 (bat, includes pitch) |
| S5 export gravity residual (<= 1 mm) | 1.9e-6 m | < 1e-7 m | < 1e-6 m | 1.9e-6 m | < 4e-6 m |
| S6 outcome | goal, 1.0 m high, 1.6 m right of centre | 3 catches + loop | through the ring centre | strike zone, 0.80 m | barrel contact, 2-3 degrees off centre field |
| S7 foot slide (<= 2 cm) | 0.6 / 0.4 cm | 0.0 | 0.1 / 0.0 cm | 0.1 / 0.0 cm | 1.7 / 0.0 cm |
| S8 floor (<= 1 cm) | 0.19 / 0.0 cm | 0.0 | 0.0 | 0.08 / 0.0 cm | 0.03 / 0.0 cm |
| deformation screen | pass / FLAGGED | pass / pass | pass / FLAGGED | pass / FLAGGED | pass / FLAGGED |

Where two numbers are given they are PR Flag / Leo. S9 (centre of mass over support, report only)
ranges from 0.38 (soccer run-up, mostly single support or airborne) to 1.0 (dribble, free throw).

## What the numbers mean, and limits
- S4 for strikes is partly by construction. The soccer ball's launch speed is set to 1.2x the measured
  foot speed, and the batted ball uses `v = 0.2 v_pitch + 1.2 v_bat`. The gate still checks that the limb
  actually moves that fast, in that direction, at the contact frame. S6 outcomes are aimed: the launch is
  solved to reach the target, so S6 confirms the track, not skill.
- S5 checks the exported props GLB read back (float32): it shows the file holds a physical track. It is
  not a physics simulation.
- **Baseball failures share a cause.** The fingers do not curl (PR Flag's finger joints carry no skin
  weights) and hand orientation is not keyed, so a flat hand cannot wrap a 1.4 cm handle (S2) or pinch a
  3.7 cm ball without the fingers sinking in (S2). During the throw the ball also slides along the fingers,
  so the hand surface lags the ball at release (S4). These need wrist rotation keys and finger curl on a
  rig whose fingers are weighted.
- Leo's swing follow-through brings the bat into his head (taller character, same key offsets). Leo's
  free-throw push makes the hand surface move faster than the ball over the last frame (ratio 0.76).

## Changes made after seeing results (disclosed)
1. The S4 "hand speed" is measured on the hand surface within **1 cm** of the ball (5 nearest vertices if
   fewer than 3). An earlier draft of the code used 3 cm, which includes palm vertices that are not touching a
   small ball. Both values are in every report (`ratio_3cm_patch`); no clip's verdict changes between them
   (largest difference 0.04).
2. Hand vertex membership counts a vertex as part of the hand when its hand-bone weights sum past 0.5, or
   any single one passes 0.3. Leo's smooth finger weights left fingertip vertices out under the
   single-bone rule, and they were counted as body overlap.
3. The hold windows were split into one window per contact run. The first version spanned the dribble's
   flights, and measured the hand against a ball 50 cm away.
4. Rig fix (not a gate change): the IK pole targets were fixed in root space, so once the athlete had
   travelled past them (the 2 m soccer run-up) the knees and elbows inverted. The first export flagged the kick
   on the deformation screen (compression 0.196 on PR Flag, 0.023 on Leo). The poles now travel with the
   pelvis, and PR Flag's kick passes (0.359). The fight lab has the same static poles; its fighters move at most
   about 0.4 m, so the poles stay in front, and all five fight clips pass the screen on PR Flag. It is still
   listed as a known limit.
Choreography was iterated freely (that is authoring); the gates and their limits were not changed.

## Export
The sport clips are appended to `PR_FLAG_V926.glb` and `LEO_V926.glb` with the existing bytes kept (see
`../final2/`). Each clip's props are in their own GLB (`<character>/<clip>/props.glb`, Khronos-validated),
in the same glTF frame as the character.
