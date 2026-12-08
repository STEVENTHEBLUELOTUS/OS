"""Append several pose clips (.npz from fight_author / retarget_mixamo / sport_lab) to one GLB.

usage: python3 fight_lab/export_clips.py SRC.glb OUT.glb CLIP_NAME=POSE.npz [CLIP_NAME=POSE.npz ...]

Existing bytes are kept (each clip goes after them). OUT must not exist; SRC is never modified.
"""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import edon_gltf_fix as gf  # noqa: E402
from fight_export import channels_from_pose  # noqa: E402


def export_clips(src, out, clips):
    out = Path(out)
    if out.exists():
        raise FileExistsError(str(out))
    data = Path(src).read_bytes()
    g, _ = gf.read_glb(data)
    joints = g["skins"][0]["joints"]
    names = [g["nodes"][j].get("name") for j in joints]
    report = []
    for clip, pose_path in clips:
        pose = np.load(pose_path, allow_pickle=False)
        if [int(j) for j in pose["joint_nodes"]] != joints or [str(n) for n in pose["joint_names"]] != names:
            raise ValueError(f"{clip}: pose joints do not match the GLB skin")
        fps = float(pose["fps"])
        times = [i / fps for i in range(pose["rotation"].shape[0])]
        chans = channels_from_pose(pose)
        data = gf.append_animation(data, clip, times, chans)
        report.append({"clip": clip, "frames": len(times), "fps": fps, "channels": len(chans),
                       "translation_channels": [g["nodes"][n]["name"] for n, p, _ in chans if p == "translation"]})
    with open(out, "xb") as fh:
        fh.write(data)
    return report


if __name__ == "__main__":
    if len(sys.argv) < 4:
        print(__doc__)
        sys.exit(2)
    pairs = [tuple(a.split("=", 1)) for a in sys.argv[3:]]
    print(json.dumps(export_clips(sys.argv[1], sys.argv[2], pairs)))
