# V9.2.4 evidence — PR Flag: inherited warnings cleared, native Blender equivalence

Run 2026-12-08 in a Claude Code cloud container: Blender 4.0.2 (Ubuntu package), Khronos
gltf-validator 2.0.0-dev.3.10 via `tools/node/validate.mjs`. GLB files are not in git.
`SCRATCH` in the logs stands for the session scratch directory.

## Files (SHA-256)
| File | SHA-256 | Role |
| --- | --- | --- |
| original (Meshy PR Flag) | `870583d2ca6cfd13221ae9ed31c13fcaa12e1b0498149b51f817a98242d0463e` | immutable source |
| V9.2.2 candidate | `3ecde31005e3fcfd2c6dd6c859b23a6f8c1c9839f999bb25a16f942f991225db` | received |
| V9.2.3 corrected | `521fc11d23e14202bdbd0581ddf495f0a16dfc23761ed12920a50715b0250398` | received |
| V9.2.4 rooted | `6cc7889f84f263bf203c79ebe4eecdfbddd82e3f37b6f1111d6bc7007f453839` | V9.2.3 + reroot |
| **V9.2.4 tangents** | `1db193e6fef5c9f061938fd8898e2480c951c5be925c5f90359af2e269cd1258` | rooted + MikkTSpace tangents |

## Results
| Check | original | V9.2.3 | V9.2.4 rooted | V9.2.4 tangents |
| --- | --- | --- | --- | --- |
| Khronos errors / warnings | 0 / 2 | 0 / 2 | 0 / 1 | **0 / 0** |
| Blender triangles / vertices | 10,000 / 11,047 | 10,000 / 11,047 | 10,000 / 11,047 | 10,000 / 11,047 |
| Blender joints / clips / NaN | 36 / 19 / 0 | 65 / 19 / 0 | 65 / 19 / 0 | 65 / 19 / 0 |
| Cross-file vs original (Blender) | — | 20/20, max 7.63e-06 m | 20/20, max 7.63e-06 m | 20/20, max 7.63e-06 m |

Cross-file = rest pose + 19 clips, 17 samples each at identical fractional frames, 3,579,228
vertex comparisons, tolerance 1e-05 m fixed before the run. V9.2.2 vs V9.2.3: max error 0.

## Findings
1. **+80 triangles / +42 vertices** (earlier Blender receipt) was a bug in `blender_acceptance.py`:
   Blender's glTF importer adds an `Icosphere` (42 v / 80 t) in `glTF_not_exported` as every bone's
   display shape, and it was counted as character geometry. Fixed; helpers are listed separately.
2. **Node 0 is the `Head` bone**, not the static root (correction accepted). V9.2.3 differs from
   V9.2.2 only by the removed empty `children`; BIN chunk identical (re-checked here).
3. **NODE_SKINNED_MESH_NON_ROOT**: `Mesh_0` was a child of `SmartRigArmature`; both have no
   transform, so moving the mesh to the scene root is neutral. `edon_gltf_fix.py reroot` does it
   JSON-only (BIN identical) and refuses if any ancestor has a transform.
4. **MESH_PRIMITIVE_GENERATED_TANGENT_SPACE**: `edon_blender_tangents.py` writes MikkTSpace tangents.
   First attempt was wrong (median 11 deg off) because Blender 4.0 needs `calc_normals_split()` before
   `calc_tangents()`; it still passed Khronos, which does not check orthogonality. Fixed, with
   fail-closed checks. Final: |T.N| <= 2.2e-16; vs Blender's own exporter (index-paired, same vertex
   order verified) median 0.0027 deg, p99 0.015 deg, signs identical on all 11,047 vertices.
5. **Vertex 4563** lies only on a triangle with zero UV area (3-D area 4.5e-07 m^2): its tangent is
   undefined. It is orthogonalized (5.578 deg) and listed in the report; Blender's exporter leaves it
   non-orthogonal (|T.N| = 0.097). Every other vertex needed <= 0.0164 deg.

## Commands (from edon_studio/)
```
node tools/node/validate.mjs FILE.glb
python3 edon_gltf_fix.py reroot V923.glb V924_ROOTED.glb
blender -b --factory-startup --python-exit-code 1 --python edon_blender_tangents.py -- V924_ROOTED.glb V924_TANGENTS.glb
blender -b --factory-startup --python-exit-code 1 --python acceptance/blender_acceptance.py -- --inputs FILES... --out OUT.json --samples 17
blender -b --factory-startup --python-exit-code 1 --python acceptance/blender_crossfile.py -- --a ORIGINAL.glb --b CANDIDATE.glb --out OUT.json --samples 17
python3 acceptance/validate_candidates.py OUT.json FILES...
```

## Not established here
Visual review, Godot import/playback, Android performance, Backflip_Jump compression, finger
weights, root motion, the 43 template clips. Blender 4.0.2 only; newer Blender removed
`calc_normals_split()` (the tool skips the call there, so its checks must be re-run on that version).
