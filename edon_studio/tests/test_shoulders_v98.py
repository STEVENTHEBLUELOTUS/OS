"""V9.8: Sofia's back, arms and shoulders (Steven's 12-16 brief), on the SYNTHETIC fixture tests/shoulder_synth.py.

Her files are not in this session, so these tests rebuild the path her rig took on a closed, mirror-symmetric
humanoid with bone heat on the fitted skeleton, and check each part of the fix:
- the defect: plain top-4 with the hard far-influence cut (Sofia's V9.3 build) folds and creases the back and the
  upper arms, and drops bones in one step where five or more overlap;
- the build fix: edon_fit_rig's command line now builds smooth top-4 (top4_smooth) with the far fade, and that
  build folds nothing there; rig_batch keeps smooth unless another top-4 passes 2 or more screen clips more
  (Sofia's plain won by one clip);
- the parts: top4_smooth's invariants, the far fade (0 = the old cut exactly), surface_graph's edge lengths (and
  _welded_graph's doubled ones, kept because the arm fade radii were tuned on them);
- the audit's regions (back, shoulders, upper arms, elbows, forearms; left/right) and the repair of an existing
  rig (fluidity_fix: smooth re-cut, hands and fingers byte-identical, garments not poking more);
- Blender's bone heat (when Blender is installed): misaimed imported bones are re-aimed and the floor root is kept
  out of the solve.
"""
import io
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "acceptance"))
import edon_anim as ea  # noqa: E402
import edon_fit_rig as fr  # noqa: E402
import edon_garment as eg  # noqa: E402
import fluidity_audit as fa  # noqa: E402
import fluidity_fix as ff  # noqa: E402
import garment_synth as gs  # noqa: E402
import rig_batch  # noqa: E402
import shoulder_synth as ss  # noqa: E402

BLENDER = shutil.which("blender")
BODY = ("back", "upperarm_l", "upperarm_r")


@pytest.fixture(scope="module")
def plain():
    raw, _ = ss.rig("plain", far_fade=0.0)               # Sofia's V9.3 build
    return raw, fa.audit(raw)


@pytest.fixture(scope="module")
def v98():
    raw, rep = ss.rig("smooth", far_fade=fr.FAR_FADE)    # what the V9.8 command line builds
    return raw, fa.audit(raw), rep


def _dense(J, W, n):
    out = np.zeros((len(J), n))
    for k in range(J.shape[1]):
        np.add.at(out, (np.arange(len(J)), J[:, k].astype(int)), W[:, k])
    return out


# ---------------------------------------------------------------- the fixture
def test_fixture_is_one_closed_mirror_symmetric_surface():
    V, F, _ = ss.figure()
    e = np.sort(np.vstack([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]]), 1)
    _, cnt = np.unique(e, axis=0, return_counts=True)
    assert not (cnt % 2).any()                                         # no open edge: closed
    from scipy.spatial import cKDTree
    d, _ = cKDTree(V).query(V * np.array([-1, 1, 1]))
    assert d.max() < 1e-6                                              # symmetric about x = 0
    vol = np.einsum("ij,ij->i", V[F[:, 0]], np.cross(V[F[:, 1]], V[F[:, 2]])).sum() / 6
    assert vol > 0.05                                                  # wound outward


def test_heat_overlaps_five_bones_at_the_shoulders_and_upper_back():
    _, P, _ = ss.humanoid_glb()
    _, _, heat = ss.prepared()
    W = np.load(io.BytesIO(heat))["weights"]
    assert (W.sum(1) > 0.8).all()                                      # Blender's heat limit drops the smallest
    many = (W > 0).sum(1) >= 5
    up = P[:, 1] > np.percentile(P[:, 1], 65)
    assert (many & up).sum() > 1000                                    # what top-4 has to cut down (1,564)


# ---------------------------------------------------------------- the defect and the build fix
def test_sofias_v93_build_folds_the_back_and_upper_arms(plain):
    _, a = plain
    w = a["regions"]["worst"]
    assert w["back"]["inverted"] >= 10 and w["back"]["collapsed"] >= 5
    assert w["back"]["crease_max_deg"] > 150 and w["back"]["rank_drops_ge_0.05"] > 300
    assert w["upperarm_l"]["inverted"] > 0 and w["upperarm_r"]["inverted"] > 0
    assert w["upperarm_l"]["crease_max_deg"] > 120 and w["upperarm_r"]["crease_max_deg"] > 120
    assert a["skin"]["rank_boundary"]["inferred_top4"] == "plain-like"
    assert any(f.startswith("region back:") and "fold over" in f for f in a["flags"])


def test_v98_build_folds_nothing_there(plain, v98):
    _, a0 = plain
    _, a, rep = v98
    assert rep["top4"] == "smooth" and rep["far_fade"] == fr.FAR_FADE
    w, w0 = a["regions"]["worst"], a0["regions"]["worst"]
    for g in BODY:
        assert w[g]["inverted"] == 0 and w[g]["collapsed"] == 0, g
        assert w[g]["crease_max_deg"] < 0.4 * w0[g]["crease_max_deg"], g
        assert w[g]["disagreement_p99"] < 0.7 * w0[g]["disagreement_p99"], g
    assert w["back"]["rank_drops_ge_0.05"] < 0.5 * w0["back"]["rank_drops_ge_0.05"]
    assert w["back"]["mirror_weight_diff_p95"] < 0.7 * w0["back"]["mirror_weight_diff_p95"]
    assert a["skin"]["rank_boundary"]["inferred_top4"] != "plain-like"
    for g in ("shoulder_l", "shoulder_r"):                             # the shoulders keep what they had
        assert w[g]["inverted"] <= w0[g]["inverted"] and w[g]["thickness_p5"] >= 0.99 * w0[g]["thickness_p5"]


def test_cli_builds_smooth_top4_with_the_far_fade_by_default(tmp_path, monkeypatch):
    seen = []

    def fake_build(data, tpl, **kw):
        seen.append(kw)
        return b"glTF", {"triangles": 0, "clips": 0, "flags": [], "nearest_surface_m": {"mean": 0.0}}, (None,) * 4
    monkeypatch.setattr(fr, "build", fake_build)
    for f in ("t.glb", "s.glb"):
        (tmp_path / f).write_bytes(b"x")
    base = [str(tmp_path / "t.glb"), str(tmp_path / "s.glb"), str(tmp_path / "o.glb")]
    assert fr.main(base) == 0
    assert seen[-1]["top4_mode"] == "smooth" and seen[-1]["far_fade"] == fr.FAR_FADE == 0.05
    assert fr.main(base + ["--top4", "plain", "--far-fade", "0"]) == 0   # Sofia's V9.3 build, on request
    assert seen[-1]["top4_mode"] == "plain" and seen[-1]["far_fade"] == 0.0


def test_python_build_keeps_its_v93_defaults():
    import inspect
    sig = inspect.signature(fr.build)
    assert sig.parameters["top4_mode"].default == "continuous" and sig.parameters["far_fade"].default == 0.0
    with pytest.raises(ValueError):
        fr.build(b"", b"", top4_mode="other")


def test_batch_keeps_smooth_unless_another_passes_two_more_screen_clips():
    pick = rig_batch.choose_top4
    assert pick({"continuous": {"SCREEN_PASS": 39}, "plain": {"SCREEN_PASS": 40}}) == "continuous"   # Sofia, V9.3
    assert pick({"smooth": {"SCREEN_PASS": 39}, "continuous": {"SCREEN_PASS": 40},
                 "plain": {"SCREEN_PASS": 40}}) == "smooth"
    assert pick({"smooth": {"SCREEN_PASS": 38}, "continuous": {"SCREEN_PASS": 40},
                 "plain": {"SCREEN_PASS": 41}}) == "plain"
    assert pick({"smooth": {"SCREEN_PASS": 38}, "continuous": {"SCREEN_PASS": 41},
                 "plain": {"SCREEN_PASS": 41}}) == "continuous"                                   # tie: preference
    assert pick({"smooth": "screen failed", "continuous": {"SCREEN_PASS": 30}}) == "continuous"
    assert pick({"smooth": {"SCREEN_PASS": 0}}) == "smooth"
    with pytest.raises(ValueError):
        pick({})
    assert rig_batch.TOP4_MARGIN == 2 and rig_batch.TOP4_MODES[0] == "smooth"


def _stamped(path, version="9.8", reaim=True, deform_root=False, root_on=None):
    """The fixture's heat (no stamp, no root column) saved with a V9.8-style stamp; root_on: vertices given 0.5
    root weight (the rest of their weight halved)."""
    z = np.load(io.BytesIO(ss.prepared()[2]))
    W, names = z["weights"].copy(), [str(x) for x in z["names"]]
    if root_on is not None:
        W = np.c_[W, np.zeros(len(W), np.float32)]
        names.append("root")
        W[root_on] *= 0.5
        W[root_on, -1] = 0.5
    extra = {} if version is None else {"heat_version": np.array(version), "reaim": np.array(reaim),
                                        "deform_root": np.array(deform_root)}
    np.savez(path, positions=z["positions"], weights=W, names=np.array(names), **extra)
    return str(path)


def test_batch_reuses_only_v98_heat_files(tmp_path, monkeypatch):
    cur = rig_batch.heat_is_current
    assert cur(_stamped(tmp_path / "a.npz")) is True
    assert cur(_stamped(tmp_path / "b.npz", version=None)) is False                 # V9.3-V9.7 files
    assert cur(_stamped(tmp_path / "c.npz", deform_root=True)) is False
    assert cur(_stamped(tmp_path / "d.npz", reaim=False)) is False
    assert cur(_stamped(tmp_path / "e.npz", version="9.10")) is True               # numeric, not text, order
    (tmp_path / "f.npz").write_bytes(b"not a heat file")
    assert cur(str(tmp_path / "f.npz")) is False
    calls = []

    def fake_run(cmd, timeout):                    # every step fails: only the first command is looked at
        calls.append(cmd)
        return 1, "", "stopped by the test"
    monkeypatch.setattr(rig_batch, "run", fake_run)
    out = tmp_path / "out"
    out.mkdir()
    _stamped(out / "C1_heat.npz", version=None)
    row = rig_batch.one("tpl.glb", "static/C1.glb", str(out), "qa")
    assert "edon_fit_rig.py" in calls[0][2] and "--top4" not in calls[0]          # the heat is solved again
    assert (out / "C1_heat_pre_v98.npz").exists() and "no V9.8 stamp" in row["heat_resolved"]
    calls.clear()
    _stamped(out / "C2_heat.npz")
    row = rig_batch.one("tpl.glb", "static/C2.glb", str(out), "qa")
    assert row["heat"] == ["reused C2_heat.npz"] and "--top4" in calls[0]           # straight to the final build


def test_batch_gives_its_tools_absolute_paths(tmp_path, monkeypatch):
    """run() starts every tool in edon_studio/, so paths typed relative to the caller's folder (the kit runbook)
    must be made absolute first; before V9.8 they reached edon_fit_rig.py as typed and pointed into edon_studio/."""
    for d in ("static", "qa", "markers"):
        (tmp_path / d).mkdir()
    (tmp_path / "tpl.glb").write_bytes(b"glTF")
    (tmp_path / "static" / "C1.glb").write_bytes(b"glTF")
    (tmp_path / "markers" / "C1.json").write_text('{"heat_allow_missing": []}')
    calls = []

    def fake_run(cmd, timeout):                    # the fit fails: only the first command is looked at
        calls.append(cmd)
        return 1, "", "stopped by the test"
    monkeypatch.setattr(rig_batch, "run", fake_run)
    monkeypatch.chdir(tmp_path)
    assert rig_batch.main(["tpl.glb", "static", "out", "qa", "--jobs", "1", "--markers-dir", "markers"]) == 0
    tpl, static, pre = calls[0][3:6]
    mk = calls[0][calls[0].index("--markers") + 1]
    assert all(os.path.isabs(p) for p in (tpl, static, pre, mk))
    assert os.path.samefile(static, tmp_path / "static" / "C1.glb") and os.path.samefile(mk, tmp_path / "markers" / "C1.json")
    assert os.path.dirname(pre) == str(tmp_path / "out")
    assert "fit: stopped by the test" in json.load(open(tmp_path / "out" / "summary.json"))["C1"]["error"]


def test_batch_khronos_step_survives_a_machine_without_node(monkeypatch):
    def no_node(cmd, timeout):
        raise FileNotFoundError(cmd[0])
    monkeypatch.setattr(rig_batch, "run", no_node)
    assert rig_batch.khronos("x.glb") == "not run: node not found"
    monkeypatch.setattr(rig_batch, "run", lambda cmd, timeout: (0, "x.glb errors 0 warnings 0\n", ""))
    assert rig_batch.khronos("x.glb") == "x.glb errors 0 warnings 0"


def test_build_warns_about_old_heat_files_and_root_weight(tmp_path):
    glb, tpl, _ = ss.prepared()
    _, rep, _ = fr.build(glb, tpl, heat=_stamped(tmp_path / "old.npz", version=None), top4_mode="smooth")
    hf = rep["heat_file"]
    assert hf["version"] is None and hf["root_weight_vertices"] == 0 and "no V9.8 stamp" in hf["warnings"][0]
    _, P, _ = ss.humanoid_glb()
    crotch = (np.abs(P[:, 0]) < 0.12) & (P[:, 1] > 0.8) & (P[:, 1] < 1.05)
    raw, rep, _ = fr.build(glb, tpl, heat=_stamped(tmp_path / "root.npz", root_on=crotch), top4_mode="smooth")
    hf = rep["heat_file"]
    assert hf["version"] == "9.8" and hf["root_weight_vertices"] == int(crotch.sum()) > 50
    assert len(hf["warnings"]) == 1 and "floor root bone weight" in hf["warnings"][0]
    a = fa.audit(ss.add_clips(raw, clips={"HipTilt": ss.CLIPS["HipTilt"]}), clips=["HipTilt"], with_regions=False)
    assert a["skin"]["root_weight"]["vertices_over_0.01"] > 50
    assert any(f.startswith("skin: the root bone carries weight") for f in a["flags"])
    assert a["deform"]["per_clip"][0]["disagreement_p99"] > 0                        # the hips leave them behind


# ---------------------------------------------------------------- top4_smooth and the far fade
def _strip(n=13, rows=5):
    """Two flat grids side by side (x 0..0.5 and 0.5..1, y 0..0.2) whose shared column is duplicated: a UV seam."""
    P, F = [], []
    for x0 in (0.0, 0.5):
        xs, ys = x0 + np.linspace(0, 0.5, n), np.linspace(0, 0.2, rows)
        base = len(P)
        P += [(x, y, 0.0) for y in ys for x in xs]
        for j in range(rows - 1):
            for i in range(n - 1):
                a = base + j * n + i
                F += [(a, a + 1, a + n + 1), (a, a + n + 1, a + n)]
    return np.array(P), np.array(F)


def test_top4_smooth_invariants():
    P, F = _strip()
    x = P[:, 0]
    D = np.stack([np.exp(-((x - c) / 0.25) ** 2) for c in np.linspace(0, 1, 7)], 1)   # 5 to 7 bones overlap
    D /= D.sum(1, keepdims=True)
    J, W = fr.top4_smooth(D, P, F, H=1.0)
    assert J.shape == (len(P), 4) and np.allclose(W.sum(1), 1, atol=1e-5) and (W >= 0).all()
    inv, _ = ea.weld(P)
    seam = np.flatnonzero(np.bincount(inv)[inv] > 1)
    assert len(seam) == 10                                             # the duplicated column, both copies
    for v in seam:                                                     # UV-seam copies get one result
        twins = seam[inv[seam] == inv[v]]
        assert all(np.array_equal(_dense(J[[v]], W[[v]], 7), _dense(J[[u]], W[[u]], 7)) for u in twins)
    E = ea.edges_of(F)

    def max_step(J_, W_):
        Dd = _dense(J_, W_, 7)
        return float((0.5 * np.abs(Dd[E[:, 0]] - Dd[E[:, 1]]).sum(1)).max())
    assert max_step(J, W) < min(max_step(*fr.top4(D, "plain")), max_step(*fr.top4(D, "continuous")))
    D4 = np.zeros_like(D)                                              # four bones or fewer: nothing to cut,
    D4[:, :4] = D[:, :4] / D[:, :4].sum(1, keepdims=True)              # the same as plain (which only drops
    J4, W4 = fr.top4_smooth(D4, P, F, H=1.0)                           # weights under 1e-4)
    assert np.allclose(_dense(J4, W4, 7), _dense(*fr.top4(D4, "plain"), 7), atol=1e-6)
    assert np.abs(_dense(J4, W4, 7) - D4).max() < 1e-4


def test_far_fade_zero_is_the_old_hard_cut_and_fade_keeps_own_bones():
    glb, _, _ = ss.humanoid_glb()
    _, _, (P, _, G, tpl) = fr.build(glb, ss.fs.template_glb())
    H = float(np.ptp(P[:, 1]))
    nb = len(tpl.names)
    rng = np.random.default_rng(3)
    Dt = rng.random((len(P), nb))
    Dt /= Dt.sum(1, keepdims=True)
    dist = fr.bone_segment_distance(P, G, tpl)
    Dh = rng.random((len(P), nb)) ** 4                                 # V9.3, written out again
    far = (Dh > 0) & (dist > 0.2 * H)
    old = np.where(far, 0, Dh) + np.where(far, Dh, 0).sum(1)[:, None] * Dt
    new, n_far = fr.reject_far_influences(Dh.copy(), Dt, P, G, tpl, H)
    assert np.array_equal(new, old) and n_far == int(far.any(1).sum())
    near_b, far_b = dist.argmin(1), dist.argmax(1)                     # V9.8: one near and one far bone a vertex
    ok = (dist[np.arange(len(P)), near_b] < 0.15 * H) & (dist[np.arange(len(P)), far_b] > 0.25 * H)
    assert ok.mean() > 0.9                                             # (outside the fade band on both)
    P, Dt, near_b, far_b = P[ok], Dt[ok], near_b[ok], far_b[ok]
    rows = np.arange(len(P))
    only_far = rows % 7 == 0
    Dh = np.zeros((len(P), nb))
    Dh[rows, near_b] = np.where(only_far, 0.0, 0.6)
    Dh[rows, far_b] = np.where(only_far, 1.0, 0.4)
    faded, _ = fr.reject_far_influences(Dh.copy(), Dt, P, G, tpl, H, fade=0.05)
    want = np.zeros_like(Dh)
    want[rows, near_b] = 1.0                                           # the far bone's mass goes to the own bone
    want[only_far] = Dt[only_far]                                      # nothing of its own left: the template's
    assert np.allclose(faded, want)
    hard, _ = fr.reject_far_influences(Dh.copy(), Dt, P, G, tpl, H)
    keep = ~only_far
    assert np.allclose(hard[keep], 0.4 * Dt[keep] + 0.6 * np.eye(nb)[near_b[keep]])   # the old refill from Dt


def test_surface_graph_counts_each_edge_once_and_welded_graph_twice():
    P = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]], float)
    F = np.array([[0, 1, 2], [0, 2, 3]])
    A, inv, n = fr.surface_graph(P, F)                       # welded ids: inv maps the vertices to them
    assert n == 4 and np.isclose(A[inv[0], inv[2]], np.sqrt(2)) and np.isclose(A[inv[0], inv[1]], 1.0)
    Aw, inv_w, _ = fr._welded_graph(P, F)
    assert np.isclose(Aw[inv_w[0], inv_w[2]], 2 * np.sqrt(2))  # the shared edge twice (arm fade tuned on it)
    assert np.isclose(Aw[inv_w[0], inv_w[1]], 1.0)             # a border edge once


# ---------------------------------------------------------------- the audit's regions
def test_regions_split_left_right_and_back(v98):
    raw, a, _ = v98
    rig = ea.Rig(raw)
    topo = fa.topology(rig)
    m = fa.regions(rig, topo)["mask"]
    for part in ("shoulder", "upperarm", "elbow", "forearm"):
        left, right = int(m[f"{part}_l"].sum()), int(m[f"{part}_r"].sum())
        assert left > 50 and abs(left - right) <= 0.1 * max(left, right), part
    assert m["back"].sum() > 300 and not (m["back"] & (m["shoulder_l"] | m["shoulder_r"])).any()
    twin, perm = fa.mirror_map(rig, topo)
    assert (twin[m["shoulder_l"]] >= 0).mean() > 0.9 and (twin[m["back"]] >= 0).mean() > 0.9
    assert rig.joint_names[perm[rig.joint("upperarm_l")]] == "upperarm_r"
    assert set(a["regions"]["left_right"]) == {"shoulder", "upperarm", "elbow", "forearm"}


def test_audit_flags_a_one_sided_shoulder():
    raw, _ = ss.rig("smooth", asym=0.02, far_fade=fr.FAR_FADE)
    a = fa.audit(raw, clips=["ArmsRaise"])
    assert a["regions"]["worst"]["shoulder_l"]["mirror_weight_diff_p95"] > 0.09
    assert any("shoulder_l: left and right weights differ" in f for f in a["flags"])


def test_compare_ranks_region_rows(plain, v98):
    raw0, _ = plain
    raw1, _, _ = v98
    rep = fa.compare(raw0, raw1, names=("plain", "v98"), clips=["SpineTwist", "ArmsRaise"])
    rows = {r["metric"]: r for r in rep["ranked"]}
    assert rows["regions.worst.back.inverted"]["subject_worse_by"] == "inf"
    assert any(v.startswith("back: folds 23 vs 0") for v in rep["verdict"])


# ---------------------------------------------------------------- the repair of an existing rig
@pytest.fixture(scope="module")
def repaired(plain):
    raw, _ = plain
    rep, out = ff.fix(raw)
    return raw, rep, out


def test_repair_of_sofias_v93_build_passes_and_unfolds_the_back(repaired):
    raw, rep, out = repaired
    assert rep["result"] == "PASS" and out is not None and rep["recut"] == "smooth", rep.get("tries")
    assert all(rep["gates"].values())
    b, a = rep["before"]["regions"], rep["after"]["regions"]
    assert b["back"]["inverted"] > 0 and a["back"]["inverted"] == 0 and a["back"]["collapsed"] == 0
    assert a["back"]["crease_max_deg"] < 0.5 * b["back"]["crease_max_deg"]
    for g in ("upperarm_l", "upperarm_r"):
        assert a[g]["inverted"] == 0 < b[g]["inverted"] and a[g]["crease_max_deg"] < 0.5 * b[g]["crease_max_deg"]
    assert rep["posed_change"]["all"]["max"] <= ff.POSE_CHANGE_MAX
    assert rep["bytes_changed_outside_weights"] == 0 and rep["rest_shift_m"] <= 1e-6


def test_repair_keeps_hand_and_finger_weights_byte_for_byte(repaired):
    raw, rep, out = repaired
    r0, r1 = ea.Rig(raw), ea.Rig(out)
    topo = fa.topology(r0)
    _, prot = ff.protected_rows(r0, fa.dense_weights(r0)[topo["rep"]], topo["inv"])
    assert prot.sum() > 100 and rep["protected_vertices"] == int(prot.sum())
    assert np.array_equal(r1.J[prot], r0.J[prot]) and np.array_equal(r1.W[prot], r0.W[prot])


def test_repair_gate_counts_garment_poke_through(plain):
    raw, _ = plain
    shirt = gs.shirt(raw, offset=0.02, bones=("spine_01", "spine_02", "spine_03"), texture=False)
    _, merged = eg.fit(raw, shirt, name="Shirt", clips=["SpineTwist"])
    rig = ea.Rig(merged)
    gar = ff.garments(merged, rig)
    assert [g[0] for g in gar] == ["Shirt"] and len(gar[0][1]) > 100
    clips = [c for c in rig.clips if c.name in ("SpineTwist", "ArmsRaise")]
    pk = ff.garment_pokes(rig, gar, clips)
    assert set(pk) == {"Shirt"} and set(pk["Shirt"]["per_clip"]) == {"SpineTwist", "ArmsRaise"}
    rep, out = ff.fix(merged, clips=["SpineTwist", "ArmsRaise"])
    assert rep["garments"] == ["Shirt"] and "Shirt" in rep["garment_pokes_before"]
    before = rep["garment_pokes_before"]["Shirt"]["body_vertices_poking"]
    for t in rep["tries"]:
        after = t["garment_pokes"]["Shirt"]["body_vertices_poking"]
        assert t["gates"]["garments_not_worse"] == (after <= before)


# ---------------------------------------------------------------- Blender's bone heat (production path)
@pytest.mark.skipif(BLENDER is None, reason="Blender is not installed")
def test_blender_heat_reaims_bones_and_keeps_the_root_out(tmp_path):
    glb, _, _ = ss.humanoid_glb()
    (tmp_path / "s.glb").write_bytes(glb)
    (tmp_path / "t.glb").write_bytes(ss.fs.template_glb())
    fit = [sys.executable, "-I", str(ROOT / "edon_fit_rig.py"), str(tmp_path / "t.glb"), str(tmp_path / "s.glb"),
           str(tmp_path / "pre.glb"), "--smooth", "0"]
    r = subprocess.run(fit, capture_output=True, text=True, timeout=600, cwd=ROOT)
    assert r.returncode == 0, r.stderr[-800:]
    heat = [BLENDER, "-b", "--factory-startup", "--python", str(ROOT / "acceptance" / "blender_heat_weights.py"),
            "--", str(tmp_path / "pre.glb")]
    new = subprocess.run(heat + [str(tmp_path / "new.npz")], capture_output=True, text=True, timeout=1800)
    old = subprocess.run(heat + [str(tmp_path / "old.npz"), "--no-reaim", "--deform-root"], capture_output=True,
                         text=True, timeout=1800)
    assert "HEAT bones re-aimed 26 " in new.stdout and "thigh_l" in new.stdout, new.stdout[-1500:]
    assert "kept out of the solve: root" in new.stdout, new.stdout[-1500:]
    assert "re-aimed: off" in old.stdout and "kept out of the solve: off" in old.stdout, old.stdout[-1500:]
    zn, zo = np.load(tmp_path / "new.npz"), np.load(tmp_path / "old.npz")
    assert str(zn["heat_version"]) == "9.8" and bool(zn["reaim"]) and not bool(zn["deform_root"])
    assert not bool(zo["reaim"]) and bool(zo["deform_root"])
    assert rig_batch.heat_is_current(str(tmp_path / "new.npz")) and not rig_batch.heat_is_current(str(tmp_path / "old.npz"))
    names = [str(x) for x in zn["names"]]
    P = zn["positions"]
    back = (P[:, 1] > 1.25) & (P[:, 1] < 1.5) & (P[:, 2] < -0.05)        # the capsule figure's upper back
    th = [names.index(f"thigh_{s}") for s in "lr"]
    assert zo["weights"][back][:, th].sum(1).max() > 0.5                 # thighs aimed up the torso heat the back
    assert zn["weights"][back][:, th].sum(1).max() < 0.15
    root = names.index("root")
    assert (zo["weights"][:, root] > 0.01).sum() > 500 and (zn["weights"][:, root] > 0.01).sum() == 0
    assert (zn["weights"].sum(1) > 0).all()
