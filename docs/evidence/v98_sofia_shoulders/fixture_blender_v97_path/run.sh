#!/bin/bash
# Production heat path on the synthetic fixture mesh: fit (skeleton) -> Blender bone heat -> final builds.
set -e
B=/tmp/claude-0/s/416001900130/scratchpad/v98/blender
cd /home/user/steventhebluelotus/os/edon_studio
python3 -I edon_fit_rig.py $B/template.glb $B/fixture_static.glb $B/pre.glb --name C_fixture --smooth 0 > $B/fit.log 2>&1
blender -b --factory-startup --python acceptance/blender_heat_weights.py -- $B/pre.glb $B/heat.npz > $B/heat.log 2>&1
for m in plain continuous smooth; do
  for f in 0 0.05; do
    python3 -I edon_fit_rig.py $B/template.glb $B/fixture_static.glb $B/rig_${m}_far${f}.glb --name C_fixture --heat $B/heat.npz --top4 $m --far-fade $f --report $B/rig_${m}_far${f}.json >> $B/build.log 2>&1
  done
done
echo DONE >> $B/build.log
