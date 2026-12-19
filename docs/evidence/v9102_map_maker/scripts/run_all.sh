#!/usr/bin/env bash
cd /home/user/steventhebluelotus/os/edon_studio
python3 -I acceptance/locomotion_test.py /tmp/claude-0/s/416001900130/scratchpad/evid/playtest_x/godot_project/assets/hero_sagging.glb --out /tmp/claude-0/s/416001900130/scratchpad/anim/run2/hero.json --mount /tmp/claude-0/s/416001900130/scratchpad/evid/playtest_x/godot_project/assets/car_004_convertible.glb --mount-xf=2.8,0.02,0,90,1 --rider-xf=2.35,-0.02,0.1,0 --water-y=-0.05 --swim-xf=-4.0,0.30,0,0 --fix /tmp/claude-0/s/416001900130/scratchpad/anim/run2/hero_fixed.glb > /tmp/claude-0/s/416001900130/scratchpad/anim/run2/hero.log 2>&1
echo "hero exit $?" >> /tmp/claude-0/s/416001900130/scratchpad/anim/run2/hero.log
i=0
for f in "$GAME_BUILDS_DIR"/*.glb; do
  i=$((i+1)); h=$(sha256sum "$f" | cut -c1-12)
  python3 -I acceptance/locomotion_test.py "$f" --out /tmp/claude-0/s/416001900130/scratchpad/anim/run2/g76_$h.json --mount /tmp/claude-0/s/416001900130/scratchpad/evid/playtest_x/godot_project/assets/car_004_convertible.glb --mount-xf=2.8,0.02,0,90,1 --rider-xf=2.35,-0.02,0.1,0 --water-y=-0.05 --swim-xf=-4.0,0.30,0,0 > /tmp/claude-0/s/416001900130/scratchpad/anim/run2/g76_$h.log 2>&1
  echo "$h exit $?" >> /tmp/claude-0/s/416001900130/scratchpad/anim/run2/g76_exits.log
done
echo done > /tmp/claude-0/s/416001900130/scratchpad/anim/run2/DONE
