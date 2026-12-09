"""V9.4 (Sigma's request): the template's static aim holds (Pistol_Aim_Down/Neutral/Up: every channel constant)
were flagged "no motion" on every rig. They are screened as intentional pose holds through a reviewed allowlist
(acceptance/pose_holds.json), only after the screen confirms every channel is constant in the file being
screened. Nothing synthesizes motion; a listed clip that moves is not treated as a hold, and the auditor's own
stretch/compression checks and "expected static pose moves" flag still apply to holds."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "acceptance"))
sys.path.insert(0, str(ROOT / "tests"))

import fitrig_synth as fs  # noqa: E402
import screen_multipart as sm  # noqa: E402


def test_only_listed_clips_that_never_move_are_pose_holds():
    data = fs.template_glb()                       # "TPose": every channel constant; "Wave": the arm rises
    assert sm.pose_holds(data, {"TPose", "Wave", "NotInFile"}) == ["TPose"]
    assert sm.pose_holds(data, set()) == []


def test_reviewed_allowlist_lists_the_template_holds_with_evidence():
    allow = json.loads((ROOT / "acceptance" / "pose_holds.json").read_text())
    assert set(allow["clips"]) == {"A_TPose", "Pistol_Aim_Down", "Pistol_Aim_Neutral", "Pistol_Aim_Up"}
    assert all(v["varying_channels_in_template"] == 0 for v in allow["clips"].values())
    assert allow["template_sha256"] and allow["reviewed_by"]


def _fake_qa(tmp_path):
    (tmp_path / "edon_v92_qa.py").write_text(
        "import json, os\n"
        "def audit(blob, samples=9, max_vertices=30000, static_names=('A_TPose',), sample_fps=None,"
        " max_samples=1201, reference_joint_name=None):\n"
        "    open(os.environ['FAKE_QA_LOG'], 'w').write(json.dumps(sorted(static_names)))\n"
        "    return {'clips': [{'name': n, 'status': 'SCREEN_PASS', 'flags': []} for n in ('TPose', 'Wave')]}\n")
    return tmp_path


def test_screen_passes_only_verified_holds_to_the_auditor(tmp_path, monkeypatch):
    (tmp_path / "qa").mkdir()
    qa = _fake_qa(tmp_path / "qa")
    glb = tmp_path / "c.glb"
    glb.write_bytes(fs.template_glb())
    allow = tmp_path / "holds.json"
    allow.write_text(json.dumps({"clips": {"TPose": {}, "Wave": {}}}))
    log = tmp_path / "static.json"
    monkeypatch.setenv("FAKE_QA_LOG", str(log))
    out = tmp_path / "screen.json"
    assert sm.main([str(qa), str(glb), str(out), "--pose-holds", str(allow)]) == 0
    assert json.loads(log.read_text()) == ["A_TPose", "TPose"]          # Wave moves: not a hold
    rep = json.loads(out.read_text())
    assert rep["pose_holds"]["verified_constant"] == ["TPose"]
    assert rep["pose_holds"]["listed_but_moving"] == ["Wave"]
    assert sm.main([str(qa), str(glb), str(out), "--no-pose-holds"]) == 0
    assert json.loads(log.read_text()) == ["A_TPose"]                    # the auditor's own default
