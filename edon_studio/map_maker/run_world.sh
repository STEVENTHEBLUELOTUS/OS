#!/usr/bin/env bash
# V9.10 world, end to end: anchors -> assemble -> Godot import -> import/mipmap checks -> stream test -> renders.
#   edon_studio/map_maker/run_world.sh ROUND5_PROJECT ROUND2_PROJECT OUT_DIR GODOT_BIN
# ROUND5_PROJECT: Sigma's VC/SA graphics 5 godot_project; ROUND2_PROJECT: Sigma's Boriken round 2 godot_project.
# OUT_DIR must not exist. The stream test and the renders need a display: xvfb-run with Mesa llvmpipe is enough.
# Exit 0 only when every step passes; each step's log is in OUT_DIR.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
if [ $# -ne 4 ]; then sed -n 2,6p "$0"; exit 2; fi
R5="$1"; R2="$2"; OUT="$3"; GODOT="$4"
if [ -e "$OUT" ]; then echo "$OUT exists"; exit 2; fi
mkdir -p "$OUT"
python3 -I "$HERE/boriken_anchors.py" "$R2/data/boriken_real.json" "$R5/data" "$OUT/anchors.json" | tee "$OUT/anchors.log"
python3 -I "$HERE/assemble_world.py" build "$R5" "$R2" "$OUT/anchors.json" "$OUT/project" | tee "$OUT/assemble.log"
"$GODOT" --headless --audio-driver Dummy --path "$OUT/project" --import > "$OUT/import.log" 2>&1
python3 -I "$HERE/assemble_world.py" verify "$OUT/project" | tee "$OUT/verify.log"
python3 -I "$HERE/mipmap_audit.py" "$OUT/project" --json "$OUT/mipmap_audit.json" | tee "$OUT/mipmap_audit.log"
run() { xvfb-run -a -s "-screen 0 1920x1080x24" "$GODOT" --audio-driver Dummy --path "$OUT/project" "$@"; }
if ! run --resolution 960x540 -- --stream-test > "$OUT/stream_test.log" 2>&1; then
  grep "STREAM_TEST" "$OUT/stream_test.log" | tail -5; exit 1
fi
grep "STREAM_TEST PASS" "$OUT/stream_test.log"
run -- --shots > "$OUT/shots.log" 2>&1
echo "renders: $(grep -c '^SHOT' "$OUT/shots.log") in $OUT/project/renders"
