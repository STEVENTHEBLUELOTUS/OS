# Acceptance tools (V9.2)

Evidence scripts for milestone claims. Each one writes a JSON or CSV log. A milestone is "passed"
only when its log is attached. Run from `edon_studio/`.

| Step | Script | Needs | Output |
| --- | --- | --- | --- |
| 1. Validators | `python3 acceptance/validate_candidates.py build/acceptance/validators.json FILES...` | Node 18+, `cd tools/node && npm install` | `validators.json` |
| 2. Blender | `blender -b --factory-startup --python acceptance/blender_acceptance.py -- --inputs FILES... --out build/acceptance/blender.json` | Blender 4.x | `blender.json` |
| 3. Godot | `acceptance/run_godot_acceptance.sh GODOT PROJECT build/acceptance/godot.json FILES...` | Godot 4.x (tested target 4.7.2) | `godot.json`, two logs |
| 2b. Blender cross-file | `blender -b --factory-startup --python-exit-code 1 --python acceptance/blender_crossfile.py -- --a ORIGINAL --b CANDIDATE --out build/acceptance/crossfile.json --samples 17` | Blender 4.x | `crossfile.json` |
| 4. Android | `python3 acceptance/android_frametime.py --package PKG --seconds 60 --out build/acceptance/android` | adb, one device with USB debugging | `frames.csv`, `summary.json` |

## Pass rules
- **Validators:** Khronos reports 0 errors and 0 warnings (the project rule in CLAUDE.md). Any error fails.
- **Blender:** every file imports and every clip evaluates with no NaN vertices. With the importer's
  helper objects excluded, Blender's counts match the file's (PR Flag: 10,000 / 11,047).
- **Godot:** import pass and runtime load both exit 0.
- **Android:** the run is only meaningful on a real device with the scene running during the capture.
  The script waits for `--seconds` while you use the app; it does not drive the scene.

## Known limits
- Numerical checks are not visual certification. Native visual review is a separate step.
- `blender_acceptance.py` compares each clip against its own first frame; `blender_crossfile.py`
  compares original against candidate at identical times (tolerance 1e-5 m, fails closed).
- Blender's glTF importer adds an `Icosphere` bone-display helper; it is excluded from counts and
  listed under `importer_helper_objects`.
- The original Meshy source keeps its two warnings (missing tangents, non-root skinned mesh); it is
  never edited. Candidates clear them with `edon_gltf_fix.py reroot` and `edon_blender_tangents.py`
  (see docs/evidence/v924/README.md); the V9.2.4 tangents candidate validates 0 errors 0 warnings.
