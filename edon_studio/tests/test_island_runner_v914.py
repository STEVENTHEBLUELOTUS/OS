"""The island's runner given a relative folder. Godot takes a relative --out from the project's own folder, so the report went
into the game and the gate counted as never run ("no report"). Found by testing the zip made for the Council with its own
instructions (12-30)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "map_maker"))
import island_play  # noqa: E402
import island_world  # noqa: E402

GODOT = '''#!%s
import json, os, sys
a = sys.argv[1:]
os.chdir(a[a.index("--path") + 1])                                   # as Godot does
if "--out" in a:
    d = a[a.index("--out") + 1]
    os.makedirs(d, exist_ok=True)
    open(os.path.join(d, "REPORT.json"), "w").write(json.dumps({"passed": True, "rescues": [], "gates": {"kerb_crossed": {"ok": True, "value": {}}}}))
''' % sys.executable


@pytest.mark.parametrize("name", ("run", "shots", "island_shots"))
@pytest.mark.parametrize("folder", ("build", "."))
def test_a_relative_folder_gets_its_report_beside_the_game_not_inside_it(tmp_path, monkeypatch, name, folder):
    build = tmp_path / "build"
    (build / "project").mkdir(parents=True)
    godot = tmp_path / "godot"
    godot.write_text(GODOT)
    godot.chmod(0o755)
    monkeypatch.setattr(island_play, "_xvfb", lambda k: [])          # no screen needed
    monkeypatch.chdir(build if folder == "." else tmp_path)
    if name == "run":
        rep = island_play.run(Path(folder), str(godot), "kerb", tag="t", jobs=1)
        assert "kerb_ran" not in rep["failed_gates"], rep["gates"]
    elif name == "shots":
        island_play.shots(Path(folder), str(godot), tag="t")
    else:
        island_world.shots(Path(folder), str(godot), tag="t", jobs=1)
    assert [p.relative_to(build).parts[0] for p in build.rglob("REPORT.json")].count("project") == 0
    assert list((build / "runs" / "t").rglob("REPORT.json"))
