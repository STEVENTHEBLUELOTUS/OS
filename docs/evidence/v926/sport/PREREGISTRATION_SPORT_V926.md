# EDON sport lab V9.2.6: pre-registration

Written 2026-12-08, before any sport clip was authored or measured. Changes after this point are listed
at the end of the evidence README with the reason, never edited in here.

## What is made
Five synthetic, keyframed clips per character, authored in Blender 4.0.2 with the fight lab's rig
(IK wrists and ankles, FK pelvis and spine), sampled and exported at **60 fps**:

| clip | motion | prop |
|---|---|---|
| `Sport_Soccer_Kick` | approach, plant, instep kick toward a goal 11 m away | soccer ball, r = 0.110 m |
| `Sport_Basketball_Dribble` | stationary right-hand dribble, 4 bounces | basketball, r = 0.120 m |
| `Sport_Basketball_Shot` | free throw: dip, rise, one-hand release toward a ring 4.225 m ahead, 3.05 m high | basketball |
| `Sport_Baseball_Pitch` | set, leg lift, stride, overhand release toward home plate 18.44 m away | baseball, r = 0.0366 m |
| `Sport_Baseball_Swing` | stance, stride, swing, contact with a pitched ball | bat (0.84 m, barrel r 0.033 m) + baseball |

Characters: PR Flag V9.2.4 (`EDON_V9_2_4_PR_FLAG_TANGENTS_65J_19CLIPS.glb`, sha256 1db193e6...1258) and
Leo (`LEO_V926_ROOTED.glb`, sha256 03196e32...). Both run the same five clips.

**The clips are synthetic.** They are not motion capture. Props move on an analytic track: hand- or
bat-driven while held, then projectile motion under g = 9.81 m/s^2 with **no air drag and no spin**,
floor bounces with fixed restitution (soccer 0.80, basketball 0.83, baseball 0.50; illustrative values,
not measured). The bat-ball collision uses the collision-efficiency form
`v_out = q * v_pitch + (1 + q) * v_bat` with q = 0.2.

## Gates, every frame at 60 fps
- **S1 contact**: at each designated contact frame (kick, catch, push release, throw release, bat
  contact) the contact limb or bat is within 3 cm of the ball surface and penetrates it by at most 1.5 cm.
- **S2 hold**: in every hold window (ball in hand, bat in hands) the holding hand stays within 3 cm of
  the prop surface and penetrates it by at most 1.5 cm, at every frame.
- **S3 prop-body overlap**: the prop penetrates the athlete's body by at most 1 cm at every frame,
  excluding only the designated holding or contact limb inside its hold/contact window (for the bat,
  both hands throughout).
- **S4 launch consistency**: strikes (foot, bat): launch speed / striking speed in [0.8, 1.6] and launch
  direction within 35 degrees of the striking velocity (for the bat, the incoming pitch is included through
  the collision-efficiency form). Releases (dribble push, shot, pitch): launch speed / hand speed over the
  last contact frame in [0.85, 1.15].
- **S5 ballistics (export check)**: the prop track read back from the exported props GLB obeys g within
  1 mm (second differences of free-flight frames not spanning a bounce), every bounce keeps the horizontal
  velocity and scales the vertical velocity by the stated restitution within 1 %, and the ball centre is
  never more than 2 mm below its radius above the floor. S5 checks the authored track and its export;
  it is not a physics simulation.
- **S6 outcome**: soccer, the ball centre crosses the goal line inside the 7.32 x 2.44 m mouth shrunk by
  the ball radius; shot, the ball centre descends through the ring plane within 0.105 m (0.225 - 0.120) of
  the ring centre; dribble, every catch passes S1; pitch, the ball centre crosses the front of home plate
  with |lateral| <= 0.216 + r and height 0.45-1.10 m; swing, the bat touches the pitch on the barrel
  (outer 0.25 m) and the batted ball leaves within 45 degrees of the centre-field line, rising.
- **S7** planted-foot slide <= 2 cm over each planted interval; **S8** no foot more than 1 cm below the
  floor; **S9** centre of mass over the support polygon (reported only).

## Export
Clips are appended to each character's GLB with the existing bytes kept (`fight_lab/export_clips.py`).
Required: Khronos validator 0 errors 0 warnings; Blender re-import matches the authored pose within
1e-4 m at the check frames; the existing clips still match the source file (`blender_crossfile.py
--allow-extra-clips-in-b`). Props go to a separate GLB per clip (a ball node, and a bat node for the
swing, animated by translation and rotation), also Khronos 0/0.

## Certification
A sport clip counts toward Tier 1 of the 4,000-clip ledger only when S1-S8 and every export check pass
and the V9.2 deformation screen passes for that clip on that character.
