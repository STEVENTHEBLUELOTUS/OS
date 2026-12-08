"""V9.2.10: shared key times across a clip's samplers (Godot/Blender playback comparison)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import edon_fixtures as fx  # noqa: E402
import edon_gltf_fix as gf  # noqa: E402


def test_common_keys_are_the_intersection_of_sampler_grids():
    data = fx.ual65_skinned_fixture_glb()
    g, _ = gf.read_glb(data)
    joint = g["skins"][0]["joints"][1]
    q = [0.0, 0.0, 0.0, 1.0]
    data = gf.append_animation(data, "Dense", [0.0, 0.5, 1.0], [(joint, "rotation", [q, q, q])])
    data = gf.append_animation(data, "Mixed", [0.0, 1.0], [(joint, "rotation", [q, q])])
    keys = gf.animation_common_key_times(data)
    assert keys["Dense"] == {0.0, 0.5, 1.0} and keys["Mixed"] == {0.0, 1.0}


def test_clip_with_two_grids_keeps_only_shared_times():
    data = fx.ual65_skinned_fixture_glb()
    g, blob = gf.read_glb(data)
    j1, j2 = g["skins"][0]["joints"][1:3]
    q = [0.0, 0.0, 0.0, 1.0]
    data = gf.append_animation(data, "A", [0.0, 0.25, 0.5], [(j1, "rotation", [q, q, q])])
    g, blob = gf.read_glb(data)
    # second sampler on another grid inside the same clip
    data2 = gf.append_animation(data, "B", [0.0, 0.5], [(j2, "rotation", [q, q])])
    g2, b2 = gf.read_glb(data2)
    clip_a = next(a for a in g2["animations"] if a["name"] == "A")
    clip_b = next(a for a in g2["animations"] if a["name"] == "B")
    clip_a["samplers"].append(dict(clip_b["samplers"][0]))
    clip_a["channels"].append({"sampler": len(clip_a["samplers"]) - 1, "target": {"node": j2, "path": "rotation"}})
    merged = gf.write_glb(g2, b2)
    assert gf.animation_common_key_times(merged)["A"] == {0.0, 0.5}
