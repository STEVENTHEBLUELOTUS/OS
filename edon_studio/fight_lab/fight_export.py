"""Append a fight-lab clip (pose_X.npz from fight_author.py) to a character GLB; existing bytes kept.

usage: python3 fight_lab/fight_export.py SRC.glb POSE.npz CLIP_NAME OUT.glb

Rotation channels for every joint node; translation channels only for joints whose translation moves
or differs from the rest translation by more than 1e-5 m. OUT must not exist; SRC is never modified.
"""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import edon_gltf_fix as gf  # noqa: E402


def pick_action(names, clip, armature_name):
    """The imported action for glTF animation `clip` (Blender names it '<clip>_<armature>')."""
    for want in (clip, f"{clip}_{armature_name}"):
        if want in names:
            return want
    raise KeyError(f"no action for clip {clip!r} (armature {armature_name!r})")


def channels_from_pose(pose):
    joints = [int(j) for j in pose["joint_nodes"]]
    T, Q, rest = pose["translation"], pose["rotation"], pose["rest_translation"]
    chans = []
    for ji, node in enumerate(joints):
        chans.append((node, "rotation", Q[:, ji].tolist()))
        moves = np.abs(T[:, ji] - T[0, ji]).max() > 1e-5 or np.abs(T[0, ji] - rest[ji]).max() > 1e-5
        if moves:
            chans.append((node, "translation", T[:, ji].tolist()))
    return chans


def export(src, pose_path, clip, out):
    pose = np.load(pose_path, allow_pickle=False)
    fps = float(pose["fps"])
    times = [i / fps for i in range(pose["rotation"].shape[0])]
    chans = channels_from_pose(pose)
    data = Path(src).read_bytes()
    g, _ = gf.read_glb(data)
    joints = g["skins"][0]["joints"]
    if [int(j) for j in pose["joint_nodes"]] != joints:
        raise ValueError("pose joint nodes do not match the GLB skin")
    names = [str(n) for n in pose["joint_names"]]
    if names != [g["nodes"][j].get("name") for j in joints]:
        raise ValueError("pose joint names do not match the GLB skin")
    new = gf.append_animation(data, clip, times, chans)
    with open(out, "xb") as fh:
        fh.write(new)
    return {"clip": clip, "frames": len(times), "fps": fps, "channels": len(chans),
            "translation_channels": [g["nodes"][n]["name"] for n, p, _ in chans if p == "translation"]}


if __name__ == "__main__":
    if len(sys.argv) != 5:
        print(__doc__)
        sys.exit(2)
    print(json.dumps(export(*sys.argv[1:])))
