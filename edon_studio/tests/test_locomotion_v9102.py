"""V9.10.2 locomotion acceptance (Steven 12-19: walk / run / jump / ride / swim; AgentGPT relay 12-19: Meshy ride and
swim fail the loop and root-motion checks, fold the correction into the test).

The clips here are SYNTHETIC (built on the 65-joint UAL65 test fixture) and reproduce the reported failure modes: a
ride of 3.967 s that travels 7.631 m and does not close, a swim of 4.5 s that travels 1.971 m and does not close. The
real Meshy files are not in this repository."""
import json
import struct
import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent / "acceptance"))

import edon_anim as ea  # noqa: E402
import edon_fixtures as fx  # noqa: E402
import locomotion_test as lt  # noqa: E402
from edon_gltf_fix import append_animation, read_glb, write_glb  # noqa: E402

FPS = 60


def quat_x(deg):
    a = np.radians(np.asarray(deg, float)) / 2
    return np.stack([np.sin(a), np.zeros_like(a), np.zeros_like(a), np.cos(a)], -1)


def with_clip(raw, name, dur, make):
    r = ea.Rig(raw)
    t = np.linspace(0.0, dur, int(round(dur * FPS)) + 1)
    chans = [(r.names.index(n), path, vals) for n, path, vals in make(t, r)]
    return append_animation(raw, name, t, chans)


def rest_t(r, name):
    return np.asarray(r.t0[r.names.index(name)], float)


def ride_like(t, r, travel=7.631, period=1.5):
    """Pedalling: thighs and calves swing with `period`; the pelvis travels `travel` metres along z (root motion)."""
    T = t[-1]
    ph = 2 * np.pi * t / period
    pel = rest_t(r, "pelvis") + np.outer(t / T, [0.0, 0.0, travel])
    return [("pelvis", "translation", pel),
            ("thigh_l", "rotation", quat_x(55 * np.sin(ph))), ("thigh_r", "rotation", quat_x(-55 * np.sin(ph))),
            ("calf_l", "rotation", quat_x(35 + 30 * np.cos(ph))), ("calf_r", "rotation", quat_x(35 - 30 * np.cos(ph))),
            ("spine_01", "rotation", quat_x(8 * np.sin(2 * ph)))]


def swim_like(t, r, travel=1.971, period=1.3):
    T = t[-1]
    ph = 2 * np.pi * t / period
    pel = rest_t(r, "pelvis") + np.outer(t / T, [0.0, 0.0, travel])
    return [("pelvis", "translation", pel),
            ("upperarm_l", "rotation", quat_x(80 * np.sin(ph))), ("upperarm_r", "rotation", quat_x(-80 * np.sin(ph))),
            ("thigh_l", "rotation", quat_x(15 * np.sin(2 * ph))), ("thigh_r", "rotation", quat_x(-15 * np.sin(2 * ph)))]


def drift_only(t, r):
    """No repeating window: the spine turns 70 degrees over the clip."""
    return [("spine_01", "rotation", quat_x(70 * t / t[-1])),
            ("pelvis", "translation", np.repeat(rest_t(r, "pelvis")[None], len(t), 0))]


def still(t, r):
    return [("pelvis", "translation", np.repeat(rest_t(r, "pelvis")[None], len(t), 0))]


class A:
    """CLI-like options for lt.run()."""
    def __init__(self, **kw):
        self.fps = 0.0
        self.clip = None
        self.joint = None
        self.mount = self.mount_xf = self.rider_xf = None
        self.water_y = None
        self.swim_xf = None
        self.fix = None
        self.gates = str(lt.GATES)
        self.__dict__.update(kw)


def gates():
    return json.loads(lt.GATES.read_text())


@pytest.fixture()
def base():
    return fx.ual65_skinned_fixture_glb()


def run(tmp_path, raw, **kw):
    p = tmp_path / "rig.glb"
    p.write_bytes(raw)
    return lt.run([str(p)], A(**kw), gates())


# ---------------------------------------------------------------- landmarks
def test_landmarks_ual_names(base):
    r = ea.Rig(base)
    lm = {k: r.names[v] for k, v in lt.landmarks(r).items()}
    assert lm["hips"] == "pelvis" and lm["head"] == "head"
    assert lm["foot_l"] == "foot_l" and lm["toe_l"] == "ball_l" and lm["hand_r"] == "hand_r"


def test_landmarks_mixamo_style_names():
    names = ["Armature", "mixamorig:Hips", "mixamorig:Spine", "mixamorig:Head", "mixamorig:HeadTop_End",
             "mixamorig:LeftUpLeg", "mixamorig:LeftLeg", "mixamorig:LeftFoot", "mixamorig:LeftToeBase",
             "mixamorig:LeftToe_End", "mixamorig:LeftArm", "mixamorig:LeftForeArm", "mixamorig:LeftHand",
             "mixamorig:LeftHandIndex1", "mixamorig:RightUpLeg", "mixamorig:RightLeg", "mixamorig:RightFoot",
             "mixamorig:RightToeBase", "mixamorig:RightHand"]
    parent = {1: 0, 2: 1, 3: 2, 4: 3, 5: 1, 6: 5, 7: 6, 8: 7, 9: 8, 10: 2, 11: 10, 12: 11, 13: 12, 14: 1, 15: 14,
              16: 15, 17: 16, 18: 2}

    class FakeRig:
        pass
    r = FakeRig()
    r.names = names
    r.joints = np.arange(1, len(names))
    r.parent = np.array([parent.get(i, -1) for i in range(len(names))])
    lm = {k: names[v] for k, v in lt.landmarks(r).items()}
    assert lm["hips"] == "mixamorig:Hips"
    assert lm["head"] == "mixamorig:Head"
    assert lm["foot_l"] == "mixamorig:LeftFoot" and lm["toe_l"] == "mixamorig:LeftToeBase"
    assert lm["hand_l"] == "mixamorig:LeftHand" and lm["thigh_r"] == "mixamorig:RightUpLeg"


# ---------------------------------------------------------------- AgentGPT's reported failure modes, and the fix
def test_ride_like_clip_fails_loop_and_root_then_fix_passes(tmp_path, base):
    raw = with_clip(base, "Bicycle_Ride_Loop", 3.967, ride_like)
    out = tmp_path / "fixed.glb"
    rep = run(tmp_path, raw, fix=str(out))
    clip = rep["states"]["ride"]["clips"][0]
    assert clip["checks"]["loop"]["verdict"] == "FAIL"
    assert clip["checks"]["loop"]["endpoint_max_deg"] > 20
    assert clip["checks"]["root_motion"]["verdict"] == "FAIL"
    assert clip["checks"]["root_motion"]["hips_travel_m"] == pytest.approx(7.631, abs=0.01)
    assert clip["checks"]["mount"]["verdict"] == "MISSING"            # no mount given: not measured, not invented
    fx_ = rep["fix"]["fixes"][0]
    assert fx_["fixed_clip"] == "Bicycle_Ride_EdonFix_Loop"
    assert fx_["window_s"][1] - fx_["window_s"][0] == pytest.approx(3.0, abs=1.0 / FPS)   # two whole pedal cycles
    assert fx_["max_correction_deg"] < 1.0
    assert fx_["after"]["loop"] == "PASS" and fx_["after"]["root_motion"] == "PASS" and fx_["verdict"] == "PASS"
    assert fx_["after_root"]["hips_travel_m"] < 0.01
    r2 = ea.Rig(out.read_bytes())                                       # the original clip is kept (rollback)
    assert {c.name for c in r2.clips} == {"Bicycle_Ride_Loop", "Bicycle_Ride_EdonFix_Loop"}


def test_swim_like_clip_fails_then_fix_passes(tmp_path, base):
    raw = with_clip(base, "Swim_Fwd_Loop", 4.5, swim_like)
    out = tmp_path / "fixed.glb"
    rep = run(tmp_path, raw, fix=str(out))
    clip = rep["states"]["swim"]["clips"][0]
    assert clip["checks"]["loop"]["verdict"] == "FAIL" and clip["checks"]["root_motion"]["verdict"] == "FAIL"
    assert clip["checks"]["root_motion"]["hips_travel_m"] == pytest.approx(1.971, abs=0.01)
    assert clip["checks"]["waterline"]["verdict"] == "MISSING"
    fx_ = rep["fix"]["fixes"][0]
    assert fx_["window_s"][1] - fx_["window_s"][0] == pytest.approx(3.9, abs=1.0 / FPS)   # three whole strokes
    assert fx_["verdict"] == "PASS" and fx_["max_correction_deg"] < 1.0


def test_fix_refuses_to_hide_a_clip_that_never_repeats(tmp_path, base):
    raw = with_clip(base, "Walk_Loop", 2.0, drift_only)
    rep = run(tmp_path, raw, fix=str(tmp_path / "fixed.glb"))
    fx_ = rep["fix"]["fixes"][0]
    assert fx_["max_correction_deg"] > gates()["fix_max_correction_deg"]
    assert fx_["verdict"] == "FAIL" and "regenerate" in fx_["reason"]


def test_fix_keeps_geometry_bytes(tmp_path, base):
    raw = with_clip(base, "Swim_Fwd_Loop", 4.5, swim_like)
    out = tmp_path / "fixed.glb"
    run(tmp_path, raw, fix=str(out))
    g0, b0 = read_glb(raw)
    g1, b1 = read_glb(out.read_bytes())

    def mesh_bytes(g, b):
        res = []
        for m in g["meshes"]:
            for p in m["primitives"]:
                for acc in list(p["attributes"].values()) + ([p["indices"]] if "indices" in p else []):
                    a = g["accessors"][acc]
                    v = g["bufferViews"][a["bufferView"]]
                    start = v.get("byteOffset", 0) + a.get("byteOffset", 0)
                    res.append(bytes(b[start:start + v["byteLength"]]))
        return res
    assert mesh_bytes(g0, b0) == mesh_bytes(g1, b1)
    assert b1[:len(b0)] == b0                                            # new data only appended


# ---------------------------------------------------------------- feet
def feet_track(slide=0.0, n=121, speed=1.0, period=1.0):
    """Four joints (foot_l, toe_l, foot_r, toe_r) of an in-place cycle: a planted foot moves back at `speed`, except
    that it lags by `slide` m/s in the middle third of its stance; a swinging foot is lifted 0.2 m and carried back to
    where the stance starts, so the track is continuous and periodic."""
    t = np.linspace(0.0, period, n)
    P = np.zeros((n, 4, 3))
    lag_total = slide * period * (1.0 / 6.0)
    for k, off in ((0, 0.0), (2, 0.5)):
        ph = np.mod(t / period + off, 1.0)
        stance = ph < 0.5
        lag = slide * period * np.clip(ph - 1.0 / 6.0, 0.0, 1.0 / 6.0)
        z_stance = 0.25 - speed * period * ph + lag
        z_end = 0.25 - speed * period * 0.5 + lag_total
        z_swing = z_end + (0.25 - z_end) * (ph - 0.5) / 0.5
        z = np.where(stance, z_stance, z_swing)
        y = np.where(stance, 0.0, 0.2)
        for j in (k, k + 1):
            P[:, j, 1] = y
            P[:, j, 2] = z
    return t, P


def test_foot_slide_planted_passes_sliding_fails():
    lm = {"foot_l": 0, "toe_l": 1, "foot_r": 2, "toe_r": 3}
    rest_y = np.zeros(4)
    g = gates()
    t, P = feet_track()
    ok = lt.foot_metrics(P, lm, t, 1.8, g, rest_y, True, 0.0)
    assert ok["verdict"] == "PASS" and ok["ground_speed_mps"] == pytest.approx(1.0, abs=0.02)
    t, P = feet_track(slide=0.6)
    bad = lt.foot_metrics(P, lm, t, 1.8, g, rest_y, True, 0.0)
    assert bad["verdict"] == "FAIL" and bad["slide_p95_mps"] > 0.3
    assert bad["diagnosis"]["skid_share"]["mid"] > 0.5                    # the slide is placed mid-stance


# ---------------------------------------------------------------- mount and water
def box_glb(lo, hi):
    lo, hi = np.asarray(lo, float), np.asarray(hi, float)
    c = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])], np.float32)
    f = np.array([[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6],
                  [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]], np.uint16)
    blob = c.tobytes() + f.tobytes()
    blob += b"\x00" * (-len(blob) % 4)
    g = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0}],
         "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}],
         "buffers": [{"byteLength": len(blob)}],
         "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": c.nbytes},
                         {"buffer": 0, "byteOffset": c.nbytes, "byteLength": f.nbytes}],
         "accessors": [{"bufferView": 0, "componentType": 5126, "count": 8, "type": "VEC3",
                        "min": c.min(0).tolist(), "max": c.max(0).tolist()},
                       {"bufferView": 1, "componentType": 5123, "count": 36, "type": "SCALAR"}]}
    return write_glb(g, blob)


def lowest_hip_vertex(raw):
    r = ea.Rig(raw)
    lm = lt.landmarks(r)
    tj = lt.top_joint(r)
    js = [int(np.where(r.joints == lm[k])[0][0]) for k in ("hips", "thigh_l", "thigh_r")]
    G, M = r.pose(None, [0.0])
    V = r.deform(r.blend(M))[0]
    return float(V[np.isin(tj, js), 1].min())


def test_mount_seated_passes_sunk_and_poking_feet_fail(tmp_path, base):
    raw = with_clip(base, "Driving_Loop", 1.0, still)
    y0 = lowest_hip_vertex(raw)
    seat = tmp_path / "seat.glb"
    seat.write_bytes(box_glb([-0.6, -1.0, -0.6], [0.6, y0 - 0.02, 0.6]))            # seat top 2 cm under the hips
    rep = run(tmp_path, raw, mount=str(seat), mount_xf="0,0,0,0", rider_xf="0,0,0,0")
    m = rep["states"]["ride"]["clips"][0]["checks"]["mount"]
    assert m["verdict"] == "PASS" and m["deepest_sink_m"] == pytest.approx(0.02, abs=0.002)   # lowest vertex: 2 cm up
    seat.write_bytes(box_glb([-0.6, -1.0, -0.6], [0.6, y0 + 0.20, 0.6]))            # rider 20 cm inside the seat
    m = run(tmp_path, raw, mount=str(seat), mount_xf="0,0,0,0", rider_xf="0,0,0,0")["states"]["ride"]["clips"][0]["checks"]["mount"]
    assert m["verdict"] == "FAIL" and "sunk" in m["reason"] and m["deepest_sink_m"] == pytest.approx(-0.20, abs=0.005)
    assert m["rider_dy_to_seat_m"] == pytest.approx(0.20, abs=0.005)
    seat.write_bytes(box_glb([-0.6, 0.3, -0.6], [0.6, y0 - 0.02, 0.6]))             # body bottom above the feet
    m = run(tmp_path, raw, mount=str(seat), mount_xf="0,0,0,0", rider_xf="0,0,0,0")["states"]["ride"]["clips"][0]["checks"]["mount"]
    assert m["verdict"] == "FAIL" and "feet poke out" in m["reason"]


def test_waterline_and_suggested_height(tmp_path, base):
    raw = with_clip(base, "Swim_Fwd_Loop", 1.0, still)
    # the fixture is one triangle per joint, most of them on the fingers at 1.47-1.52 m and the head joint at 1.63 m:
    # water at 1.55 m covers 92% of its vertices and leaves the head joint above
    rep = run(tmp_path, raw, water_y=1.55, swim_xf="0,0,0,0")
    w = rep["states"]["swim"]["clips"][0]["checks"]["waterline"]
    assert w["verdict"] == "PASS" and w["head_above_frac"] == 1.0 and 0.3 <= w["submerged_frac_mean"] <= 0.95
    rep = run(tmp_path, raw, water_y=2.5, swim_xf="0,0,0,0")                       # head under water: fails
    w = rep["states"]["swim"]["clips"][0]["checks"]["waterline"]
    assert w["verdict"] == "FAIL" and w["head_above_frac"] == 0.0
    assert w["root_dy_to_pass_m"] is not None and w["root_dy_to_pass_m"] > 0.8
    assert w["at_that_height"]["head_above_frac"] >= gates()["swim_head_above_frac_min"]


# ---------------------------------------------------------------- missing states, transitions, CLI
def test_missing_states_are_listed_not_invented(tmp_path, base):
    raw = with_clip(base, "Swim_Fwd_Loop", 4.5, swim_like)
    rep = run(tmp_path, raw)
    for st in ("walk", "run", "jump", "ride"):
        assert rep["states"][st]["verdict"] == "MISSING" and rep["states"][st]["clips"] == []
    miss = [t for t in rep["transitions"] if t["verdict"] == "MISSING"]
    assert miss and all("no clip for" in t["reason"] for t in miss)
    assert lt.exit_code(rep) == 3                                       # the swim itself fails


def test_transition_v2_limit_uses_the_clips_own_hips_motion():
    g = gates()
    assert g["version"] >= 2 and g["transition_hips_step_own_ratio"] > 1.0
    for k, v in {"loop_max_deg": 5.0, "loop_seam_ratio": 2.5, "in_place_max_frac": 0.03, "contact_height_frac": 0.025,
                 "slide_p95_frac_of_speed": 0.2, "transition_speed_ratio": 2.0, "transition_hips_step_frac": 0.02,
                 "fix_max_correction_deg": 20.0}.items():
        assert g[k] == v, f"{k}: thresholds change only as the gates file's 'revised' list records"


def test_cli_writes_report_and_exit_code(tmp_path, base):
    raw = with_clip(base, "Bicycle_Ride_Loop", 3.967, ride_like)
    p = tmp_path / "rig.glb"
    p.write_bytes(raw)
    out = tmp_path / "rep.json"
    code = lt.main([str(p), "--out", str(out)])
    rep = json.loads(out.read_text())
    assert code == 3 and rep["states"]["ride"]["verdict"] == "FAIL"
    assert rep["gates_sha256"] == lt.sha256(lt.GATES.read_bytes())
    assert struct.unpack("<I", p.read_bytes()[:4])[0] == 0x46546C67   # input untouched (GLB magic)
