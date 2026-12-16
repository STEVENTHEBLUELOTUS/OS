"""V9.7 (item 3, the repair half): acceptance/fluidity_fix.py rebuilds the fade where plain top-4 drops a bone.

Synthetic chain rigs (tests/anim_synth.py) cut with plain top-4: where the drops are large (wide blends) the fix must
pass its own gates and bring the deformation toward the continuous cut; where it cannot improve every metric it must
refuse and write nothing. Only weight bytes may change, the rest pose must not move and UV-seam twins stay equal.
V9.8 changed the default re-cut (smooth) and the gates (folds, collapses and creases strict; spread percentiles
within 10%): the mild-drop case below documents the change; tests/test_shoulders_v98.py has the rest.
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "acceptance"))
import anim_synth as an  # noqa: E402
import fluidity_audit as fa  # noqa: E402
import fluidity_fix as ff  # noqa: E402

TOOL = ROOT / "acceptance" / "fluidity_fix.py"
NODE = shutil.which("node")
VALIDATOR = ROOT / "tools" / "node" / "validate.mjs"
HAVE_VALIDATOR = NODE is not None and (ROOT / "tools" / "node" / "node_modules" / "gltf-validator").exists()


@pytest.fixture(scope="module")
def fixed():
    raw = an.chain_glb(sigma_bones=1.5, top4="plain")
    rep, out = ff.fix(raw)
    return raw, rep, out


def test_large_plain_drops_are_smoothed(fixed):
    raw, rep, out = fixed
    assert rep["result"] == "PASS" and out is not None and all(rep["gates"].values())
    assert len(out) == len(raw) and rep["bytes_changed_outside_weights"] == 0
    assert rep["rest_shift_m"] <= 1e-6
    b, a = rep["before"], rep["after"]
    assert a["rank_boundary"]["median_jump"] < 0.6 * b["rank_boundary"]["median_jump"]
    assert a["deform"]["disagreement_p99_max"] < 0.8 * b["deform"]["disagreement_p99_max"]
    assert a["deform"]["crease_top1_share_mean"] < 0.8 * b["deform"]["crease_top1_share_mean"]
    after = fa.audit(out)                                       # the written file says the same
    assert after["deform"]["summary"]["disagreement_p99_max"] == a["deform"]["disagreement_p99_max"]
    assert after["skin"]["seam_mismatch"]["max"] < 1e-6         # UV-seam twins got the same weights
    assert after["flags"] == [] or not any("top-4 looks plain" in f for f in after["flags"])


def test_mild_drops_smooth_recut_passes_and_continuous_recut_refuses():
    """V9.7 refused this rig: its continuous re-cut sharpens the crease (10.2 -> 14.2 degrees). V9.8 cuts with
    top4_smooth by default, which improves the disagreement, crease share and sharpest crease with strain within
    the 10% spread tolerance; the continuous re-cut is still refused (a sharper crease is a hard gate)."""
    raw = an.chain_glb(sigma_bones=1.1, top4="plain")
    rep, out = ff.fix(raw)
    assert rep["result"] == "PASS" and out is not None and rep["recut"] == "smooth"
    b, a = rep["before"]["deform"], rep["after"]["deform"]
    assert a["disagreement_p99_max"] < b["disagreement_p99_max"] and a["crease_max_deg"] <= b["crease_max_deg"]
    rep, out = ff.fix(raw, recut="continuous")
    assert rep["result"] == "FAIL" and out is None
    assert all(t["result"] == "FAIL" and not t["gates"]["no_new_folds_or_creases"] for t in rep["tries"])


def test_nothing_to_fix_on_one_bone_per_vertex():
    rep, out = ff.fix(an.chain_glb(top4="rigid"))
    assert out is None and rep["result"].startswith("NOTHING TO FIX")


def test_cli_exit_codes(tmp_path):
    run = lambda *x: subprocess.run([sys.executable, "-I", str(TOOL), *map(str, x)], cwd=tmp_path,
                                    capture_output=True, text=True, timeout=300)
    (tmp_path / "plain.glb").write_bytes(an.chain_glb(sigma_bones=1.5, top4="plain"))
    p = run(tmp_path / "plain.glb", tmp_path / "out.glb", "--json", tmp_path / "r.json")
    assert p.returncode == 0, p.stdout + p.stderr
    assert (tmp_path / "out.glb").exists() and json.loads((tmp_path / "r.json").read_text())["result"] == "PASS"
    (tmp_path / "mild.glb").write_bytes(an.chain_glb(sigma_bones=1.1, top4="plain"))
    p = run(tmp_path / "mild.glb", tmp_path / "mild_out.glb", "--recut", "continuous")
    assert p.returncode == 3 and not (tmp_path / "mild_out.glb").exists() and "nothing written" in p.stdout
    (tmp_path / "rigid.glb").write_bytes(an.chain_glb(top4="rigid"))
    assert run(tmp_path / "rigid.glb", tmp_path / "r_out.glb").returncode == 4
    assert run(tmp_path / "plain.glb").returncode == 2


@pytest.mark.skipif(not HAVE_VALIDATOR, reason="gltf-validator not installed (cd tools/node && npm install)")
def test_fixed_rig_passes_khronos(fixed, tmp_path):
    _, _, out = fixed
    f = tmp_path / "fixed.glb"
    f.write_bytes(out)
    p = subprocess.run([NODE, str(VALIDATOR), str(f)], capture_output=True, text=True, timeout=120)
    assert "errors 0" in p.stdout, p.stdout + p.stderr
