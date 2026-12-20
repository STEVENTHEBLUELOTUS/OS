# LIDAR_URBAN and BASE_OUTFITS (AgentGPT, 12-19): graded from bytes

Measured by Ezra (12-19) and, independently, by wave-2 instance QAG-09.w2.7bcec9; every number below is in the run's
ledger (`../agentic/ledger_run1219.json`) with its source. Labels: VERIFIED = measured here; CONTRADICTED = a reported
number the bytes do not give; UNVERIFIED (REPORTED) = AgentGPT's word, not checked here.

## LIDAR_URBAN (zip sha256 69397ce97f71...)

| tile (GLB sha256) | triangles | trees | building parts (1 mm weld) | parts exactly 9.00 m tall | water under terrain (median) | zero-area water tris | Khronos |
|---|---|---|---|---|---|---|---|
| VSJ (d15b06eb) | 140,014 | 983 | 1,528 grid weld / 1,525 radius weld | 438 | -0.14 m | 30 | 0 errors, 0 warnings |
| Santurce (a33a1f26) | 205,631 | 2,505 | 1,174 / 1,174 | 187 | -0.068 m | 54 | 0 / 0 |
| Hato Rey (da6d14e2) | 348,000 | 6,300 | 4,640 / 4,637 | 392 | -0.039 m | 28 | 0 / 0 |

- Terrain: 181 x 181 regular grid, 12.389 m spacing, heights 0 to 42.87 / 20.60 / 24.32 m. Roads sit exactly +0.12 m
  and paths +0.10 m above the bilinear terrain at every vertex (VERIFIED, both measurers).
- The reported building counts (e.g. 1,593 for VSJ) come from the unwelded FBX plus loose vertices: ARITHMETIC ONLY,
  not parts. Two honest weld rules differ by up to 3 parts; the ledger keys name the rule.
- Defaulted heights: 438 / 187 / 392 parts are exactly 9.00 m tall (other common defaults 6.4, 9.6, 4.5, 3.2 m):
  the tiles carry typed-in heights, not lidar heights, for those parts.
- Trees are one 6-vertex trunk prism plus one 8-vertex crown each (14 vertices): placeholders, not scanned trees.
- Grade: intake PASS (the bytes are what they say, Khronos-clean); production QUARANTINE (defaulted heights,
  placeholder trees, water under the terrain). AgentGPT's PASS / QUARANTINE: agrees (theirs UNVERIFIED (REPORTED)).
  Repair specs before production: real heights for the defaulted parts (or a flag per part), water lifted to the
  terrain or the terrain cut, the zero-area slivers removed, trees from the studio's tree set.

## BASE_OUTFITS (two dressed static figures)

| figure | triangles | dressed height | skins | animations |
|---|---|---|---|---|
| male | 8,168 | 1.846 m | 0 | 0 |
| female | 6,836 | 1.709 m | 0 | 0 |

As delivered, most garment faces point into the body: shirt 295 of 352, jeans 529 of 632, shoes 866 of 1,440, dress
478 of 504, sandals 347 of 560 triangles wound inward; body vertices through the cloth at rest: shirt 48, jeans 91,
shoes 250, dress 106, sandals 36. AgentGPT's grade: static PASS, animated FAIL (UNVERIFIED (REPORTED)); here the
static meshes load, but the garments are inside out and the body pokes through them.

### After this round's fixes (Garment Studio V9.10.3: `outfit_prep.py`, `orient_outward`, `push_out`)

Each garment was split from the dressed GLB in the rig's bind frame, turned to face outward, pushed out where the
body pokes through (open cloth only; closed shells such as shoes keep their shape), weighted from the body and
checked at rest and in 10 clips. Pose pokes = body vertices through the cloth in any audited frame.

| figure | garment | faces flipped | rest pokes before push -> kept pass | rest pokes after (deepest) | pose pokes | gates failed |
|---|---|---|---|---|---|---|
| female | dress | 504 | 106 -> 52 | 35 (5.6 cm) | 88 | poke_rest, poke_poses, knees, weights_near_body |
| female | earrings | 0 | 0 -> 0 | 0 | 0 | none |
| female | hair | 0 | 47 -> 16 | 30 (5.4 cm) | 70 | poke_rest, poke_poses |
| female | sandals | 464 | 0 -> 0 | 20 (5.5 cm) | 20 | poke_rest, poke_poses |
| male | chain | 12 | 0 -> 0 | 2 (2.5 cm) | 2 | poke_rest, poke_poses |
| male | glasses | 48 | 0 -> 0 | 3 (1.5 cm) | 3 | poke_rest, poke_poses |
| male | hair | 96 | 42 -> 3 | 1 (4.4 cm) | 1 | poke_rest, poke_poses |
| male | jeans | 632 | 91 -> 7 | 7 (2.6 cm) | 97 | poke_rest, poke_poses, knees, weights_near_body |
| male | shirt | 280 | 43 -> 12 | 12 (5.2 cm) | 53 | poke_rest, poke_poses |
| male | shoes | 652 | 146 -> 33 | 56 (5.5 cm) | 84 | poke_rest, poke_poses |
| male | watch | 12 | 6 -> 0 | 0 | 0 | none |

2 of 11 garments pass every gate. The two dressed rigs (mannequin rigs, SHA-256 prefixes e22bbb565b02 and
abd0b06fff83, wearing these garments) stay QUARANTINED; the Mom slice places them as Mami and tio, idle, as
stand-ins (the round's README marks them quarantined). Repair specs: pokes deeper than the push limit (3% of the height) need the body
culled under the cloth or the garment re-modelled; the dress and jeans need knee hinges and weights nearer the body;
the shoes need the feet culled inside them.
