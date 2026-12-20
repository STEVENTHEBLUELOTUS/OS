#!/usr/bin/env bash
# Exterior v2 close-out (12-19): parapets, 1.4 x 2.2 m doors, yields in the road-hash loop. Runs on a copy of the
# road-strip clip's development project with only exterior_v2.gd and interior_test.gd replaced; same steps and
# arguments as run_world.sh.
S=/tmp/claude-0/s/416001900130/scratchpad
P=$S/ext/world_dev/project
G=$S/godot/Godot_v4.4.1-stable_linux.x86_64
O=$S/ext/logs
mkdir -p "$O"
run() { local out=$1; shift; xvfb-run -a -s "-screen 0 1920x1080x24" "$G" --audio-driver Dummy --path "$P" "$@" > "$O/$out" 2>&1; echo "exit $?" >> "$O/$out"; }
run stream_test_v2.log --resolution 960x540 -- --stream-test
run slice_check.log --resolution 320x180 -- --slice-check
rm -f "$P"/renders/i0*.png
run interior_test.log --resolution 960x540 -- --interior-test ponce --shots
rm -f "$P"/renders/w*.png
run shots.log -- --shots
touch "$O/DONE"
