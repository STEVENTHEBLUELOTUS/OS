"""The Mom prototype slice (V9.10.3): Sigma's Mom map made playable, as a copy.

  python3 -I map_maker/mom_slice.py build MOM_GODOT_PROJECT HERO.glb OUT_DIR [--npc mami=GLB] [--npc tio=GLB]
  python3 -I map_maker/mom_slice.py run OUT_DIR --godot GODOT [--resolution 1280x720] [--tag desktop] [--touch]
                                       [--touch-test]
  python3 -I map_maker/mom_slice.py verify REPORT.json

build copies Sigma's Mom Godot project (never edited in place) into OUT_DIR/project, adds the slice scripts
(godot/mom/*.gd), the hero and NPC GLBs and a scene, and points the copy's main scene at the slice. It refuses a
project whose texture imports do not generate mipmaps (Sigma's default-false trap; use Ezra's fixed copy) and writes
PROVENANCE.json (SHA-256 of every source). run imports the copy, then plays it with the playthrough bot under xvfb
(--fixed-fps 60) and writes OUT_DIR/runs/<tag>/REPORT.json + shots. verify exits 0 only if every gate passed.
--touch shows the on-screen controls in the play test (the bot still drives); --touch-test runs the touch test
instead: the hero driven only by injected touch events (Round 2). Tablets and phones themselves are NOT RUN here.
Exit codes: 0 ok, 2 usage, 3 refused or a gate failed.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import mipmap_audit  # noqa: E402

VERSION = "9.10.3"
SCRIPTS = ("mom_player.gd", "mom_slice.gd", "mom_touch.gd", "foot_lock.gd")
SCENE = """[gd_scene load_steps=2 format=3]

[ext_resource type="Script" path="res://slice/mom_slice.gd" id="1"]

[node name="MomSlice" type="Node3D"]
script = ExtResource("1")
"""
MAIN = 'run/main_scene="res://slice/mom_slice.tscn"'


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def tree_hash(root: Path, skip_dirs=(".godot",)) -> dict:
    files = sorted(p for p in root.rglob("*") if p.is_file() and not any(s in p.relative_to(root).parts for s in skip_dirs))
    h = hashlib.sha256()
    for p in files:
        rel = str(p.relative_to(root))
        h.update(rel.encode() + b"\0" + sha256(p).encode() + b"\n")
    return {"files": len(files), "sha256": h.hexdigest()}


def build(mom: Path, hero: Path, out: Path, npcs: dict) -> dict:
    mom, hero, out = Path(mom), Path(hero), Path(out)
    if not (mom / "project.godot").is_file() or not (mom / "scripts" / "map_loader.gd").is_file():
        raise ValueError(f"{mom}: not Sigma's Mom Godot project (project.godot + scripts/map_loader.gd)")
    audit = mipmap_audit.audit(mom)
    if not audit["pass"]:
        raise ValueError(f"{mom}: {len(audit['without_mipmaps'])} of {audit['texture_imports']} texture imports do "
                         "not generate mipmaps; build from the mipmap-fixed copy (mipmap_audit.py --fix-copy)")
    for p in [hero, *npcs.values()]:
        if not Path(p).is_file() or Path(p).read_bytes()[:4] != b"glTF":
            raise ValueError(f"{p}: not a GLB")
    if out.exists() and any(out.iterdir()):
        raise ValueError(f"{out}: exists and is not empty")
    before = tree_hash(mom)
    proj = out / "project"
    shutil.copytree(mom, proj, ignore=shutil.ignore_patterns(".godot"))
    sl = proj / "slice"
    (sl / "assets").mkdir(parents=True)
    src = HERE / "godot" / "mom"
    for s in SCRIPTS:
        shutil.copy2(src / s, sl / s)
    shutil.copy2(hero, sl / "assets" / "hero.glb")
    for k, p in npcs.items():
        shutil.copy2(p, sl / "assets" / f"{k}.glb")
    (sl / "mom_slice.tscn").write_text(SCENE)
    pg = proj / "project.godot"
    lines = pg.read_text().splitlines()
    n = sum(1 for x in lines if x.startswith("run/main_scene="))
    if n != 1:
        raise ValueError(f"{pg}: expected one run/main_scene line, found {n}")
    pg.write_text("\n".join(MAIN if x.startswith("run/main_scene=") else x for x in lines) + "\n")
    if tree_hash(mom) != before:
        raise RuntimeError("the source project changed during the build")
    prov = {"format": "edon-mom-slice-build/1", "version": VERSION,
            "mom_project": {"path_name": mom.name, **before, "mipmap_audit": {k: audit[k] for k in ("texture_imports", "pass")}},
            "hero_glb": {"sha256": sha256(hero), "bytes": hero.stat().st_size},
            "npcs": {k: {"sha256": sha256(Path(p)), "bytes": Path(p).stat().st_size} for k, p in npcs.items()},
            "scripts": {s: sha256(src / s) for s in SCRIPTS},
            "main_scene": "res://slice/mom_slice.tscn",
            "note": "Sigma's Mom project is copied, never edited; only the copy's main scene line changes"}
    (out / "PROVENANCE.json").write_text(json.dumps(prov, indent=1))
    return prov


def run(out: Path, godot: str, resolution="1280x720", tag="desktop", timeout=1500, touch=False,
        touch_test=False) -> dict:
    out = Path(out)
    proj = out / "project"
    rd = out / "runs" / tag
    rd.mkdir(parents=True, exist_ok=True)
    env = {**os.environ}
    imp = subprocess.run([godot, "--headless", "--path", str(proj), "--import"], capture_output=True, text=True,
                         timeout=900, env=env)
    (rd / "import.log").write_text(imp.stdout + imp.stderr)
    cmd = ["xvfb-run", "-a", "-s", "-screen 0 1920x1920x24", godot, "--path", str(proj), "--fixed-fps", "60",
           "--resolution", resolution, "--rendering-driver", "opengl3", "--",
           "--mom-touch-test" if touch_test else "--mom-play-test", f"--out={rd}"] + (["--touch"] if touch else [])
    with open(rd / "godot.log", "w") as log:   # streamed, so a long run can be watched
        r = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, text=True, timeout=timeout, env=env)
    rep_p = rd / "REPORT.json"
    rep = json.loads(rep_p.read_text()) if rep_p.exists() else {"pass": False, "checks": [], "fails": None,
                                                                 "error": "no REPORT.json", "exit": r.returncode}
    rep["exit_code"] = r.returncode
    return rep


def verify(report: Path) -> int:
    rep = json.loads(Path(report).read_text())
    checks = rep.get("checks", [])
    bad = [c for c in checks if not c.get("pass")]
    for c in checks:
        print(f"{'PASS' if c.get('pass') else 'FAIL'}  {c['name']:<22} {json.dumps(c.get('value'))[:160]}")
    ok = bool(checks) and not bad and rep.get("pass") is True
    print(f"MOM_SLICE {'PASS' if ok else 'FAIL'} checks={len(checks)} fails={len(bad)}")
    return 0 if ok else 3


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    try:
        if len(a) >= 4 and a[0] == "build":
            npcs = {}
            for i, x in enumerate(a):
                if x == "--npc" and i + 1 < len(a):
                    k, _, p = a[i + 1].partition("=")
                    npcs[k] = p
            print(json.dumps(build(Path(a[1]), Path(a[2]), Path(a[3]), npcs), indent=1))
            return 0
        if len(a) >= 2 and a[0] == "run":
            g = a[a.index("--godot") + 1] if "--godot" in a else os.environ.get("EDON_GODOT", "")
            if not g:
                print(__doc__)
                return 2
            res = a[a.index("--resolution") + 1] if "--resolution" in a else "1280x720"
            tag = a[a.index("--tag") + 1] if "--tag" in a else "desktop"
            rep = run(Path(a[1]), g, res, tag, touch="--touch" in a, touch_test="--touch-test" in a)
            print(json.dumps({k: rep.get(k) for k in ("pass", "fails", "sim_s", "shots", "exit_code", "error")}))
            return 0 if rep.get("pass") else 3
        if len(a) >= 2 and a[0] == "verify":
            return verify(Path(a[1]))
    except (ValueError, RuntimeError) as e:
        print(f"MOM SLICE: refused: {e}")
        return 3
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
