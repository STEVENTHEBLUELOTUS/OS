#!/usr/bin/env bash
# Godot headless acceptance for Edon characters.
#
# Usage (from edon_studio/):
#   acceptance/run_godot_acceptance.sh <godot-binary> <project-dir> <out.json> <file.glb> [more files...]
#
# Step 1 runs the editor import pass (exit code recorded). Step 2 loads every file at runtime.
# Both must succeed. Nothing is copied into the project: inputs are read from their own paths.
set -u
GODOT="${1:?godot binary}"; PROJECT="${2:?project dir}"; OUT="${3:?out json}"
shift 3
[ "$#" -ge 1 ] || { echo "no input files given" >&2; exit 2; }

HERE="$(cd "$(dirname "$0")" && pwd)"
ABS_OUT="$(mkdir -p "$(dirname "$OUT")" && cd "$(dirname "$OUT")" && pwd)/$(basename "$OUT")"
[ ! -e "$ABS_OUT" ] || { echo "refusing existing report" >&2; exit 2; }
ABS_INPUTS=()
for f in "$@"; do ABS_INPUTS+=("$(cd "$(dirname "$f")" && pwd)/$(basename "$f")"); done

# Step 1: import pass. A failure here is a failed acceptance, not a warning.
"$GODOT" --headless --path "$PROJECT" --import > "$(dirname "$ABS_OUT")/godot_import.log" 2>&1
IMPORT_RC=$?
echo "godot import exit code: $IMPORT_RC"

# Step 2: runtime load of each file.
"$GODOT" --headless --path "$PROJECT" --script "$HERE/godot/acceptance.gd" -- \
    --inputs "${ABS_INPUTS[@]}" --out "$ABS_OUT" > "$(dirname "$ABS_OUT")/godot_load.log" 2>&1
LOAD_RC=$?
echo "godot load exit code: $LOAD_RC"

if [ "$IMPORT_RC" -ne 0 ] || [ "$LOAD_RC" -ne 0 ] || [ ! -s "$ABS_OUT" ]; then
    echo "FAILED: see $(dirname "$ABS_OUT")/godot_import.log and godot_load.log"
    exit 1
fi
echo "PASSED: report at $ABS_OUT"
