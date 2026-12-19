#!/usr/bin/env bash
# V9.10 world, end to end: anchors -> assemble -> Godot import -> import/mipmap checks -> stream test -> renders.
# V9.10.1: anchors with trimmed plates (boriken_anchors.py's default), tile builds spread over frames (world.gd's
# default 4 ms; the stream test also runs at --slice-ms 0, V9.10's one-frame build, for the timing comparison), and the
# slice check (every tile built with a yield at every slice point is exactly the one-call build).
# V9.10.2: two passes for the plates: the first project is built with V9.10.1's anchors, Godot dumps every tile's street
# life as built (--street-dump), the anchors are made again with --street (the plates also cover that street life)
# and put into the project (assemble_world.py anchors). Road strips (Steven 12-19): --street clips by default
# (--water-clip past-quad): an item whose plate growth past the photo quad would lie over the island's water is left
# off, and the anchors list each one; the stream test fails on any other item dropped. Exterior v2 is world.gd's default; the stream
# test also runs with --exterior sigma (round 5's exterior as built) for the comparison. Then the interior test (a
# character walked into a building in Ponce, upstairs, and out) and the renders.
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
"$GODOT" --headless --audio-driver Dummy --path "$OUT/project" -- --street-dump "$OUT/street" > "$OUT/street_dump.log" 2>&1
grep "STREET_DUMP" "$OUT/street_dump.log" | tail -2
python3 -I "$HERE/boriken_anchors.py" "$R2/data/boriken_real.json" "$R5/data" "$OUT/anchors_street.json" --street "$OUT/street" \
  | tee "$OUT/anchors_street.log"
python3 -I "$HERE/assemble_world.py" anchors "$OUT/project" "$OUT/anchors_street.json" | tee "$OUT/anchors_set.log"
python3 -I "$HERE/assemble_world.py" verify "$OUT/project" | tee "$OUT/verify_street.log"
run() { xvfb-run -a -s "-screen 0 1920x1080x24" "$GODOT" --audio-driver Dummy --path "$OUT/project" "$@"; }
if ! run --resolution 960x540 -- --stream-test > "$OUT/stream_test.log" 2>&1; then
  grep "STREAM_TEST" "$OUT/stream_test.log" | tail -5; exit 1
fi
grep "STREAM_TEST PASS" "$OUT/stream_test.log"
if ! run --resolution 960x540 -- --stream-test --exterior sigma > "$OUT/stream_test_sigma_exterior.log" 2>&1; then
  grep "STREAM_TEST" "$OUT/stream_test_sigma_exterior.log" | tail -5; exit 1
fi
if ! run --resolution 960x540 -- --stream-test --slice-ms 0 > "$OUT/stream_test_one_frame.log" 2>&1; then
  grep "STREAM_TEST" "$OUT/stream_test_one_frame.log" | tail -5; exit 1
fi
grep -h "STREAM_TEST frame work" "$OUT/stream_test.log" "$OUT/stream_test_sigma_exterior.log" \
  "$OUT/stream_test_one_frame.log" | cut -c1-160
if ! run --resolution 320x180 -- --slice-check > "$OUT/slice_check.log" 2>&1; then
  grep "SLICE_CHECK" "$OUT/slice_check.log" | tail -5; exit 1
fi
grep "SLICE_CHECK PASS" "$OUT/slice_check.log"
if ! run --resolution 960x540 -- --interior-test ponce --shots > "$OUT/interior_test.log" 2>&1; then
  grep "INTERIOR_TEST" "$OUT/interior_test.log" | tail -5; exit 1
fi
grep "INTERIOR_TEST PASS" "$OUT/interior_test.log"
run -- --shots > "$OUT/shots.log" 2>&1
echo "renders: $(grep -c '^SHOT' "$OUT/shots.log") in $OUT/project/renders"
