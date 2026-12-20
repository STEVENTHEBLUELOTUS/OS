"""V9.10.3 animation census: clips counted from GLB bytes; the same motion on two rigs counts once; an edited copy
under the same name is a variant, not a new animation; pose holds apart; labels by source type."""
import hashlib
import json
import struct
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "acceptance"))
import anim_census  # noqa: E402


def _quat(axis, ang):
    a = np.asarray(axis, float) / np.linalg.norm(axis)
    return np.r_[a * np.sin(ang / 2), np.cos(ang / 2)]


def write_glb(path: Path, clips: dict, bone_len=1.0, joints=("hips", "spine", "head")):
    """clips: name -> {"rot": {joint: (times, quats)}, "tr": {joint: (times, vec3)}}"""
    blob = bytearray()
    acc, views = [], []

    def add(arr, typ):
        arr = np.asarray(arr, np.float32)
        off = len(blob)
        blob.extend(arr.tobytes())
        while len(blob) % 4:
            blob.append(0)
        views.append({"buffer": 0, "byteOffset": off, "byteLength": arr.nbytes})
        a = {"bufferView": len(views) - 1, "componentType": 5126, "count": int(arr.shape[0]), "type": typ}
        if typ == "SCALAR":
            a["min"], a["max"] = [float(arr.min())], [float(arr.max())]
        acc.append(a)
        return len(acc) - 1

    nodes = [{"name": j, "translation": [0, bone_len * (i > 0), 0]} for i, j in enumerate(joints)]
    for i in range(len(nodes) - 1):
        nodes[i]["children"] = [i + 1]
    anims = []
    for name, c in clips.items():
        ch, sm = [], []
        for path_kind, key in (("rotation", "rot"), ("translation", "tr")):
            for j, (t, v) in c.get(key, {}).items():
                ti = add(np.asarray(t, float).reshape(-1, 1), "SCALAR")
                vi = add(v, "VEC4" if path_kind == "rotation" else "VEC3")
                sm.append({"input": ti, "output": vi, "interpolation": "LINEAR"})
                ch.append({"sampler": len(sm) - 1, "target": {"node": list(joints).index(j), "path": path_kind}})
        anims.append({"name": name, "channels": ch, "samplers": sm})
    g = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": nodes, "animations": anims,
         "skins": [{"joints": list(range(len(joints)))}],
         "buffers": [{"byteLength": len(blob)}], "bufferViews": views, "accessors": acc}
    js = json.dumps(g).encode()
    js += b" " * (-len(js) % 4)
    body = struct.pack("<II", len(js), 0x4E4F534A) + js + struct.pack("<II", len(blob), 0x004E4942) + bytes(blob)
    path.write_bytes(b"glTF" + struct.pack("<II", 2, 12 + len(body)) + body)
    return path


T = [0.0, 0.5, 1.0]
WAVE = {"rot": {"spine": (T, [_quat([0, 0, 1], a) for a in (0, 0.6, 0)])}, "tr": {"hips": (T, [[0, 1, 0]] * 3)}}
NOD = {"rot": {"head": (T, [_quat([1, 0, 0], a) for a in (0, 0.4, 0)])}}
HOLD = {"rot": {"spine": (T, [_quat([0, 0, 1], 0.3)] * 3)}}


def test_same_motion_on_two_rigs_counts_once(tmp_path):
    write_glb(tmp_path / "a.glb", {"Wave": WAVE, "Nod": NOD, "Hold": HOLD}, bone_len=1.0)
    # a bigger rig: translations scaled, rotations the same, and one quaternion stored with the other sign
    big = {"rot": {"spine": (T, [-_quat([0, 0, 1], a) for a in (0, 0.6, 0)])}, "tr": {"hips": (T, [[0, 1.2, 0]] * 3)}}
    write_glb(tmp_path / "b.glb", {"Wave": big, "Nod": NOD}, bone_len=1.2)
    rep = anim_census.census([tmp_path], target=10)
    assert rep["files_with_clips"] == 2 and rep["instances"] == 5
    assert rep["distinct_bytes"] == 4          # Wave differs in bytes on the two rigs; Nod is bit-identical
    assert rep["distinct_motion"] == 3 and rep["distinct_moving_motion"] == 2 and rep["pose_holds"] == 1
    assert rep["moving_names"] == 2 and rep["edited_variants"] == 0 and rep["gap"] == 8


def test_edited_copy_is_a_variant_and_duplicates_are_skipped(tmp_path):
    write_glb(tmp_path / "a.glb", {"Wave": WAVE})
    edited = {"rot": {"spine": (T, [_quat([0, 0, 1], a) for a in (0, 0.65, 0)])}}
    write_glb(tmp_path / "b.glb", {"Wave": edited})
    (tmp_path / "copy.bin").write_bytes((tmp_path / "a.glb").read_bytes())   # same bytes, other extension
    (tmp_path / "notes.glb").write_text("not a GLB")                         # extension lies: skipped by magic
    rep = anim_census.census([tmp_path], target=4000)
    assert rep["files_with_clips"] == 2 and rep["duplicate_files"] == 1
    assert rep["distinct_moving_motion"] == 2 and rep["moving_names"] == 1 and rep["edited_variants"] == 1
    assert rep["gap"] == 3999 and rep["errors"] == []


def test_labels_by_file_and_clip_and_refusals(tmp_path):
    a = write_glb(tmp_path / "a.glb", {"Wave": WAVE, "Nod": NOD})
    sha = hashlib.sha256(a.read_bytes()).hexdigest()
    rep = anim_census.census([tmp_path], labels={"clips": {"Nod": "synthetic"}})
    assert rep["by_source"] == {"UNLABELLED": {"instances": 1, "distinct_motion": 1},
                                "synthetic": {"instances": 1, "distinct_motion": 1}}
    rep = anim_census.census([tmp_path], labels={"files": {sha[:12]: "real"}, "clips": {"Nod": "synthetic"}})
    assert rep["by_source"] == {"real": {"instances": 2, "distinct_motion": 2}}     # the file label wins
    with pytest.raises(ValueError, match="unknown source type"):
        anim_census.census([tmp_path], labels={"clips": {"Nod": "mocap-ish"}})


def test_names_are_off_by_default(tmp_path):
    write_glb(tmp_path / "secret_name.glb", {"Wave": WAVE})
    rep = anim_census.census([tmp_path])
    assert "secret_name" not in json.dumps(rep)
    assert "secret_name" in json.dumps(anim_census.census([tmp_path], names=True))


def test_cli(tmp_path, capsys):
    write_glb(tmp_path / "a.glb", {"Wave": WAVE})
    out = tmp_path / "c.json"
    assert anim_census.main([str(tmp_path), "--target", "4000", "--json", str(out)]) == 0
    assert json.loads(out.read_text())["gap"] == 3999
    assert "ANIM_CENSUS files=1 instances=1" in capsys.readouterr().out
    assert anim_census.main([]) == 2
