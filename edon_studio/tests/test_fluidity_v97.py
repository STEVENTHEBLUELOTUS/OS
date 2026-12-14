"""V9.7 (Sigma 12-14, item 3): the animation fluidity audit, acceptance/fluidity_audit.py on edon_anim.py.

Every defect is injected into a synthetic rig with known numbers (tests/anim_synth.py): a 1.2 m tube on six bones,
looping 2 s "Wave" clip at 30 keys per second. The checks: the sampler follows the glTF rules (rest = bind, keys
reproduced, shortest-path slerp, STEP, CUBICSPLINE), each defect moves its own metric and raises its flag, the clean
rig raises none, plain top-4 is told from continuous by the jump-vs-slope test, compare finds that two rigs with the
same curves differ only in the skin, and the command line writes JSON with the documented exit codes.
"""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "acceptance"))
import anim_synth as an  # noqa: E402
import edon_anim as ea  # noqa: E402
import fluidity_audit as fa  # noqa: E402

TOOL = ROOT / "acceptance" / "fluidity_audit.py"


@pytest.fixture(scope="module")
def clean():
    raw = an.chain_glb()
    return raw, fa.audit(raw)


def _deformed(raw, times):
    rig = ea.Rig(raw)
    _, Mj = rig.pose(rig.clips[0], times)
    return rig.deform(rig.blend(Mj), rig.P)


# ---------------------------------------------------------------- sampler (glTF rules)
def test_rest_pose_is_bind_and_keys_are_reproduced():
    raw = an.chain_glb()
    rig = ea.Rig(raw)
    X = rig.deform(rig.blend(rig.skin_mats(rig.world(rig.t0[None], rig.q0[None], rig.s0[None]))), rig.P)[0]
    assert np.abs(X - rig.P).max() < 1e-5
    ch = rig.clips[0].channels[0]
    assert np.abs(ea.sample(ch, ch.times) - ch.keys).max() < 1e-6
    t = np.array([0.0, 2.0])                                     # the loop closes exactly
    a = _deformed(raw, t)
    assert np.abs(a[0] - a[1]).max() < 1e-5


def test_sign_flipped_keys_move_the_same_and_step_holds():
    t = np.linspace(0, 2, 41) + 0.013
    base = _deformed(an.chain_glb(), t)
    assert np.abs(_deformed(an.chain_glb(flips=True), t) - base).max() < 1e-5    # slerp takes the short way
    cub = np.abs(_deformed(an.chain_glb(interp="CUBICSPLINE"), t) - base).max()
    step = np.abs(_deformed(an.chain_glb(interp="STEP"), t) - base).max()
    assert 1e-5 < cub < 0.005 < step                              # Hermite near LINEAR; STEP holds the last key
    rig = ea.Rig(an.chain_glb(interp="STEP"))
    ch = rig.clips[0].channels[0]
    mid = (ch.times[3] + ch.times[4]) / 2
    assert np.allclose(ea.sample(ch, np.array([mid]))[0], ch.keys[3])


# ---------------------------------------------------------------- the clean rig
def test_clean_rig_has_no_flags(clean):
    raw, r = clean
    assert r["flags"] == []
    c, d, s = r["curves"]["summary"], r["deform"]["summary"], r["skin"]
    assert c["quat_sign_flips"] == 0 and c["stepped_channels"] == 0 and c["key_rate_min_hz"] == 30.0
    assert c["stretch_max"] < 1e-4 and c["loop_pose_gap_max_deg"] < 0.01
    assert d["inverted_triangles_max"] == 0 and s["seam_mismatch"]["max"] < 1e-6
    assert r["welded_vertices"] < r["vertices"]                    # the UV-seam column is welded
    assert s["rank_boundary"]["inferred_top4"] == "continuous-like"
    assert fa.audit(raw) == r                                     # deterministic


# ---------------------------------------------------------------- each defect moves its metric
@pytest.mark.parametrize("opts,path,check,flag", [
    (dict(flips=True), "curves.summary.quat_sign_flips", lambda v: v >= 100, "sign flips"),
    (dict(interp="STEP"), "curves.summary.stepped_channels", lambda v: v == 5, "STEP"),
    (dict(rate=4), "curves.summary.key_rate_min_hz", lambda v: v == 4.0, "keys per second"),
    (dict(stretch=0.10), "curves.summary.stretch_max", lambda v: abs(v - 0.10) < 0.005, "change length"),
    (dict(seam_mismatch=0.08), "skin.seam_mismatch.vertices_over_0.01", lambda v: v >= 20, "UV-seam"),
    (dict(pop_deg=8.0), "curves.summary.loop_pose_gap_max_deg", lambda v: abs(v - 8.0) < 0.5, "pop if they loop"),
    (dict(jitter_deg=3.0), "curves.summary.kink_p95_dps_median", lambda v: v > 100, "noisy or under-sampled"),
])
def test_each_defect_is_measured(opts, path, check, flag):
    r = fa.audit(an.chain_glb(**opts))
    assert check(fa._get(r, path)), (path, fa._get(r, path))
    if flag:
        assert any(flag in f for f in r["flags"]), r["flags"]


def test_kinks_and_path_smoothness(clean):
    _, r = clean
    base_kink, base_ldlj = r["curves"]["summary"]["kink_p95_dps_median"], r["curves"]["summary"]["ldlj_mean"]
    for opts in (dict(rate=4), dict(jitter_deg=3.0)):
        s = fa.audit(an.chain_glb(**opts))["curves"]["summary"]
        assert s["kink_p95_dps_median"] > 5 * base_kink and s["ldlj_mean"] < base_ldlj - 2, (opts, s)
    s = fa.audit(an.chain_glb(interp="STEP"))["curves"]["summary"]
    assert s["ldlj_mean"] < base_ldlj - 2


def test_pose_hold_clip_is_reported_not_scored():
    r = fa.audit(an.chain_glb(extra_clip=an.hold_clip))
    hold = [c for c in r["curves"]["per_clip"] if c["name"] == "Hold"][0]
    assert hold["pose_hold"] is True and r["curves"]["summary"]["pose_holds"] == 1


# ---------------------------------------------------------------- skin: top-4 and hinges
@pytest.mark.parametrize("rings,sigma", [(49, 1.5), (97, 1.1), (25, 2.0)])
def test_plain_top4_is_told_from_continuous(rings, sigma):
    c = fa.audit(an.chain_glb(rings=rings, sigma_bones=sigma))
    p = fa.audit(an.chain_glb(rings=rings, sigma_bones=sigma, top4="plain"))
    assert c["skin"]["rank_boundary"]["inferred_top4"] == "continuous-like"
    assert p["skin"]["rank_boundary"]["inferred_top4"] == "plain-like"
    assert any("top-4 looks plain" in f for f in p["flags"])
    assert p["skin"]["rank_boundary"]["median_jump"] > 2 * c["skin"]["rank_boundary"]["median_jump"]
    # the same curves bend the plain mesh less evenly
    assert p["deform"]["summary"]["disagreement_p99_max"] > c["deform"]["summary"]["disagreement_p99_max"]


def test_coarse_plain_is_not_called_plain():
    """13 rings: a plain drop is no larger than one edge of slope. The test must not claim plain there."""
    p = fa.audit(an.chain_glb(rings=13, top4="plain"))
    assert p["skin"]["rank_boundary"]["inferred_top4"] != "plain-like"


def test_rigid_hinges_fold_and_crease(clean):
    _, c = clean
    r = fa.audit(an.chain_glb(top4="rigid"))
    widths = [h["width_frac"] for h in r["skin"]["hinges"].values() if h["width_frac"] is not None]
    assert widths and max(widths) < 0.006
    assert any("hard hinge" in f for f in r["flags"])
    d, dc = r["deform"]["summary"], c["deform"]["summary"]
    assert d["inverted_triangles_max"] > 0 and d["crease_max_deg"] > 5 * dc["crease_max_deg"]
    assert d["crease_top1_share_mean"] > 3 * dc["crease_top1_share_mean"]


# ---------------------------------------------------------------- compare
def test_compare_same_curves_points_at_the_skin():
    plain, cont = an.chain_glb(sigma_bones=1.5, top4="plain"), an.chain_glb(sigma_bones=1.5)
    rep = fa.compare(plain, cont, names=("Sofia", "Elder"))
    assert all(c["rot_max_deg"] < 0.05 for c in rep["same_curves"])
    assert "skin and the mesh" in rep["verdict"][0]
    top = rep["ranked"][0]
    assert top["metric"].startswith(("skin.", "deform.")) and (top["subject_worse_by"] == "inf"
                                                               or top["subject_worse_by"] > 1.1)
    assert any("Sofia worse" in v for v in rep["verdict"])
    assert any("top-4 from the weights: Sofia plain-like, Elder continuous-like" in v for v in rep["verdict"])
    back = fa.compare(cont, plain)
    row = {r["metric"]: r for r in back["ranked"]}["skin.rank_boundary.median_jump"]
    assert row["subject_worse_by"] < 1


def test_compare_different_curves_is_said():
    rep = fa.compare(an.chain_glb(jitter_deg=3.0), an.chain_glb())
    assert rep["same_curves"][0]["rot_max_deg"] > 1.0
    assert "0 of 1 clips" in rep["verdict"][0]


# ---------------------------------------------------------------- a fitted rig (edon_fit_rig.build)
def test_fitted_rig_runs_end_to_end():
    import edon_fit_rig as fr
    import fitrig_synth as fs
    glb, _, _, _ = fs.character_glb()
    tpl = fs.template_glb()
    reps = [fa.audit(fr.build(glb, tpl, smooth=2, top4_mode=m, rigid_hands_below=0)[0]) for m in ("continuous", "plain")]
    n_tpl = len(ea.Rig(tpl).joints)
    for r in reps:
        assert r["joints"] == n_tpl and r["clips_audited"] == 2
        assert r["deform"]["summary"]["inverted_triangles_max"] == 0
        assert r["skin"]["rank_boundary"]["inferred_top4"].startswith("undetermined")
    # no vertex blends more than four bones here, so both modes give the same weights and the same numbers
    assert reps[0]["skin"] == reps[1]["skin"] and reps[0]["deform"] == reps[1]["deform"]


# ---------------------------------------------------------------- command line
def test_cli_writes_json_and_exit_codes(tmp_path):
    a, b = tmp_path / "plain.glb", tmp_path / "cont.glb"
    a.write_bytes(an.chain_glb(sigma_bones=1.5, top4="plain"))
    b.write_bytes(an.chain_glb(sigma_bones=1.5))
    run = lambda *x: subprocess.run([sys.executable, "-I", str(TOOL), *map(str, x)], cwd=tmp_path,
                                    capture_output=True, text=True, timeout=300)
    p = run("audit", a, "--json", tmp_path / "a.json")
    assert p.returncode == 0, p.stderr
    assert "top-4 plain-like" in p.stdout
    assert json.loads((tmp_path / "a.json").read_text())["skin"]["rank_boundary"]["inferred_top4"] == "plain-like"
    p = run("compare", a, b, "--names", "Sofia,Elder", "--json", tmp_path / "c.json")
    assert p.returncode == 0, p.stderr
    assert "FLUIDITY COMPARE Sofia" in p.stdout
    assert json.loads((tmp_path / "c.json").read_text())["names"] == ["Sofia", "Elder"]
    (tmp_path / "bad.glb").write_bytes(b"not a glb")
    assert run("audit", tmp_path / "bad.glb").returncode == 3
    assert run("audit").returncode == 2
