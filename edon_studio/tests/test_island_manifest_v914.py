"""V9.14, island loop 4: the run and export manifest (map_maker/island_manifest.py): a replay is the same or it says where not."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "map_maker"))
import island_manifest as M  # noqa: E402


def world(d: Path) -> Path:
    for n, t in {"project/project.godot": "main", "project/isla/ter/height.f32": "heights", "project/isla/a.gd": "script", "project/isla/a.gd.uid": "uid://1",
                 "project/hero.glb.import": '[remap]\nimporter="scene"\nuid="uid://b1xx"\npath="res://.godot/imported/hero.scn"\n[params]\nmipmaps=true\n',
                 "project/PROVENANCE.json": f'{{"from": "{d}"}}', "project/.godot/imported/x.ctex": "cache", "ter/height.f32": "heights", "in/b.json": "{}"}.items():
        (d / n).parent.mkdir(parents=True, exist_ok=True)
        (d / n).write_text(t)
    return d


def run(*a):
    return M.main([str(v) for v in a])


def test_a_replay_elsewhere_is_the_same(tmp_path, capsys):
    a, b, m = world(tmp_path / "here"), world(tmp_path / "there"), tmp_path / "m.json"
    assert run("write", a, m, "--terrain", a / "ter", "--input", f"sources={a / 'in'}", "--omit", "hero=too large", "--godot", "") == 0
    j = json.loads(m.read_text())
    assert sorted(j["project"]) == ["hero.glb.import", "isla/a.gd", "isla/ter/height.f32", "project.godot"] and j["not_in_the_repository"] == {"hero": "too large"}
    assert str(tmp_path) not in m.read_text()                                   # no path of this machine
    (b / "project/isla/a.gd.uid").write_text("uid://2")                          # what Godot makes up anew does not count
    (b / "project/.godot/imported/x.ctex").write_text("another cache")
    i = b / "project/hero.glb.import"                                            # nor does the id it puts into an import's settings
    i.write_text(i.read_text().replace("uid://b1xx", "uid://c0another1"))
    assert run("check", b, m, "--terrain", b / "ter", "--input", f"sources={b / 'in'}") == 0 and "SAME" in capsys.readouterr().out


@pytest.mark.parametrize("change, said", [("project/isla/a.gd", "different"), ("project/isla/ter/height.f32", "missing"), ("project/isla/new.gd", "extra"), ("ter/height.f32", "different"),
                                          ("in/b.json", "different")])
def test_every_difference_is_named(tmp_path, capsys, change, said):
    a, m = world(tmp_path / "w"), tmp_path / "m.json"
    ask = ("--terrain", a / "ter", "--input", f"sources={a / 'in'}")
    assert run("write", a, m, *ask) == 0
    (a / change).unlink(missing_ok=True) if said == "missing" else (a / change).write_text("something else")
    assert run("check", a, m, *ask) == 3
    out = capsys.readouterr().out
    assert said in out and (Path(change).name in out or "sources" in out) and "1 differ" in out


def test_an_import_s_settings_still_count(tmp_path, capsys):
    a, m = world(tmp_path / "w"), tmp_path / "m.json"
    assert run("write", a, m) == 0
    i = a / "project/hero.glb.import"
    i.write_text(i.read_text().replace("mipmaps=true", "mipmaps=false"))
    assert run("check", a, m) == 3 and "hero.glb.import different" in capsys.readouterr().out


def test_what_was_not_given_is_named_and_is_not_the_same(tmp_path, capsys):
    """The terrain and an input changed: a check that is not shown them says so, and does not end like one that is."""
    a, m = world(tmp_path / "w"), tmp_path / "m.json"
    assert run("write", a, m, "--terrain", a / "ter", "--input", f"sources={a / 'in'}") == 0
    (a / "ter/height.f32").write_text("other heights")
    (a / "in/b.json").write_text("[]")
    capsys.readouterr()
    assert run("check", a, m) == 4
    out = capsys.readouterr().out
    assert "not looked at" in out and "terrain" in out and "sources" in out
    assert run("check", a, m, "--terrain", a / "ter") == 3                          # a difference found counts more than a thing not looked at


def test_asked_wrongly(tmp_path, capsys):
    a, m = world(tmp_path / "w"), tmp_path / "m.json"
    assert run("write", a / "in", m) == 2 and run("write", a, m, "--input", "nameless") == 2 and run("write", a, m, "--input", "x=" + str(a / "nothing")) == 2
    m.write_text("{}")
    assert run("check", a, m) == 2 and "not a manifest" in capsys.readouterr().err
