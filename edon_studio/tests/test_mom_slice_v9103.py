"""V9.10.3 Mom slice builder: refuses what it must, copies Sigma's project without touching it, and verify fails on
any failed gate. Godot is not needed (the playthrough itself is run by `mom_slice.py run`; evidence in the README)."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "map_maker"))
import mom_slice  # noqa: E402

TEX = '[remap]\n\nimporter="texture"\ntype="CompressedTexture2D"\n\n[params]\n\nmipmaps/generate={m}\n'


def _mom(root: Path, mip="true") -> Path:
    (root / "scripts").mkdir(parents=True)
    (root / "data").mkdir()
    (root / "textures").mkdir()
    (root / "project.godot").write_text('config_version=5\n\n[application]\n\nconfig/name="Mom"\n'
                                        'run/main_scene="res://scenes/main.tscn"\n')
    (root / "scripts" / "map_loader.gd").write_text("extends Node3D\n")
    (root / "data" / "demo_city.json").write_text('{"format": "edon-map/4", "elements": []}')
    (root / "textures" / "a.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (root / "textures" / "a.png.import").write_text(TEX.format(m=mip))
    return root


def _glb(p: Path) -> Path:
    p.write_bytes(b"glTF" + b"\x02\x00\x00\x00" + b"\x0c\x00\x00\x00")
    return p


def test_build_copies_and_never_touches_the_source(tmp_path):
    mom = _mom(tmp_path / "mom")
    before = mom_slice.tree_hash(mom)
    pg_before = (mom / "project.godot").read_bytes()
    prov = mom_slice.build(mom, _glb(tmp_path / "hero.glb"), tmp_path / "out", {"mami": _glb(tmp_path / "m.glb")})
    assert mom_slice.tree_hash(mom) == before and (mom / "project.godot").read_bytes() == pg_before
    proj = tmp_path / "out" / "project"
    lines = (proj / "project.godot").read_text().splitlines()
    assert mom_slice.MAIN in lines and not any("scenes/main.tscn" in x for x in lines)
    for s in mom_slice.SCRIPTS:
        assert (proj / "slice" / s).read_bytes() == (mom_slice.HERE / "godot" / "mom" / s).read_bytes()
    assert (proj / "slice" / "assets" / "hero.glb").is_file() and (proj / "slice" / "assets" / "mami.glb").is_file()
    disk = json.loads((tmp_path / "out" / "PROVENANCE.json").read_text())
    assert disk == prov and disk["mom_project"]["sha256"] == before["sha256"]
    assert disk["mom_project"]["mipmap_audit"] == {"texture_imports": 1, "pass": True}
    # every other file of the project is copied byte for byte
    for p in mom.rglob("*"):
        if p.is_file() and p.name != "project.godot":
            assert (proj / p.relative_to(mom)).read_bytes() == p.read_bytes()


def test_build_refuses_imports_without_mipmaps(tmp_path):
    mom = _mom(tmp_path / "mom", mip="false")
    with pytest.raises(ValueError, match="1 of 1 texture imports do not generate mipmaps"):
        mom_slice.build(mom, _glb(tmp_path / "hero.glb"), tmp_path / "out", {})
    assert not (tmp_path / "out").exists()
    code = mom_slice.main(["build", str(mom), str(tmp_path / "hero.glb"), str(tmp_path / "out")])
    assert code == 3


def test_build_refuses_other_projects_bad_glbs_and_full_out(tmp_path):
    mom = _mom(tmp_path / "mom")
    (tmp_path / "other").mkdir()
    (tmp_path / "other" / "project.godot").write_text("")
    hero = _glb(tmp_path / "hero.glb")
    with pytest.raises(ValueError, match="not Sigma's Mom Godot project"):
        mom_slice.build(tmp_path / "other", hero, tmp_path / "o1", {})
    (tmp_path / "fake.glb").write_bytes(b"PK\x03\x04 a zip, not a GLB")
    with pytest.raises(ValueError, match="not a GLB"):
        mom_slice.build(mom, tmp_path / "fake.glb", tmp_path / "o2", {})
    with pytest.raises(ValueError, match="not a GLB"):
        mom_slice.build(mom, hero, tmp_path / "o3", {"tio": tmp_path / "fake.glb"})
    (tmp_path / "o4").mkdir()
    (tmp_path / "o4" / "keep.txt").write_text("x")
    with pytest.raises(ValueError, match="not empty"):
        mom_slice.build(mom, hero, tmp_path / "o4", {})
    assert (tmp_path / "o4" / "keep.txt").read_text() == "x"


def test_build_refuses_two_main_scene_lines(tmp_path):
    mom = _mom(tmp_path / "mom")
    pg = mom / "project.godot"
    pg.write_text(pg.read_text() + 'run/main_scene="res://scenes/other.tscn"\n')
    with pytest.raises(ValueError, match="expected one run/main_scene line, found 2"):
        mom_slice.build(mom, _glb(tmp_path / "hero.glb"), tmp_path / "out", {})


def _report(tmp_path, checks, ok=True):
    p = tmp_path / "REPORT.json"
    p.write_text(json.dumps({"format": "edon-mom-slice/1", "pass": ok, "checks": checks}))
    return p


def test_verify_fails_on_any_failed_gate(tmp_path, capsys):
    good = [{"name": "map_built", "pass": True, "value": 12773}, {"name": "ride", "pass": True, "value": 44.0}]
    assert mom_slice.verify(_report(tmp_path, good)) == 0
    bad = good + [{"name": "foot_slide", "pass": False, "value": {"walk": 0.31}}]
    assert mom_slice.verify(_report(tmp_path, bad, ok=False)) == 3
    # a report that says pass but holds a failed check is still a failure
    assert mom_slice.verify(_report(tmp_path, bad, ok=True)) == 3
    # no checks at all is not a pass
    assert mom_slice.verify(_report(tmp_path, [], ok=True)) == 3
    assert "MOM_SLICE FAIL" in capsys.readouterr().out


def test_cli_usage(tmp_path):
    assert mom_slice.main([]) == 2
    assert mom_slice.main(["frobnicate"]) == 2
