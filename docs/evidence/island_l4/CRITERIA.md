# Island loop 4: acceptance criteria and shared interfaces

Frozen 2026-12-30 at commit 6ca413b, before any architecture code was written (clarified the same hour: which
heights count from the plate, and a file of its own for the check data). A criterion that turns out wrong is
reported as such, with the reason; it is not quietly changed.

The milestone: one representative block of Mayagüez in detail, then the same rules over Mayagüez, then (only if every
check holds) Ponce, Viejo San Juan and Santurce. The block: the ten buildings between x −4304 and −4289, z 150 and 165
(Hotel Colonial, Farmacia La Candelaria, Casita Rosa, Western Ballet Theater, Yatai, Bartopia, Atelier Dally Núñez and
three without a name). Its quarter: x −4330 to −4275, z 126 to 178, with Plaza Colón and the Catedral.

## Criteria

| # | What | Holds when |
|---|---|---|
| A1 | Kerb jam | 300 of 300 starts cross (old code: 298); ten edge runs in a row pass; every other gate of the island, the Mom slice, loop 1's world and the streamer tests are no worse than before the fix |
| A2 | Human scale | every door at least 0.85 m wide and 2.0 m high; every storey at least 2.2 m from floor to floor (exterior v2: doors 0.35 × 0.55 m, storeys 1.5 m; the hero is 1.80 m) |
| A3 | Sound geometry | no triangle without area, no number that is not finite; every face drawn from outside; no piece of one building inside another's footprint or through another's piece; nothing over the street lower than 2.1 m that sticks out more than 0.15 m, except door steps and what is solid; no flicker (two faces closer than 1 cm in the same plane) |
| A4 | True to the plan | footprints are the scan's (OpenStreetMap), within 5 cm, all of them, none added; heights are kept where the scan has real ones and stated where a typology sets them (Mayagüez and Ponce: 2,099 of 2,101 and 2,350 of 2,352 heights are one of three placeholder values) |
| A5 | Variety | at least 6 typologies and 6 roof forms in the city, no typology over half of it; at most 5% of the buildings share type, wall colour, accent, window and roof with their nearest neighbour |
| A6 | Landmarks and plazas | every named building keeps its name on its wall; the Catedral faces Plaza Colón; no new geometry on a plaza; Sigma's trees, cars and lamps stay |
| A7 | On the ground | every wall reaches the plate; every door can be walked up to from the street; what is drawn within the hero's reach is what is solid (5 cm) |
| A8 | Walkable | gate `casas`: 0 falls, 0 stuck; the nine island gates still pass with the new city |
| A9 | Budgets | at each fixed camera: at most 160 draw calls and 400,000 triangles in a street, 200 and 500,000 from the air (before: 73–116 draws, 153,000–366,000 triangles); texture memory at most 16 MB and buffers at most 24 MB over before for each city loaded. These are counts from software rendering here: not a frame rate, and nothing about a tablet |
| A10 | Streaming | the city builds in slices as v2 does, no slice over 12 ms on this machine measured alone |
| A11 | Rollback | `streamer.exterior = "v2"` gives the old city back: same meshes, same solids |
| A12 | No regressions | the full suite: nothing that passed at 26191fd fails |

Perfect stays 0 until Steven grades. Tablet: NOT RUN.

## Files and owners

| Files | Owner |
|---|---|
| `map_maker/island_casas*.py` (not `_check`), `godot/isla/casas.gd`, `casas*.gdshader`, `suelo.gdshader`, `isla.gd`, `shots.gd`, `qa.gd`, `godot/scan_tile_node.gd`, `island_world.py`, `island_play.py`, docs | lead |
| `godot/isla/qa_kerb.gd`, `tests/test_island_kerb_v914.py` | hero worker, worktree `wt-l4-hero` |
| `map_maker/island_casas_check.py`, `godot/isla/qa_casas.gd`, `tests/test_island_casas_check_v914.py` | mesh worker, worktree `wt-l4-mesh` |
| nothing in the repository: a report | facade worker |

## The baked city: `isla_casas_<tile>.json` and `.bin`, beside the terrain in `res://isla/ter/`

All lengths are metres. Everything is local to the tile's node, which stands at `origin` unturned and unscaled: x east,
y up, −z north. The plate's top is `plate_y` = 0.02.

```
{"format": "edon-island-casas/1", "tile": "mayaguez", "origin": [x, y, z], "plate_y": 0.02, "scale": 2.5,
 "chunk": {"far": 128.0, "near": 64.0, "cut": 64.0, "solid": 64.0},      side of a square; square "i,j" covers i*side..(i+1)*side
 "paint": [[r, g, b], ...],                                              0..255, at most 64
 "parts": {"far":  {"i,j": [offset, bytes, raw bytes, vertices, indices]},    walls and roofs, always drawn
           "near": {...same...},                                         relief, drawn within near_m
           "cut":  {...same...},                                         railings: drawn with the cut-out shader, two-sided
           "solid": {"i,j": [offset, bytes, raw bytes, triangles]}},     what the hero meets
 "near_m": 90.0,
 "buildings": [{"b": 1, "name": "", "type": "criollo", "floors": 2, "h": 5.1, "scan_h": 5.115, "roof": "parapeto",
                "wall": 3, "accent": 12, "window": "postigos", "front": 2, "porch": 0.0, "terrace": 0.0,
                "poly": [[x, z], ...]}, ...],                            in the scan's order; b = its place there, from 1
 "doors": [{"b": 1, "name": "", "at": [x, y, z], "out": [x, z], "w": 1.05, "h": 2.15, "kind": "puerta", "step": 0.12}],
 "signs": [{"b": 1, "text": "Hotel Colonial", "at": [x, y, z], "out": [x, z], "w": 2.4}],
 "relief": [{"b": 1, "kind": "balcony", "q": [[x, z], [x, z], [x, z], [x, z]], "y": [y0, y1], "solid": true}],
 "ground": {"file": "isla_suelo_mayaguez.rgba8", "cell": 0.3, "x0": x, "z0": z, "nx": n, "nz": n, "sha256": ""},
 "counts": {...}, "inputs_sha256": {...}, "files": {"isla_casas_mayaguez.bin": "sha256"}}
```

Every position (vertices, `at`, `q`, relief `y`) is local to the node, so the plate's top is y = 0.02; only lengths and
heights (`h`, `scan_h`, door `w` / `h` / `step`) are measured from the plate's top. `buildings` and `relief` are in a file
of their own, `isla_casas_<tile>_plan.json` ({"format": "edon-island-casas-plan/1", "tile", "buildings", "relief"}): the
game does not read it, the checks do. `scan_h` is the height exterior v2 gives the building (the scan's × 0.55). `h` is
the wall's top. `front` is the footprint edge the front door is on (−1: none); edge k runs from corner k to k + 1;
`poly` has a positive area by the shoelace formula in (x, z), so the outward normal of edge (dx, dz) is (dz, −dx) / length.

A mesh part, inflated (zlib): vertices × 3 f32 position, vertices × 2 f32 UV, vertices × 2 f32 UV2, indices × u32.
A solid part, inflated: triangles × 3 × 3 f32. Little endian. Triangles are clockwise seen from the side they face:
cross(p1 − p0, p2 − p0) · n < 0.

- UV: in tiles of `isla_casas_tiles` (2.4 m × 2.7 m a tile; u along the wall, v from a storey's top (0) down to its floor (1)); it repeats.
- UV2.x: the normal, r + 256 g + 65536 b with each = round(127 n) + 128.
- UV2.y: layer + 32 × wall paint + 2048 × accent paint + 131072 × light, light 0..127 (127: open sky). At most 2^24 − 1.

Kinds of relief: balcony, rail, awning, canopy, porch, post, step, cornice, sill, frame, brow, fin, pilaster, pediment,
eave, ac, tank, heater, room, sign, pipe. `solid`: its triangles are in the solid part too.

## At run time

`n.exterior == "v3"` on a tile's node (scan_tile_node.gd) runs `res://isla/casas.gd` in place of exterior_v2.gd when
`res://isla/ter/isla_casas_<tile>.json` exists, else v2. Under the tile's node it adds meshes named `casas_far_i_j`,
`casas_near_i_j`, `casas_cut_i_j`, signs `sign_<b>`, and one StaticBody3D `collision_v3` (layer 1 while the city is shown).
`n.doors` is filled as v2 fills it: {building, name, at, out, along, h, w, footprint, wall}.

QA gates in files of their own: `qa.gd` runs `load("res://isla/qa_<name>.gd").new().run(bot)` for the modes `kerb` and
`casas`. The bot offers `_gate(name, ok, value)`, `rep` (put the numbers in rep["kerb"] or rep["casas"]: plain dictionaries
of counts, `max_*` and lists: shards are added up by island_play._sum), `_land(at)`, `_drive(dir, gait, seconds, until)`,
`_obstacle`, `_touch`, `part` and `parts` (this shard; `casas` runs as four, one city each in `m.anchors.tiles` order), and
`m`, the main node (`m.settle_at`, `m.streamer.nodes[tile]`, `m.top(x, z)`, `m.player`). Gate names start with the mode's name.
