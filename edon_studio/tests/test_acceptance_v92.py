"""Offline tests for the acceptance tools. They check the parsers and the pass/fail rules, not a
device. The framestats text below is a hand-written sample of the documented header layout; real
device evidence comes only from running acceptance/android_frametime.py on a connected device."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "acceptance"))

import android_frametime as aft  # noqa: E402
import validate_candidates as vc  # noqa: E402

FRAMESTATS = """Stats since: 1000
Total frames rendered: 4
---PROFILEDATA---
Flags,IntendedVsync,Vsync,OldestInputEvent,NewestInputEvent,FrameCompleted,
0,1000000000,1000000000,0,0,1010000000,
0,1016700000,1016700000,0,0,1030000000,
1,1033400000,1033400000,0,0,1050000000,
0,1050100000,1050100000,0,0,1050100000,
---PROFILEDATA---
"""


def test_framestats_reads_columns_by_header_and_drops_flagged_rows():
    frames = aft.parse_framestats(FRAMESTATS)
    # Flags=1 row is dropped; the zero-duration row (done == vs) is dropped too
    assert [round(f["frame_ms"], 3) for f in frames] == [10.0, 13.3]


def test_framestats_without_profile_block_is_empty():
    assert aft.parse_framestats("Total frames rendered: 0\n") == []


def test_summary_percentiles_and_jank_threshold():
    frames = [{"frame_ms": v} for v in [10.0, 12.0, 16.0, 20.0]]
    s = aft.summarize(frames, 16.7)
    assert s["frames"] == 4
    assert s["janky_frames"] == 1
    assert s["max_ms"] == 20.0
    assert s["p50_ms"] == 14.0


def test_summary_of_no_frames_is_none_not_zero():
    s = aft.summarize([], 16.7)
    assert s["frames"] == 0 and s["p50_ms"] is None and s["janky_percent"] is None


def test_meminfo_total_pss_parses_both_layouts():
    assert aft.parse_meminfo_total_pss_kb(" TOTAL PSS:   123456  TOTAL RSS: 1") == 123456
    assert aft.parse_meminfo_total_pss_kb("TOTAL: 98765") == 98765
    assert aft.parse_meminfo_total_pss_kb("no memory data") is None


def test_gltf_validator_summary_line_is_parsed():
    line = "candidate.glb errors 1 warnings 2"
    m = vc.GLTF_RE.search(line)
    assert m and m.group("e") == "1" and m.group("w") == "2"


def test_gltf_with_errors_cannot_pass(monkeypatch, tmp_path):
    class Done:
        returncode = 0
        stdout = "x.glb errors 1 warnings 0\n  E EMPTY_ENTITY /nodes/0/children Entity cannot be empty.\n"
        stderr = ""

    monkeypatch.setattr(vc, "_run", lambda cmd: Done())
    rec = vc.check_gltf(str(tmp_path / "x.glb"))
    assert rec["errors"] == 1 and rec["passed"] is False


def test_gltf_with_warnings_cannot_pass(monkeypatch, tmp_path):
    class Done:
        returncode = 0
        stdout = "x.glb errors 0 warnings 2\n"
        stderr = ""

    monkeypatch.setattr(vc, "_run", lambda cmd: Done())
    assert vc.check_gltf(str(tmp_path / "x.glb"))["passed"] is False


def test_unknown_extension_fails_rather_than_passes(tmp_path):
    f = tmp_path / "x.3mf"
    f.write_bytes(b"x")
    assert vc.main([str(tmp_path / "r.json"), str(f)]) == 1


def test_blender_policy_rejects_nonfinite_and_empty_actions():
    from acceptance_policy import blender_record_passed
    rec={"imported":True,"armatures":1,"joints":65,"vertices":11047,"actions":[{"frames_sampled":9,"nan_vertices":0,"max_displacement_m":0.4}]}
    assert blender_record_passed(rec,9)
    rec["actions"][0]["nan_vertices"]=1
    assert not blender_record_passed(rec,9)
    rec["actions"][0]["nan_vertices"]=0
    rec["actions"][0]["max_displacement_m"]=float("inf")
    assert not blender_record_passed(rec,9)
    rec["actions"]=[]
    assert not blender_record_passed(rec,9)

def test_blender_policy_rejects_incomplete_sample_count():
    from acceptance_policy import blender_record_passed
    rec={"imported":True,"armatures":1,"joints":65,"vertices":10,"actions":[{"frames_sampled":8,"nan_vertices":0,"max_displacement_m":0.1}]}
    assert not blender_record_passed(rec,9)

def test_missing_fbx_result_fails(monkeypatch):
    class Done:
        returncode=0
        stdout='{}'
        stderr=''
    monkeypatch.setattr(vc, '_run', lambda cmd: Done())
    assert not vc.check_fbx('missing.fbx')['passed']

def test_short_framestats_rows_do_not_crash():
    assert aft.parse_framestats('---PROFILEDATA---\nIntendedVsync,FrameCompleted,Flags\n100,200\n---PROFILEDATA---')==[]
