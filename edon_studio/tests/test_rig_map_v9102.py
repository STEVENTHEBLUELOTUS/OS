"""V9.10.2 UAL65 <-> Meshy SmartRig joint map (acceptance/rig_map.py): explicit Mixamo rules, never the skin index;
MATCH / UNMATCHED / EXTRA / AMBIGUOUS; parent, side and marker checks when both rigs are GLBs. Small synthetic rigs
and name lists; the relayed SmartRig list and the template list are run in the evidence.
"""
import json
import struct
import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "acceptance"))
sys.path.insert(0, str(HERE.parent))
import rig_map as rm  # noqa: E402

FINGERS = ("index", "middle", "pinky", "ring", "thumb")


def template_names():
    """The production template's 65 joints in its skin order (as the hero and the 4,300 builds hold them)."""
    out = ["root", "pelvis", "spine_01", "spine_02", "spine_03", "neck_01", "Head"]
    for s in "lr":
        out += [f"clavicle_{s}", f"upperarm_{s}", f"lowerarm_{s}", f"hand_{s}"]
        for f in FINGERS:
            out += [f"{f}_01_{s}", f"{f}_02_{s}", f"{f}_03_{s}", f"{f}_04_leaf_{s}"]
    for s in "lr":
        out += [f"thigh_{s}", f"calf_{s}", f"foot_{s}", f"ball_{s}", f"ball_leaf_{s}"]
    assert len(out) == 65
    return out


def smartrig_names():
    """AgentGPT's relay, 12-19 (skin order 00-65): left fingers Thumb Pinky Index Middle Ring, right ... Ring Middle."""
    out = ["Hips", "Spine", "Spine1", "Spine2", "Neck", "Head", "HeadTop_End"]
    out = [f"mixamorig:{n}" for n in out] + ["headfront"]
    for side, order in (("Left", ("Thumb", "Pinky", "Index", "Middle", "Ring")),
                        ("Right", ("Thumb", "Pinky", "Index", "Ring", "Middle"))):
        out += [f"mixamorig:{side}{p}" for p in ("Shoulder", "Arm", "ForeArm", "Hand")]
        for f in order:
            out += [f"mixamorig:{side}Hand{f}{k}" for k in range(1, 5)]
    for side in ("Left", "Right"):
        out += [f"mixamorig:{side}{p}" for p in ("UpLeg", "Leg", "Foot", "ToeBase", "Toe_End")]
    assert len(out) == 66
    return out


def names_file(path: Path, names):
    path.write_text("# relay\n" + "\n".join(f"{i:02d} {n}" for i, n in enumerate(names)) + "\n")
    return path


def test_the_relayed_smartrig_list_maps_onto_the_template_by_name(tmp_path):
    t = {"names": template_names(), "parent": None, "pos": None, "height": None, "influences": None,
         "file": "t", "sha256": "0", "kind": "names"}
    s = rm.load(names_file(tmp_path / "smartrig.txt", smartrig_names()))
    rep = rm.map_rigs(t, s)
    assert rep["counts"] == {"MATCH": 64, "UNMATCHED": 1, "EXTRA": 2, "AMBIGUOUS": 0}
    rows = {r["target"]: r for r in rep["rows"] if r["target"]}
    assert rows["root"]["status"] == "UNMATCHED"
    assert sorted(r["source"] for r in rep["rows"] if r["status"] == "EXTRA") == ["headfront", "mixamorig:HeadTop_End"]
    # the right hand lists Ring before Middle: by index the two would swap, by name they do not
    assert rows["middle_01_r"]["source"] == "mixamorig:RightHandMiddle1" and rows["middle_01_r"]["source_index"] == 52
    assert rows["ring_01_r"]["source"] == "mixamorig:RightHandRing1" and rows["ring_01_r"]["source_index"] == 48
    assert rows["thumb_04_leaf_l"]["source"] == "mixamorig:LeftHandThumb4"
    assert rows["ball_leaf_r"]["source"] == "mixamorig:RightToe_End" and rows["Head"]["source"] == "mixamorig:Head"
    assert rep["checks"]["parent"] == "NOT RUN" and rep["verdict"] == "MAPPED"


def test_two_source_joints_for_one_target_are_ambiguous(tmp_path):
    t = rm.load(names_file(tmp_path / "t.txt", ["pelvis", "hand_l"]))
    s = rm.load(names_file(tmp_path / "s.txt", ["mixamorig:Hips", "mixamorig:LeftHand", "mixamorig1:LeftHand"]))
    rep = rm.map_rigs(t, s)
    assert rep["counts"]["AMBIGUOUS"] == 1 and rep["verdict"] == "REFUSED"
    assert rm.main([str(tmp_path / "t.txt"), str(tmp_path / "s.txt"), "--out", str(tmp_path / "r.json")]) == 3


def test_names_lists_must_be_numbered_in_order_and_unique(tmp_path):
    (tmp_path / "a.txt").write_text("00 a\n02 b\n")
    with pytest.raises(rm.MapRefused):
        rm.load(tmp_path / "a.txt")
    (tmp_path / "b.txt").write_text("00 a\n01 a\n")
    with pytest.raises(rm.MapRefused):
        rm.load(tmp_path / "b.txt")


def write_rig(path: Path, joints, weighted=None):
    """A skinned GLB: joints [(name, parent index or -1, local translation)], one triangle per weighted joint."""
    n = len(joints)
    world = []
    for name, p, t in joints:
        world.append(np.add(world[p], t) if p >= 0 else np.array(t, float))
    weighted = set(range(n)) if weighted is None else set(weighted)
    P, J, W, I = [], [], [], []
    for k in sorted(weighted):
        base = len(P)
        for d in ((0, 0, 0), (0.01, 0, 0), (0, 0.01, 0)):
            P.append(np.add(world[k], d))
            J.append([k, 0, 0, 0])
            W.append([1, 0, 0, 0])
        I += [base, base + 1, base + 2]
    P = np.array(P, "<f4")
    lo, hi = P.min(0), P.max(0)
    ibm = np.concatenate([np.array([[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [-w[0], -w[1], -w[2], 1]], "<f4").ravel()
                          for w in world])
    blobs = [P.tobytes(), np.array(J, "<u2").tobytes(), np.array(W, "<f4").tobytes(), np.array(I, "<u4").tobytes(),
             ibm.tobytes()]
    views, off = [], 0
    for b in blobs:
        views.append({"buffer": 0, "byteOffset": off, "byteLength": len(b)})
        off += len(b)
    nodes = [{"name": nm, "translation": list(map(float, t))} for nm, _, t in joints]
    for i, (_, p, _) in enumerate(joints):
        if p >= 0:
            nodes[p].setdefault("children", []).append(i)
    roots = [i for i, (_, p, _) in enumerate(joints) if p < 0]
    nodes.append({"name": "body", "mesh": 0, "skin": 0})
    g = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": roots + [n]}], "nodes": nodes,
         "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "JOINTS_0": 1, "WEIGHTS_0": 2}, "indices": 3}]}],
         "skins": [{"joints": list(range(n)), "inverseBindMatrices": 4}],
         "accessors": [{"bufferView": 0, "componentType": 5126, "count": len(P), "type": "VEC3",
                        "min": lo.tolist(), "max": hi.tolist()},
                       {"bufferView": 1, "componentType": 5123, "count": len(P), "type": "VEC4"},
                       {"bufferView": 2, "componentType": 5126, "count": len(P), "type": "VEC4"},
                       {"bufferView": 3, "componentType": 5125, "count": len(I), "type": "SCALAR"},
                       {"bufferView": 4, "componentType": 5126, "count": n, "type": "MAT4"}],
         "bufferViews": views, "buffers": [{"byteLength": off}]}
    js = json.dumps(g).encode()
    js += b" " * (-len(js) % 4)
    bin_ = b"".join(blobs)
    bin_ += b"\0" * (-len(bin_) % 4)
    path.write_bytes(struct.pack("<III", 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(bin_))
                     + struct.pack("<II", len(js), 0x4E4F534A) + js + struct.pack("<II", len(bin_), 0x004E4942) + bin_)
    return path


def ual_arm():
    return [("pelvis", -1, (0, 1.0, 0)), ("spine_01", 0, (0, 0.2, 0)), ("clavicle_l", 1, (0.05, 0.3, 0)),
            ("upperarm_l", 2, (0.12, 0, 0)), ("hand_l", 3, (0.5, 0, 0)), ("clavicle_r", 1, (-0.05, 0.3, 0)),
            ("upperarm_r", 5, (-0.12, 0, 0))]


def mixamo_arm(arm_parent=2, flip=1.0):
    return [("mixamorig:Hips", -1, (0, 0.95, 0)), ("mixamorig:Spine", 0, (0, 0.21, 0)),
            ("mixamorig:LeftShoulder", 1, (flip * 0.05, 0.3, 0)), ("mixamorig:LeftArm", arm_parent, (flip * 0.13, 0, 0)),
            ("mixamorig:LeftHand", 3, (flip * 0.52, 0, 0)), ("mixamorig:RightShoulder", 1, (-flip * 0.05, 0.3, 0)),
            ("mixamorig:RightArm", 5, (-flip * 0.13, 0, 0))]


def test_glb_rigs_get_parent_side_and_marker_checks(tmp_path):
    t = write_rig(tmp_path / "ual.glb", ual_arm())
    good = write_rig(tmp_path / "good.glb", mixamo_arm(), weighted=[0, 1, 2, 3, 5, 6])      # LeftHand: no weights
    rep = rm.map_rigs(rm.load(t), rm.load(good))
    assert rep["counts"] == {"MATCH": 7, "UNMATCHED": 0, "EXTRA": 0, "AMBIGUOUS": 0}
    assert rep["checks"]["parent"] == 0 and rep["checks"]["side"] == 0 and rep["verdict"] == "MAPPED"
    assert rep["source_markers_no_influence"] == ["mixamorig:LeftHand"]
    wrong_parent = write_rig(tmp_path / "wp.glb", mixamo_arm(arm_parent=1))           # LeftArm hung off the Spine
    rep = rm.map_rigs(rm.load(t), rm.load(wrong_parent))
    bad = [r for r in rep["rows"] if r.get("parent_ok") is False]
    assert [r["target"] for r in bad] == ["upperarm_l"] and rep["verdict"] == "REFUSED"
    mirrored = write_rig(tmp_path / "mir.glb", mixamo_arm(flip=-1.0))                 # left joints on the right
    rep = rm.map_rigs(rm.load(t), rm.load(mirrored))
    assert rep["checks"]["side"] == 5 and rep["verdict"] == "REFUSED"                  # every _l/_r joint
    assert rm.main([str(t), str(good), "--out", str(tmp_path / "r.json"), "--md", str(tmp_path / "r.md")]) == 0
    assert "| 3 | upperarm_l | 03 mixamorig:LeftArm | MATCH | parent ok" in (tmp_path / "r.md").read_text()


def test_template_json_only_from_rigs_that_agree(tmp_path):
    a = write_rig(tmp_path / "a.glb", ual_arm())
    b = write_rig(tmp_path / "b.glb", ual_arm())
    assert rm.main(["--template-json", str(tmp_path / "t.json"), str(a), str(b)]) == 0
    tj = json.loads((tmp_path / "t.json").read_text())
    assert [j["name"] for j in tj["joints"]][:3] == ["pelvis", "spine_01", "clavicle_l"]
    assert tj["joints"][3]["parent"] == "clavicle_l" and len(tj["read_from_sha256"]) == 2
    other = ual_arm()
    other[3] = ("upperarm_l", 1, (0.12, 0, 0))
    c = write_rig(tmp_path / "c.glb", other)
    with pytest.raises(rm.MapRefused):
        rm.template_json([a, c])
    # a template JSON is a target with parents: the parent check runs against a GLB source
    rep = rm.map_rigs(rm.load(tmp_path / "t.json"), rm.load(write_rig(tmp_path / "g.glb", mixamo_arm())))
    assert rep["checks"]["parent"] == 0 and rep["checks"]["side"] == "NOT RUN"


def smartrig_joints():
    """The relayed 66 names in skin order, with Mixamo's usual parents and offsets (the relay gives the order and
    headfront's parent only, so the hierarchy here is an assumption for the landmark test)."""
    names = smartrig_names()
    at = {n: i for i, n in enumerate(names)}
    off = {"Hips": (0, 1.0, 0), "Spine": (0, 0.1, 0), "Spine1": (0, 0.12, 0), "Spine2": (0, 0.12, 0),
           "Neck": (0, 0.15, 0), "Head": (0, 0.1, 0), "HeadTop_End": (0, 0.2, 0)}
    par = {"Spine": "Hips", "Spine1": "Spine", "Spine2": "Spine1", "Neck": "Spine2", "Head": "Neck",
           "HeadTop_End": "Head"}
    out = []
    for n in names:
        b = n.replace("mixamorig:", "")
        if n == "headfront":
            out.append((n, at["mixamorig:Head"], (0, 0.1, 0.1)))
            continue
        if b in off:
            out.append((n, at["mixamorig:" + par[b]] if b in par else -1, off[b]))
            continue
        side = "Left" if b.startswith("Left") else "Right"
        x = 1.0 if side == "Left" else -1.0
        rest = b[len(side):]
        chain = {"Shoulder": ("Spine2", (0.05 * x, 0.1, 0)), "Arm": ("Shoulder", (0.1 * x, 0, 0)),
                 "ForeArm": ("Arm", (0.25 * x, 0, 0)), "Hand": ("ForeArm", (0.25 * x, 0, 0)),
                 "UpLeg": ("Hips", (0.1 * x, -0.05, 0)), "Leg": ("UpLeg", (0, -0.45, 0)),
                 "Foot": ("Leg", (0, -0.45, 0)), "ToeBase": ("Foot", (0, -0.05, 0.1)), "Toe_End": ("ToeBase", (0, 0, 0.05))}
        if rest in chain:
            p, t = chain[rest]
            pn = "mixamorig:" + (p if p in ("Spine2", "Hips") else side + p)
            out.append((n, at[pn], t))
            continue
        f, k = rest[len("Hand"):-1], int(rest[-1])
        pn = f"mixamorig:{side}Hand" if k == 1 else f"mixamorig:{side}Hand{f}{k - 1}"
        out.append((n, at[pn], (0.03 * x, 0, 0)))
    return out


def test_contacts_are_the_relayed_refs_and_what_the_locomotion_test_picks(tmp_path):
    t = {"names": template_names(), "parent": None, "pos": None, "height": None, "influences": None,
         "file": "t", "sha256": "0", "kind": "names"}
    rep = rm.map_rigs(t, rm.load(names_file(tmp_path / "smartrig.txt", smartrig_names())))
    got = {c["landmark"]: (c["source_index"], c["source"]) for c in rep["contacts"]}
    # AgentGPT's contact refs: saddle/pelvis Hips 0, handlebars LeftHand 11 / RightHand 35, pedals LeftFoot 58 /
    # RightFoot 63, head/waterline Head 5
    assert got["hips"] == (0, "mixamorig:Hips") and got["head"] == (5, "mixamorig:Head")
    assert got["hand_l"] == (11, "mixamorig:LeftHand") and got["hand_r"] == (35, "mixamorig:RightHand")
    assert got["foot_l"] == (58, "mixamorig:LeftFoot") and got["foot_r"] == (63, "mixamorig:RightFoot")
    assert got["toe_l"] == (59, "mixamorig:LeftToeBase") and got["thigh_r"] == (61, "mixamorig:RightUpLeg")
    assert rep["locomotion_joint_args"].startswith("--joint hips=mixamorig:Hips --joint head=mixamorig:Head")
    rm.markdown(rep)
    # the locomotion test's own name rules find the same joints on a rig with these names (no --joint needed);
    # neither HeadTop_End nor headfront is taken for the head, nor Toe_End for the toe
    sys.path.insert(0, str(HERE.parent / "acceptance"))
    import edon_anim as ea
    import locomotion_test as lt
    glb = write_rig(tmp_path / "smartrig.glb", smartrig_joints())
    rig = ea.Rig(glb.read_bytes())
    lm = {k: rig.names[v] for k, v in lt.landmarks(rig).items()}
    for c in rep["contacts"]:
        assert lm[c["landmark"]] == c["source"], c
