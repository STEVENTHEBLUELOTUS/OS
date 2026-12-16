"""V9.7 (Sigma 12-14, item 1): ship a tool with every module it imports.

white_tris.py from the V9.6 council zip stopped on Sigma's machine with "No module named 'edon_textures'":
edon_textures, edon_fit_rig and edon_gltf_fix predate V9.6, so the zip (new and changed files only) did not carry
them, and finger_donor.py stops the same way on edon_fit_rig. These tests rebuild that failure, then check that
edon_kit finds the closure, packs it, and that the packed tools start and run in an empty directory with python3 -I.
"""
import json
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import edon_kit as kit  # noqa: E402
import tex_synth as ts  # noqa: E402

WT = ROOT / "acceptance" / "white_tris.py"
FD = ROOT / "acceptance" / "finger_donor.py"


def run(args, cwd):
    return subprocess.run([sys.executable, "-I", *map(str, args)], cwd=cwd, capture_output=True, text=True,
                          timeout=300)


def test_v96_zip_layout_without_the_old_modules_fails_like_sigma(tmp_path):
    """The V9.6 zip held white_tris.py and edon_uv_cover.py, not the three older modules."""
    (tmp_path / "edon_studio" / "acceptance").mkdir(parents=True)
    shutil.copy(WT, tmp_path / "edon_studio" / "acceptance")
    shutil.copy(ROOT / "edon_uv_cover.py", tmp_path / "edon_studio")
    glb = tmp_path / "t.glb"
    glb.write_bytes(ts.textured_glb(ts.png_red_island()))
    r = run([tmp_path / "edon_studio/acceptance/white_tris.py", glb], tmp_path)
    assert r.returncode != 0 and "No module named 'edon_textures'" in r.stderr


def test_closure_finds_the_three_missing_modules():
    c = kit.closure([WT])
    for f in ("edon_studio/acceptance/white_tris.py", "edon_studio/edon_textures.py", "edon_studio/edon_fit_rig.py",
              "edon_studio/edon_gltf_fix.py", "edon_studio/edon_uv_cover.py"):
        assert f in c["files"], (f, c["files"])
    assert c["external"]["numpy"] == "top" and c["external"]["scipy"] == "lazy" and c["external"]["PIL"] == "lazy"
    assert c["ambiguous"] == {} and c["missing"] == {}


def test_closure_of_finger_donor_has_fit_rig_and_gltf_fix():
    files = kit.closure([FD])["files"]
    assert "edon_studio/edon_fit_rig.py" in files and "edon_studio/edon_gltf_fix.py" in files


def test_packed_kit_runs_white_tris_in_an_empty_directory(tmp_path):
    z = tmp_path / "kit.zip"
    man = kit.pack(z, [WT])
    paths = {f["path"] for f in man["files"]}
    assert {"edon_studio/edon_textures.py", "edon_studio/edon_kit.py", "edon_studio/edon_fit_rig.py"} <= paths
    dest = tmp_path / "x"
    dest.mkdir()
    kit.safe_extract(z, dest)
    work = tmp_path / "work"                     # run from another directory, as Sigma does
    work.mkdir()
    glb = work / "t.glb"
    glb.write_bytes(ts.textured_glb(ts.png_red_island()))
    r = run([dest / "edon_studio/acceptance/white_tris.py", glb, "--json", work / "r.json"], work)
    assert r.returncode == 0, r.stderr
    got = json.loads((work / "r.json").read_text())
    sys.path.insert(0, str(ROOT / "acceptance"))
    import white_tris as wt
    want = wt.white_triangles(glb.read_bytes())
    want["file"] = "t.glb"
    assert got == json.loads(json.dumps(want))
    assert got["white_triangles"] == 1 and got["white_on_seams"] == 1


def test_check_passes_a_good_kit_and_names_a_changed_file(tmp_path):
    z = tmp_path / "kit.zip"
    kit.pack(z, [WT, FD])
    rep = kit.check(z)
    assert rep["ok"], rep
    assert {e["entry"] for e in rep["entries"]} == {"edon_studio/acceptance/white_tris.py",
                                                    "edon_studio/acceptance/finger_donor.py"}
    bad = tmp_path / "bad.zip"
    with zipfile.ZipFile(z) as zi, zipfile.ZipFile(bad, "w") as zo:
        for i in zi.infolist():
            data = zi.read(i)
            if i.filename.endswith("edon_gltf_fix.py"):
                data += b"\n# changed\n"
            zo.writestr(i, data)
    rep = kit.check(bad)
    assert not rep["ok"] and rep["hash_mismatch"] == ["edon_studio/edon_gltf_fix.py"]


def test_a_kit_missing_a_module_fails_statically_and_at_start(tmp_path):
    z = tmp_path / "kit.zip"
    kit.pack(z, [WT])
    cut = tmp_path / "cut.zip"
    with zipfile.ZipFile(z) as zi, zipfile.ZipFile(cut, "w") as zo:
        man = json.loads(zi.read("KIT.json"))
        man["files"] = [f for f in man["files"] if not f["path"].endswith("edon_textures.py")]
        for i in zi.infolist():
            if i.filename.endswith("edon_textures.py"):
                continue
            zo.writestr(i, json.dumps(man) if i.filename == "KIT.json" else zi.read(i))
    rep = kit.check(cut)
    assert not rep["ok"]
    assert "edon_textures" in rep["missing"].get("edon_studio/acceptance/white_tris.py", [])
    wt_run = next(e for e in rep["entries"] if e["entry"].endswith("white_tris.py"))
    assert not wt_run["ok"] and "edon_textures" in wt_run["error"]


def test_check_refuses_unsafe_member_paths(tmp_path):
    for name in ("../evil.py", "/abs.py", "a/../../evil.py", "C:/evil.py"):
        z = tmp_path / "evil.zip"
        with zipfile.ZipFile(z, "w") as zo:
            zo.writestr(name, "print('x')")
            zo.writestr("KIT.json", "{}")
        with pytest.raises(kit.KitError, match="unsafe"):
            kit.check(z)


def test_doctor_inside_an_extracted_kit(tmp_path):
    z = tmp_path / "kit.zip"
    kit.pack(z, [WT])
    dest = tmp_path / "x"
    dest.mkdir()
    kit.safe_extract(z, dest)
    r = run([dest / "edon_studio/edon_kit.py", "doctor"], tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "DOCTOR OK" in r.stdout and "numpy" in r.stdout


def test_pack_is_byte_identical_twice(tmp_path):
    a, b = tmp_path / "a.zip", tmp_path / "b.zip"
    kit.pack(a, [WT])
    kit.pack(b, [WT])
    assert a.read_bytes() == b.read_bytes()


@pytest.mark.parametrize("tool", ["edon_textures.py", "acceptance/white_tris.py", "acceptance/finger_donor.py",
                                  "acceptance/fluidity_audit.py", "acceptance/fluidity_fix.py",
                                  "acceptance/garment_studio.py", "edon_kit.py",
                                  # V9.8 kit: the rebuild path (rig_batch printed a traceback, not its usage)
                                  "edon_fit_rig.py", "acceptance/rig_batch.py", "acceptance/pocket_lock.py",
                                  "acceptance/screen_multipart.py", "acceptance/glb_strip_static.py",
                                  "acceptance/shoulder_fixture_report.py",
                                  # V9.9 kit: the master's texture back on a capped build (big3 runbook)
                                  "acceptance/texture_swap.py",
                                  # V9.10 kit: the master's colours re-baked on the decimated build's own UVs
                                  "acceptance/texture_rebake.py", "acceptance/texture_fidelity.py"])
def test_each_kit_tool_starts_alone_with_isolated_python(tool, tmp_path):
    """python3 -I does not put the script's folder on sys.path (3.11+): a tool must find its own modules. The V9.7
    kit check found edon_textures.py stopping on "No module named 'edon_gltf_fix'" when run this way."""
    r = run([ROOT / tool], tmp_path)
    assert r.returncode in (0, 2) and "Traceback" not in r.stderr, r.stderr[-400:]


def test_a_blender_script_rides_along_without_failing_doctor_or_check(tmp_path):
    """V9.8 kit: acceptance/blender_heat_weights.py runs inside Blender (bpy). Added as a plain file it made bpy,
    bmesh and mathutils outside packages of the kit, so doctor reported them missing on every machine without
    Blender's Python, and doctor imported the script (its code runs on import)."""
    bh = ROOT / "acceptance" / "blender_heat_weights.py"
    assert kit.is_blender_script(bh) and not kit.is_blender_script(WT)
    z = tmp_path / "kit.zip"
    man = kit.pack(z, [WT], add=[bh])
    assert man["blender_scripts"] == ["edon_studio/acceptance/blender_heat_weights.py"]
    assert not set(man["external"]) & kit.BLENDER_MODULES
    assert "edon_studio/acceptance/blender_heat_weights.py" in {f["path"] for f in man["files"]}
    rep = kit.check(z)
    assert rep["ok"] and not rep["missing"], rep
    dest = tmp_path / "x"
    dest.mkdir()
    kit.safe_extract(z, dest)
    r = run([dest / "edon_studio/edon_kit.py", "doctor"], tmp_path)
    assert r.returncode == 0 and "DOCTOR OK" in r.stdout, r.stdout + r.stderr
    assert "Blender script, not imported here" in r.stdout


def test_pack_takes_add_more_than_once(tmp_path):
    """V9.10: `pack OUT.zip TOOL --add A --add B` stopped with a traceback (the second --add was read as a file)."""
    adds = [ROOT / "acceptance" / "blender_heat_weights.py", ROOT / "acceptance" / "blender_albedo_views.py"]
    r = run([ROOT / "edon_kit.py", "pack", tmp_path / "k.zip", WT, "--add", adds[0], "--add", adds[1]], tmp_path)
    assert r.returncode == 0 and "Traceback" not in r.stderr, r.stderr[-400:]
    with zipfile.ZipFile(tmp_path / "k.zip") as z:
        man = json.loads(z.read("KIT.json"))
    assert man["blender_scripts"] == ["edon_studio/acceptance/blender_heat_weights.py",
                                      "edon_studio/acceptance/blender_albedo_views.py"]      # the order given
