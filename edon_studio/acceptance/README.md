# Acceptance tools (V9.2)

Evidence scripts for milestone claims. Each one writes a JSON or CSV log. A milestone is "passed"
only when its log is attached. Run from `edon_studio/`.

| Step | Script | Needs | Output |
| --- | --- | --- | --- |
| 1. Validators | `python3 acceptance/validate_candidates.py build/acceptance/validators.json FILES...` | Node 18+, `cd tools/node && npm install` | `validators.json` |
| 2. Blender | `blender -b --factory-startup --python acceptance/blender_acceptance.py -- --inputs FILES... --out build/acceptance/blender.json` | Blender 4.x | `blender.json` |
| 3. Godot | `acceptance/run_godot_acceptance.sh GODOT PROJECT build/acceptance/godot.json FILES...` | Godot 4.x (tested target 4.7.2) | `godot.json`, two logs |
| 4. Android | `python3 acceptance/android_frametime.py --package PKG --seconds 60 --out build/acceptance/android` | adb, one device with USB debugging | `frames.csv`, `summary.json` |

## Pass rules
- **Validators:** Khronos reports 0 errors and 0 warnings (the project rule in CLAUDE.md). Any error fails.
- **Blender:** every file imports and every clip evaluates with no NaN vertices. Numbers are Blender's
  own counts, which can differ from file-based counts (vertices are split at seams on import).
- **Godot:** import pass and runtime load both exit 0.
- **Android:** the run is only meaningful on a real device with the scene running during the capture.
  The script waits for `--seconds` while you use the app; it does not drive the scene.

## Known limits
- Numerical checks are not visual certification. Native visual review is a separate step.
- The Blender script compares each clip against its own first frame. It does not compare the
  original against a candidate; that cross-file check still needs to be written.
- `validators.json` fails the original Meshy source on its two tangent-space and non-root skinned-mesh
  warnings. Those warnings are about the source file, not the candidate, so they need a decision
  (accept as known, or fix at source) rather than a silent pass.
