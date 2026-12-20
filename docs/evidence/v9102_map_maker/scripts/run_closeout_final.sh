#!/usr/bin/env bash
# V9.10.2 close-out, final pass: exterior v2 with the parapets in the walls' material (the plain top strip of each wall's
# atlas cell, the tint; the cap darkened), 1.4 x 2.2 m doors, yields; and the island photo over the USGS export's extent
# (world.gd --island-texture export, the default). Project: the road-strip clip's development project with
# exterior_v2.gd, interior_test.gd and world.gd replaced by the repo's. The as-built shots run first (the parapets' look).
S=/tmp/claude-0/s/416001900130/scratchpad
P=$S/ext/world_dev/project
G=$S/godot/Godot_v4.4.1-stable_linux.x86_64
O=$S/photo3/logs
mkdir -p "$O" $S/photo3/renders_export $S/photo3/renders_asbuilt $S/photo3/renders_interior
run() { local out=$1; shift; xvfb-run -a -s "-screen 0 1920x1080x24" "$G" --audio-driver Dummy --path "$P" "$@" > "$O/$out" 2>&1; echo "exit $?" >> "$O/$out"; }
rm -f "$P"/renders/w*.png
run shots_asbuilt.log -- --shots --island-texture as-built
mv "$P"/renders/w*.png $S/photo3/renders_asbuilt/
touch "$O/ASBUILT_DONE"
run stream_test_v2.log --resolution 960x540 -- --stream-test
run slice_check.log --resolution 320x180 -- --slice-check
rm -f "$P"/renders/i0*.png
run interior_test.log --resolution 960x540 -- --interior-test ponce --shots
cp "$P"/renders/i0*.png $S/photo3/renders_interior/
run shots_export.log -- --shots
mv "$P"/renders/w*.png $S/photo3/renders_export/
touch "$O/DONE"
