# Boriken — what the design document asks of the rigs and clips (planning notes, V9.4)

Read from Steven's Master GDD v1.0 and v1.1 (2026-12-09). These are planning notes for Edon 3-D Labs: which
characters and animations the story and systems need, what the studio already has (measured: clip names come
from the files), and what is missing. Casting is Steven's call; the "could be" column only suggests existing
models to look at.

v1.1 changes the backstory (father dies when the protagonist is 17; the funeral brings them to the island from
the mainland; RICO case at 18). The change is carried consistently through Teo's dialogue and the Mission 4
airport callback.

## What exists now (measured)
- 38 rigged characters, UAL65, 43 template clips each (`docs/evidence/v93_rig_fixes/`): A_TPose, Crouch (idle,
  forward), Dance_Loop, Death01, Driving_Loop, Fixing_Kneeling, Hit (chest, head), Idle (loop, talking, torch),
  Interact, Jog, Jump (start, loop, land), PickUp_Table, Pistol (aim down/neutral/up, idle, reload, shoot),
  Punch (cross, jab), Push_Loop, Roll, Sitting (enter, exit, idle, talking), Spell (4), Sprint, Swim (forward,
  idle), Sword (attack, idle), Walk (loop, formal).
- Leo also has 25 more: 5 fight styles (boxing, karate, kickboxing/taekwondo, Muay Thai, Wing Chun; synthetic
  choreography), 15 Mixamo retargets (Body_Block, Center_Block, Drop_Kick, Excited, Flying_Knee_Punch_Combo,
  Goalkeeper_Catch x2, Golf_Pre_Putt, Illegal_Elbow_Punch, Jump, Opening_Door_Inwards, Punching, Stand_To_Cover,
  Start_Walking, Talking_On_Phone) and 5 sport clips (baseball pitch/swing, basketball dribble/shot, soccer kick).
- 37 salsa motion-capture clips (Sigma's corpus, 13 videos) and ENMD's procedural actions (idle, walk, run,
  sprint, talk, wave, interact, pickup, jump, salsa).

## Story characters
| Character (GDD) | Needs | Could be (existing model, for Steven to judge) |
|---|---|---|
| Protagonist (customizable, 21) | creator-driven body/face/outfit variation on one UAL65 rig | needs a modular base body; none of the 38 is modular |
| Teodoro "Teo" Cruz (50s, dock foreman shirt, gold chain) | driving, leaning on a car, eating, dialogue | Elderly Man Guayabera (`909f751f`)? |
| Doña Mercedes "La Madrina" Vidal (60s, Cuban) | seated dialogue, frail idle (hidden illness) | Elderly Female (`e5a9ce0d`)? |
| Ramón "El Lobo Mayor" Santiago | yacht party idles, drinking, paranoid idles | Wicks Chains Male (`563ec8ab`), Shirtless Tattoo Wicks (`46b155c3`)? |
| Ximena "La Loba" Ortiz | disciplined idles, command gestures | a female full-res model (`739516bc`, `97741a11`, `d1994f43`)? |
| Papa Ezili "Vulture" Jean-Baptiste, Mafioso Zo's, the clout rappers | theatrical gestures, livestream/rap performance | none yet |
| Marie-Josée Delcy (former nurse) | caring/medical interactions | none yet |
| Don Aurelio Mondragón | old-money seated, rum tasting | Elderly Man Guayabera (`909f751f`)? |
| Dominican leaders (Rafa Tiguere, La Capitana, Sandro Báez) | street, boat and club idles | Boricua Jeans Male (`35ef6652`), Red Shirt Hat Male (`437b28fe`)? |
| Captain Echevarría, Agent Whitaker | police/federal idles, interrogation table | none yet (uniforms, suit) |
| Pito, Tito, Lobos prospect + 2, guards, intake officer, taxi driver | prison yard and cutscene extras | low-poly NPCs (the 1,200-2,400-triangle role budget) |
| The late father (flashback: dancing on the domino table) | salsa / party dancing, table dancing | Boricua Male Dancer (`4fe38d21`) with the salsa corpus |

## Animations by mission and system
| Where | Needed | Have | Missing |
|---|---|---|---|
| M1 prison yard | idle, fence lean, weights (bench, squat rhythm game), shove, 3-on-1 melee, counters, slam into the chain-link fence, whistle stop | Idle, Punch_Jab/Cross, 5 fight styles, Body/Center_Block, Hit_Chest/Head | fence lean, bench press, squat, shove, counter/parry, paired takedown and fence slam (two-character; the fight lab can author paired clips) |
| M2 release | walk out, lean on car, car entry/exit (driver and passenger), driving, eating, phone | Walk, Driving_Loop, Sitting, Talking_On_Phone (Leo) | lean on car, car entry/exit, passenger idle, eating |
| M3 Muelle 9 | sneak, crate inspection, negotiation, cover shooting, scramble | Crouch, Interact, PickUp_Table, Idle_Talking, Pistol set, Stand_To_Cover (Leo), Sprint | cover idle, lean-out fire, cover-to-cover moves |
| M4 heat | car break-in, driving, jump/ditch into water, swim, climb out onto a bank | Driving_Loop, Swim (2), Jump | break-in/hotwire, bailing from a car, climb out of water |
| M5 crowd | blend walk, change clothes, taxi passenger, mall | Walk, Walk_Formal, Interact | crowd-blend walk variants, clothes change, passenger entry/exit |
| World systems | gym workouts, dominoes, karaoke, club dancing, arcade, underground arena, burglary carry, boats, surfing, car-to-car hijack, mayhem/ragdoll | Dance_Loop, salsa corpus + ENMD salsa, fight styles, Hit/Death, Roll | workouts, dominoes (seated, hands), karaoke, reggaetón dances, carry, boat driving, surfing, hijack jump |

## Rigging implications
- Hands: dominoes, cards, eating and gun grips need finger animation. The full-resolution rigs carry finger weights
  on 11-28 of 40 finger joints; the low-poly NPCs have rigid mitten hands by design, and PR Flag (Codex) has
  6 of 40. Grips will need finger-curl keys and the full-res hands.
- Vehicles: entry/exit and passenger clips need a seat and door reference in Godot.
- Paired melee (counters, slams, takedowns) is two-character choreography; the fight lab already scores contact
  (F1-F5 gates), so new paired clips can be gated the same way.
- Dancing: the father's flashback and the club scenes are where the 37-clip salsa corpus pays off.
