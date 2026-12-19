#!/usr/bin/env bash
cd /tmp/claude-0/s/416001900130/scratchpad
run() { local out=$1; shift; xvfb-run -a -s "-screen 0 1920x1080x24" /tmp/claude-0/s/416001900130/scratchpad/godot/Godot_v4.4.1-stable_linux.x86_64 --audio-driver Dummy --path /tmp/claude-0/s/416001900130/scratchpad/maps/dev9102/project "$@" > /tmp/claude-0/s/416001900130/scratchpad/timing/$out 2>&1; echo "exit $?" >> /tmp/claude-0/s/416001900130/scratchpad/timing/$out; }
run final_slice_check.log --resolution 960x540 -- --slice-check --check-us 3000
run final_stream_sigma.log --resolution 960x540 -- --stream-test --exterior sigma
rm -f /tmp/claude-0/s/416001900130/scratchpad/maps/dev9102/project/renders/i0*.png
run final_interior.log --resolution 960x540 -- --interior-test ponce --shots
rm -f /tmp/claude-0/s/416001900130/scratchpad/maps/dev9102/project/renders/w*.png
run final_shots.log -- --shots
touch /tmp/claude-0/s/416001900130/scratchpad/timing/FINAL_DONE
