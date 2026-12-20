#!/usr/bin/env bash
# Hero collision capsule, hero LOD in Godot, and the UAL65 <-> SmartRig joint map (12-19). Run from edon_studio/.
# Scratch paths of this session; the game builds are in $GAME_BUILDS_DIR (named by SHA-256 prefix only).
S=/tmp/claude-0/s/416001900130/scratchpad
P=$S/evid/playtest_x/godot_project                 # Sigma's playtest project (hero sha256 b16822f959c560be...)
H=$P/assets/hero_sagging.glb
G=$S/godot/Godot_v4.4.1-stable_linux.x86_64
# 1. capsule: trunk held at rest and in every frame of the hero's locomotion clips; compared with the interior walker
python3 -I acceptance/capsule_fit.py "$H" --out $S/capsule/hero_capsule.json --compare interior_walker=0.36,1.76 --scale 0.25
# 2. LOD: the hero with the playtest's own .import (meshes/generate_lods=true) in a bare Compatibility project
L=$S/lod/project
mkdir -p $L/assets && cp "$H" "$H.import" $L/assets/ && cp acceptance/godot/lod_probe.gd $L/
printf '%s\n' 'config_version=5' '' '[application]' 'config/name="lod_probe"' \
  'config/features=PackedStringArray("4.4", "GL Compatibility")' '' '[display]' 'window/size/viewport_width=1920' \
  'window/size/viewport_height=1080' '' '[rendering]' 'renderer/rendering_method="gl_compatibility"' \
  'renderer/rendering_method.mobile="gl_compatibility"' 'anti_aliasing/quality/msaa_3d=2' > $L/project.godot
"$G" --headless --audio-driver Dummy --path $L --import > $S/lod/import.log 2>&1
xvfb-run -a -s "-screen 0 1920x1080x24" "$G" --audio-driver Dummy --path $L --script res://lod_probe.gd -- \
  --scene res://assets/hero_sagging.glb --out res://lod_probe.json > $S/lod/probe.log 2>&1
# 3. joint map: the UAL65 template's names, order and parents from two UAL65 rigs that agree (the hero and the game
#    build with sha256 8c0100ce1ad88f01...), then AgentGPT's relayed 66 SmartRig names, then the hero onto itself
python3 -I acceptance/rig_map.py --template-json acceptance/ual65_template_joints.json "$H" "$GAME_BUILDS_DIR/<8c0100ce...>.glb"
python3 -I acceptance/rig_map.py acceptance/ual65_template_joints.json ../docs/evidence/v9102_map_maker/measurements/smartrig_relay_66.txt \
  --out $S/mapping/map_relay.json --md $S/mapping/map_relay.md
python3 -I acceptance/rig_map.py "$H" "$H" --out $S/mapping/self.json
