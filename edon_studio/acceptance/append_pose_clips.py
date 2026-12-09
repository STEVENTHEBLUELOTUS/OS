"""Append fight/sport/Mixamo pose clips (.npz) to a fitted-rig GLB (V9.2.11).

python3 -I acceptance/append_pose_clips.py RIGGED.glb OUT.glb NAME=POSE.npz [NAME=POSE.npz ...]

The pose files were authored on the UAL65 production skeleton (same joint names and rest rotations as
the template, e.g. Leo V9.2.6). Joints are matched by name. Rotations are kept as they are (they are
local rotations in that shared convention); translations are rescaled to the rigged character's
bone lengths: new = rest_new + s * (pose - rest_pose), s = |rest_new| / |rest_pose| per joint (root
and pelvis use the hip-height ratio). Existing GLB bytes are kept; OUT must not exist.
"""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import edon_gltf_fix as gf  # noqa: E402


def append(data: bytes, clips):
    g, _ = gf.read_glb(data)
    joints = g["skins"][0]["joints"]
    names = [g["nodes"][j].get("name") for j in joints]
    rest_new = {n: np.asarray(g["nodes"][j].get("translation", [0, 0, 0]), float) for n, j in zip(names, joints)}
    existing = {a.get("name") for a in g.get("animations", [])}
    report = []
    for clip, path in clips:
        if clip in existing:
            raise ValueError(f"clip {clip} already exists")
        pose = np.load(path, allow_pickle=False)
        pn = [str(n) for n in pose["joint_names"]]
        if sorted(pn) != sorted(names):
            raise ValueError(f"{clip}: pose joint names do not match the GLB skin")
        T, Q, rest = pose["translation"], pose["rotation"], pose["rest_translation"]
        fps = float(pose["fps"])
        times = [i / fps for i in range(Q.shape[0])]
        hip = np.linalg.norm(rest_new["pelvis"]) / max(np.linalg.norm(rest[pn.index("pelvis")]), 1e-9)
        chans, moved = [], []
        for n, node in zip(names, joints):
            i = pn.index(n)
            chans.append((node, "rotation", Q[:, i].tolist()))
            if np.abs(T[:, i] - rest[i]).max() > 1e-5:
                a = np.linalg.norm(rest[i])
                s = hip if n in ("root", "pelvis") or a < 1e-6 else np.linalg.norm(rest_new[n]) / a
                chans.append((node, "translation", (rest_new[n] + s * (T[:, i] - rest[i])).tolist()))
                moved.append(n)
        data = gf.append_animation(data, clip, times, chans)
        existing.add(clip)
        report.append({"clip": clip, "frames": len(times), "fps": fps, "translation_joints": moved,
                       "hip_ratio": round(float(hip), 4)})
    return data, report


def main(argv):
    if len(argv) < 3:
        print(__doc__)
        return 2
    src, out = Path(argv[0]), Path(argv[1])
    if out.exists():
        raise FileExistsError(str(out))
    data, rep = append(src.read_bytes(), [tuple(a.split("=", 1)) for a in argv[2:]])
    with open(out, "xb") as fh:
        fh.write(data)
    print(json.dumps(rep))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
