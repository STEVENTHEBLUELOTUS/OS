#!/usr/bin/env bash
# V9.10.2: the hero's ride and swim checks at the placement the first run asked for (rider raised 0.355 m, swimmer
# lowered 0.29 m), everything else as run_all.sh. Sigma's playtest main.gd places the driver at y -0.02 (line 293) and
# the swimmer at y 0.30 (line 298); its sea box tops out at y -0.05 (line 180).
cd /home/user/steventhebluelotus/os/edon_studio
A=/tmp/claude-0/s/416001900130/scratchpad/evid/playtest_x/godot_project/assets
python3 -I acceptance/locomotion_test.py $A/hero_sagging.glb --out /tmp/claude-0/s/416001900130/scratchpad/anim/run3/hero_placed.json \
  --mount $A/car_004_convertible.glb --mount-xf=2.8,0.02,0,90,1 --rider-xf=2.35,0.335,0.1,0 --water-y=-0.05 --swim-xf=-4.0,0.01,0,0
