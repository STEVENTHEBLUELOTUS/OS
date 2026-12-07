"""Tests for edon_studio_runner.py (v9.1.1). Each draft-runner bug has a test that fails on it."""
import io
import json
import struct
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import edon_studio_runner as runner  # noqa: E402
from test_edon_studio_v91 import TET_T, TET_V, make_3mf, device_dir  # noqa: E402,F401
import edon_mesh_convert as conv  # noqa: E402


def draft_inspect_glb(data: bytes) -> int:
    """The header logic of the runner draft pasted on 2026-12-07, kept to prove the bug."""
    version, length, chunk_len, chunk_type = struct.unpack("<4I", data[:16])
    if chunk_type == 0x4E4F534A:
        return -1  # never reached on a valid GLB
    return 0


def test_draft_glb_header_bug_reproduced_and_runner_measures_real_counts(tmp_path):
    glb = conv.convert_3mf(make_3mf([(TET_V, TET_T)]), "tet")["glb"]
    assert draft_inspect_glb(glb) == 0          # the draft reported 0 triangles
    (tmp_path / "tet.glb").write_bytes(glb)
    rep = runner.audit([str(tmp_path)])
    m = rep["models"][0]
    assert m["format"] == "GLB" and m["triangles"] == 4 and m["vertices"] == 4
    assert rep["budget"]["certified"] is True


def test_audit_unwraps_bundles_and_does_not_certify_unmeasured_fbx(device_dir):
    rep = runner.audit([str(device_dir)])
    by_path = {(m.get("nested_path") or m["first_seen_path"]): m for m in rep["models"]}
    fbx = by_path["bundle/Character.fbx"]                            # unwrapped from the Meshy bundle
    assert fbx["format"] == "FBX" and fbx["triangles"] is None       # header-only stub: unmeasured, never 0
    assert by_path["statue.3mf"]["triangles"] == 4                   # 3MF measured by parsing
    b = rep["budget"]
    assert b["unmeasured_assets"] == 1 and b["certified"] is False   # draft said within_budget=True
    assert b["measured_total"] == 4 + 4                              # identical prop.glb copies count once
    assert b["duplicate_files"] == 1
    assert any("broken.zip" in e["path"] for e in rep["scan_errors"])


def test_empty_scan_is_not_certified(tmp_path):
    rep = runner.audit([str(tmp_path)])
    assert rep["model_entries_seen"] == 0 and rep["budget"]["certified"] is False


def test_audit_budget_over_ceiling_exits_3(tmp_path):
    (tmp_path / "tet.glb").write_bytes(conv.convert_3mf(make_3mf([(TET_V, TET_T)]), "tet")["glb"])
    out = tmp_path / "r.json"
    assert runner.main(["audit", "--scan", str(tmp_path), "--out", str(out), "--budget", "3"]) == 3
    rep = json.loads(out.read_text())
    assert rep["budget"]["over_ceiling"] is True and rep["budget"]["certified"] is False
    assert out.with_suffix(".md").read_text().startswith("# Edon audit")


def test_convert_writes_three_formats_at_target_height(tmp_path):
    src = tmp_path / "statue.3mf"
    src.write_bytes(make_3mf([(TET_V, TET_T)]))
    assert runner.main(["convert", str(src), "--out", str(tmp_path / "o"), "--target-height", "1.75"]) == 0
    d = tmp_path / "o" / "statue"
    rep = json.loads((d / "report.json").read_text())
    assert rep["triangles"] == 4 and abs(rep["size_m"][1] - 1.75) < 1e-5
    assert (d / "statue.glb").read_bytes()[:4] == b"glTF" and "Connections:" in (d / "statue.fbx").read_text()


def test_convert_bad_file_fails_cleanly(tmp_path):
    bad = tmp_path / "bad.3mf"
    bad.write_bytes(b"not a zip")
    assert runner.main(["convert", str(bad), "--out", str(tmp_path)]) == 1


def test_package_uses_real_packager_options_and_writes_manifest(device_dir, tmp_path):
    out = tmp_path / "build"
    assert runner.main(["package", "--scan", str(device_dir), "--out", str(out), "--timestamp", "T9"]) == 0
    rel = json.loads((out / "RELEASE.json").read_text())
    zp = out / rel["zip"]
    assert zp.name == "Edon_3D_Labs_Studio_Pack_T9.zip" and runner.sha256_file(zp) == rel["zip_sha256"]
    man = json.loads((out / "Edon_3D_Labs_Studio_Workspace" / "MANIFEST.json").read_text())
    paths = {e["rel_path"] for e in man}
    assert "Studio_Configs/studio_manifest.json" in paths and "HUD/index.html" in paths
    assert all(len(e["sha256"]) == 64 for e in man)
    assert rel["budget"]["certified"] is False


def test_parse_junit_counts():
    xml = ('<testsuites><testsuite tests="3" failures="1" errors="0" skipped="1" time="0.5">'
           '<testcase classname="a" name="x"/><testcase classname="a" name="y"><failure/></testcase>'
           '<testcase classname="a" name="z"><skipped/></testcase></testsuite></testsuites>')
    p = Path(__file__).with_name("_tmp_junit.xml")
    try:
        p.write_text(xml)
        r = runner.parse_junit(p)
    finally:
        p.unlink()
    assert r["totals"]["passed"] == 1 and r["totals"]["failures"] == 1 and r["totals"]["skipped"] == 1
    assert [c["status"] for c in r["cases"]] == ["passed", "failed", "skipped"]


def test_shell_wrapper_forwards_arguments():
    out = subprocess.run([str(ROOT / "run_edon.sh"), "--version"], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0 and "9.1.2" in out.stdout
