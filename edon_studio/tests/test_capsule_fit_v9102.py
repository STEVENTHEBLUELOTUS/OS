"""V9.10.2 fitted collision capsule (acceptance/capsule_fit.py), Steven 12-19: "characters in the map: measure hero
LOD and fitted collision capsule". Small synthetic rigs with known geometry: a trunk ring of radius 0.15 m off the
origin, arms to x = +-0.7 m, legs that stride in a clip. The hero itself is measured in the evidence."""
import json
import struct
import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "acceptance"))
sys.path.insert(0, str(HERE.parent))
import capsule_fit as cf  # noqa: E402
from edon_gltf_fix import append_animation  # noqa: E402

CX, CZ, RING = 0.03, -0.02, 0.15
UAL = {"pelvis": "pelvis", "spine": "spine_01", "head": "Head", "cl": "clavicle_{s}", "ua": "upperarm_{s}",
       "hand": "hand_{s}", "th": "thigh_{s}", "calf": "calf_{s}", "foot": "foot_{s}"}
MIXAMO = {"pelvis": "mixamorig:Hips", "spine": "mixamorig:Spine", "head": "mixamorig:Head",
          "cl": "mixamorig:{S}Shoulder", "ua": "mixamorig:{S}Arm", "hand": "mixamorig:{S}Hand",
          "th": "mixamorig:{S}UpLeg", "calf": "mixamorig:{S}Leg", "foot": "mixamorig:{S}Foot"}
PLAIN = {"pelvis": "base", "spine": "mid", "head": "top", "cl": "a{s}", "ua": "b{s}", "hand": "c{s}",
         "th": "d{s}", "calf": "e{s}", "foot": "f{s}"}


def body(names):
    """Joints [(name, parent, translation)] and vertices [(joint index, point)]: a 1.8 m figure."""
    def nm(key, s=""):
        return names[key].format(s="l" if s == "l" else "r", S="Left" if s == "l" else "Right")
    J = [(nm("pelvis"), -1, (0, 1.0, 0)), (nm("spine"), 0, (0, 0.3, 0)), (nm("head"), 1, (0, 0.4, 0))]
    for s, x in (("l", 1), ("r", -1)):
        J += [(nm("cl", s), 1, (0.08 * x, 0.2, 0)), (nm("ua", s), len(J), (0.1 * x, 0, 0)),
              (nm("hand", s), len(J) + 1, (0.5 * x, 0, 0))]
    for s, x in (("l", 1), ("r", -1)):
        J += [(nm("th", s), 0, (0.1 * x, -0.05, 0)), (nm("calf", s), len(J), (0, -0.45, 0)),
              (nm("foot", s), len(J) + 1, (0, -0.5, 0))]
    world = []
    for _, p, t in J:
        world.append(np.add(world[p], t) if p >= 0 else np.array(t, float))
    V = []
    ring = [(CX + RING * np.cos(a), CZ + RING * np.sin(a)) for a in np.linspace(0, 2 * np.pi, 24, endpoint=False)]
    for j, y in ((0, 1.0), (1, 1.3)):
        V += [(j, (x, y, z)) for x, z in ring]
    V += [(2, (CX + 0.1 * np.cos(a), 1.8, CZ + 0.1 * np.sin(a))) for a in np.linspace(0, 2 * np.pi, 12, endpoint=False)]
    for k in range(len(J)):
        nmk = J[k][0]
        w = world[k]
        if k in (4, 7):                                   # upper arms: a point half way
            V.append((k, tuple(w + np.array([0.25 * np.sign(w[0]), 0, 0]))))
        if k in (5, 8):                                   # hands at x = +-0.7
            V.append((k, (0.7 * np.sign(w[0]), 1.5, 0.0)))
        if k in (9, 10, 12, 13):                          # thighs and calves: a small ring
            V += [(k, (w[0] + 0.05 * np.cos(a), w[1] - 0.2, w[2] + 0.05 * np.sin(a))) for a in (0, 2.1, 4.2)]
        if k in (11, 14):                                 # feet on the floor
            V += [(k, (w[0], 0.0, 0.08)), (k, (w[0], 0.0, -0.04))]
        del nmk
    return J, V, world


def write_glb(path: Path, J, V, world):
    n = len(J)
    P = np.array([p for _, p in V], "<f4")
    Jt = np.array([[j, 0, 0, 0] for j, _ in V], "<u2")
    W = np.array([[1, 0, 0, 0]] * len(V), "<f4")
    I = np.array([[i, (i + 1) % len(V), (i + 2) % len(V)] for i in range(0, len(V) - 2, 3)], "<u4").ravel()
    ibm = np.concatenate([np.array([[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [-w[0], -w[1], -w[2], 1]],
                                   "<f4").ravel() for w in world])
    blobs = [P.tobytes(), Jt.tobytes(), W.tobytes(), I.tobytes(), ibm.tobytes()]
    views, off = [], 0
    for b in blobs:
        views.append({"buffer": 0, "byteOffset": off, "byteLength": len(b)})
        off += len(b)
    nodes = [{"name": nm, "translation": list(map(float, t))} for nm, _, t in J]
    for i, (_, p, _) in enumerate(J):
        if p >= 0:
            nodes[p].setdefault("children", []).append(i)
    nodes.append({"name": "body", "mesh": 0, "skin": 0})
    g = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0, n]}], "nodes": nodes,
         "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "JOINTS_0": 1, "WEIGHTS_0": 2}, "indices": 3}]}],
         "skins": [{"joints": list(range(n)), "inverseBindMatrices": 4}],
         "accessors": [{"bufferView": 0, "componentType": 5126, "count": len(P), "type": "VEC3",
                        "min": P.min(0).tolist(), "max": P.max(0).tolist()},
                       {"bufferView": 1, "componentType": 5123, "count": len(P), "type": "VEC4"},
                       {"bufferView": 2, "componentType": 5126, "count": len(P), "type": "VEC4"},
                       {"bufferView": 3, "componentType": 5125, "count": len(I), "type": "SCALAR"},
                       {"bufferView": 4, "componentType": 5126, "count": n, "type": "MAT4"}],
         "bufferViews": views, "buffers": [{"byteLength": off}]}
    js = json.dumps(g).encode()
    js += b" " * (-len(js) % 4)
    bin_ = b"".join(blobs)
    bin_ += b"\0" * (-len(bin_) % 4)
    raw = (struct.pack("<III", 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(bin_))
           + struct.pack("<II", len(js), 0x4E4F534A) + js + struct.pack("<II", len(bin_), 0x004E4942) + bin_)
    path.write_bytes(raw)
    return raw


def quat_x(deg):
    a = np.radians(np.asarray(deg, float)) / 2
    return np.stack([np.sin(a), np.zeros_like(a), np.zeros_like(a), np.cos(a)], -1)


def with_walk(raw, J, swing=40.0, travel=0.0):
    """Walk_Loop: thighs swing +-swing degrees about x over 1 s; the pelvis travels `travel` m along z."""
    t = np.linspace(0, 1.0, 31)
    ph = 2 * np.pi * t
    th = [9, 12]                                          # the two thighs (body() order)
    pel = np.array(J[0][2], float) + np.outer(t, [0, 0, travel])
    chans = [(th[0], "rotation", quat_x(swing * np.sin(ph))), (th[1], "rotation", quat_x(-swing * np.sin(ph))),
             (0, "translation", pel)]
    return append_animation(raw, "Walk_Loop", t, chans)


@pytest.fixture()
def ual(tmp_path):
    J, V, w = body(UAL)
    raw = write_glb(tmp_path / "ual.glb", J, V, w)
    return J, raw


def test_trunk_ring_gives_the_axis_and_radius_arms_and_legs_excluded(tmp_path, ual):
    J, raw = ual
    rep = cf.fit(with_walk(raw, J))
    assert rep["parts"] == {"trunk": 24 * 2 + 12, "legs": 4 * 3 + 2 * 2, "arms": 4}
    assert rep["chain_roots"] == {"arms": ["upperarm_l", "upperarm_r"], "legs": ["thigh_l", "thigh_r"]}
    assert rep["axis"]["x"] == pytest.approx(CX, abs=1e-6) and rep["axis"]["z"] == pytest.approx(CZ, abs=1e-6)
    r = rep["radii"]
    assert r["trunk_max"] == pytest.approx(RING, abs=1e-6)
    assert r["full_rest"] == pytest.approx(np.hypot(0.7 + CX, CZ), abs=1e-5)      # the far hand, arms included
    # the striding foot leaves the trunk capsule: the right foot's toe point (0.95 m under the hip, 0.08 m ahead)
    # at the largest sampled swing, 40 x sin(2 pi 8/30) degrees, seen from the axis
    a = np.radians(40 * np.sin(2 * np.pi * 8 / 30))
    reach = np.hypot(-0.1 - CX, 0.95 * np.sin(a) + 0.08 * np.cos(a) - CZ)
    assert r["body_max"] == pytest.approx(reach, abs=1e-5) and r["body_max"] > r["body_rest"] + 0.3
    assert rep["rest"]["height"] == pytest.approx(1.8, abs=1e-6) and rep["rest"]["bottom"] == pytest.approx(0, abs=1e-6)
    f = rep["fitted"]
    assert f["radius"] == pytest.approx(RING, abs=1e-6) and f["centre"][1] == pytest.approx(0.9, abs=1e-6)
    assert rep["clips_measured"] == ["Walk_Loop"] and rep["per_clip"][1]["state"] == "walk"


def test_mixamo_names_give_the_same_capsule(tmp_path, ual):
    J, raw = ual
    Jm, Vm, wm = body(MIXAMO)
    rm = cf.fit(with_walk(write_glb(tmp_path / "m.glb", Jm, Vm, wm), Jm))
    ru = cf.fit(with_walk(raw, J))
    assert rm["chain_roots"] == {"arms": ["mixamorig:LeftArm", "mixamorig:RightArm"],
                                 "legs": ["mixamorig:LeftUpLeg", "mixamorig:RightUpLeg"]}
    assert rm["radii"] == ru["radii"] and rm["parts"] == ru["parts"]


def test_unknown_names_are_refused_unless_the_roots_are_given(tmp_path):
    J, V, w = body(PLAIN)
    raw = write_glb(tmp_path / "p.glb", J, V, w)
    with pytest.raises(cf.CapsuleRefused):
        cf.fit(raw)
    with pytest.raises(cf.CapsuleRefused):
        cf.fit(raw, arm_root=["bl"], leg_root=["dl", "dr"])                  # one side only
    rep = cf.fit(raw, arm_root=["bl", "br"], leg_root=["dl", "dr"])
    assert rep["radii"]["trunk_max"] == pytest.approx(RING, abs=1e-6) and rep["parts"]["arms"] == 4
    out = tmp_path / "r.json"
    assert cf.main([str(tmp_path / "p.glb"), "--out", str(out)]) == 2 and not out.exists()


def test_travel_is_brought_back_in_place(tmp_path, ual):
    J, raw = ual
    rep = cf.fit(with_walk(raw, J, travel=2.0))
    row = rep["per_clip"][1]
    assert row["root_motion_removed"] is True and row["hips_travel_m"] == pytest.approx(2.0, abs=1e-6)
    assert rep["radii"]["trunk_max"] == pytest.approx(RING, abs=1e-6)
    still = cf.fit(with_walk(raw, J, travel=0.02))                            # 1% of the height: in place
    assert still["per_clip"][1]["root_motion_removed"] is False


def test_compare_and_cli(tmp_path, ual):
    J, raw = ual
    p = tmp_path / "w.glb"
    p.write_bytes(with_walk(raw, J))
    out = tmp_path / "cap.json"
    assert cf.main([str(p), "--out", str(out), "--compare", "interior=0.36,1.76", "--scale", "0.25"]) == 0
    rep = json.loads(out.read_text())
    c = rep["compare"][0]
    assert c["verdict"] == "PASS" and c["holds_trunk"] and c["height_off"] == pytest.approx(-0.04 / 1.8, abs=1e-6)
    assert rep["world"]["radius"] == pytest.approx(RING / 4, abs=1e-6) and rep["world"]["height"] == pytest.approx(0.45)
    assert cf.main([str(p), "--out", str(out), "--compare", "thin=0.1,1.8"]) == 3          # does not hold the trunk
    assert json.loads(out.read_text())["compare"][0]["holds_trunk"] is False
    assert cf.main([str(p), "--out", str(out), "--compare", "short=0.2,1.5"]) == 3         # 17% short
    with pytest.raises(SystemExit):
        cf.main([str(p), "--out", str(out), "--compare", "bad=0.2"])


def test_min_circle_matches_brute_force():
    rng = np.random.default_rng(3)
    for _ in range(12):
        P = rng.normal(size=(14, 2)) * rng.uniform(0.1, 2.0, 2)
        c, r = cf.min_circle(P)
        assert np.hypot(*(P - c).T).max() <= r + 1e-9
        # no smaller circle through any 2 or 3 of the points holds them all
        best = np.inf
        n = len(P)
        for i in range(n):
            for j in range(i + 1, n):
                cc, rr = cf._circle2(P[i], P[j])
                if np.hypot(*(P - cc).T).max() <= rr + 1e-9:
                    best = min(best, rr)
                for k in range(j + 1, n):
                    cc, rr = cf._circle3(P[i], P[j], P[k])
                    if rr < best and np.hypot(*(P - cc).T).max() <= rr + 1e-9:
                        best = rr
        assert r == pytest.approx(best, abs=1e-9)
