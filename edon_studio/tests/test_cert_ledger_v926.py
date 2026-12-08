"""V9.2.6 certification ledger: Tier 1 per clip, keyed by file SHA-256 + clip name."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "acceptance"))
import cert_ledger as cl  # noqa: E402
import edon_gltf_fix as gf  # noqa: E402


def _glb(path, clips):
    g = {"asset": {"version": "2.0"}, "buffers": [{"byteLength": 4}], "animations": [{"name": c} for c in clips]}
    path.write_bytes(gf.write_glb(g, b"\x00" * 4))
    return path


def _setup(tmp, clips, screen, khronos="errors 0 warnings 0", actions_ok=True, labs=None, rt=None, multipart=False):
    glb = _glb(tmp / "char.glb", clips)
    sha = cl.sha256(glb)
    acc = {"files": [{"path": str(glb), "sha256": sha, "imported": True, "error": None,
                      "actions": [{"name": c + "_Armature", "nan_vertices": 0 if actions_ok else 3, "error": None} for c in clips]}]}
    (tmp / "acc.json").write_text(json.dumps(acc))
    (tmp / "k.txt").write_text(khronos)
    if multipart:
        scr = {"clips": {c: {"status": s, "flags": [] if s == "SCREEN_PASS" else ["edge_stretch_p99_above_2x"]} for c, s in screen.items()}}
    else:
        scr = {"clips": [{"name": c, "status": s, "flags": None} for c, s in screen.items()]}
    (tmp / "scr.json").write_text(json.dumps(scr))
    f = {"label": "C", "glb": str(glb), "acceptance": str(tmp / "acc.json"), "khronos": str(tmp / "k.txt"),
         "screen": str(tmp / "scr.json")}
    if labs:
        f["labs"] = {}
        for c, ok in labs.items():
            p = tmp / f"lab_{c}.json"
            p.write_text(json.dumps({"all_gates_pass": ok, "gates": {"S2_hold": {"pass": ok}}}))
            f["labs"][c] = str(p)
        rows = [{"file": "char.glb", "clip": c + "_Armature", "passed": rt.get(c, True), "max_vertex_error_m": 1e-6}
                for c in labs]
        (tmp / "rt.json").write_text(json.dumps({"rows": rows}))
        f["roundtrip"] = str(tmp / "rt.json")
    return {"target": 4000, "files": [f]}


def test_tier1_needs_screen_pass_acceptance_and_khronos(tmp_path):
    led = cl.build(_setup(tmp_path, ["Walk", "Run"], {"Walk": "SCREEN_PASS", "Run": "FLAGGED"}))
    t = {r["clip"]: r for r in led["rows"]}
    assert t["Walk"]["tier1"] and not t["Run"]["tier1"]
    assert "deformation screen FLAGGED" in t["Run"]["tier1_reasons"][0]
    assert led["tier1"] == 1 and led["tier1_progress_pct"] == 0.03


def test_khronos_errors_or_failed_acceptance_block_every_clip(tmp_path):
    led = cl.build(_setup(tmp_path, ["Walk"], {"Walk": "SCREEN_PASS"}, khronos="errors 2 warnings 0"))
    assert not led["rows"][0]["tier1"] and "Khronos errors 2" in led["rows"][0]["tier1_reasons"]
    led = cl.build(_setup(tmp_path, ["Walk"], {"Walk": "SCREEN_PASS"}, actions_ok=False))
    assert not led["rows"][0]["tier1"]


def test_lab_clips_need_lab_gates_and_round_trip(tmp_path):
    cfg = _setup(tmp_path, ["Sport_Kick", "Sport_Swing", "Sport_Pitch"],
                 {"Sport_Kick": "SCREEN_PASS", "Sport_Swing": "SCREEN_PASS", "Sport_Pitch": "SCREEN_PASS"},
                 labs={"Sport_Kick": True, "Sport_Swing": False, "Sport_Pitch": True}, rt={"Sport_Pitch": False})
    t = {r["clip"]: r for r in cl.build(cfg)["rows"]}
    assert t["Sport_Kick"]["tier1"]
    assert not t["Sport_Swing"]["tier1"] and "lab gates failed: S2_hold" in t["Sport_Swing"]["tier1_reasons"]
    assert not t["Sport_Pitch"]["tier1"] and t["Sport_Pitch"]["tier1_reasons"][0].startswith("round trip failed")


def test_prefix_clip_names_match_their_own_round_trip(tmp_path):
    cfg = _setup(tmp_path, ["Catch", "Catch_1"], {"Catch": "SCREEN_PASS", "Catch_1": "SCREEN_PASS"},
                 labs={"Catch": True, "Catch_1": True}, rt={"Catch_1": False})
    t = {r["clip"]: r for r in cl.build(cfg)["rows"]}
    assert t["Catch"]["tier1"] and not t["Catch_1"]["tier1"]


def test_same_file_listed_twice_is_counted_once_and_multipart_screen_parses(tmp_path):
    cfg = _setup(tmp_path, ["Walk"], {"Walk": "SCREEN_PASS"}, multipart=True)
    cfg["files"].append(dict(cfg["files"][0]))
    led = cl.build(cfg)
    assert led["clips_listed"] == 1 and led["tier1"] == 1


def test_round_trip_required_for_listed_clips_without_a_lab(tmp_path):
    cfg = _setup(tmp_path, ["Kick", "Mixamo_Jump", "Walk"], {"Kick": "SCREEN_PASS", "Mixamo_Jump": "SCREEN_PASS", "Walk": "SCREEN_PASS"},
                 labs={"Kick": True}, rt={})
    cfg["files"][0]["roundtrip_clips"] = ["Mixamo_Jump"]
    t = {r["clip"]: r for r in cl.build(cfg)["rows"]}
    assert t["Kick"]["tier1"] and t["Walk"]["tier1"]
    assert not t["Mixamo_Jump"]["tier1"] and "round trip missing" in t["Mixamo_Jump"]["tier1_reasons"]
