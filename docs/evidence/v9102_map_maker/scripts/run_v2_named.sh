#!/usr/bin/env bash
cd /tmp/claude-0/s/416001900130/scratchpad
xvfb-run -a -s "-screen 0 1920x1080x24" /tmp/claude-0/s/416001900130/scratchpad/godot/Godot_v4.4.1-stable_linux.x86_64 --audio-driver Dummy --path /tmp/claude-0/s/416001900130/scratchpad/maps/dev9102/project --resolution 960x540 -- --stream-test > /tmp/claude-0/s/416001900130/scratchpad/timing/stream_v2_fix3.log 2>&1
echo "exit $?" >> /tmp/claude-0/s/416001900130/scratchpad/timing/stream_v2_fix3.log
