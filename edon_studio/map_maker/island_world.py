"""Edon's island world (V9.12, island loop 2): the whole of Puerto Rico on its real ground, from the open data
island_terrain.py turns into a 4 m grid, with the scan cities on level pads and the Mom slice's hero in it.

  python3 map_maker/island_world.py build WORLD_PROJECT HERO.glb OUT_DIR --terrain TERRAIN_DIR --island SEATED.json
                                          --anchors ANCHORS.json [--physics default|jolt]
  python3 map_maker/island_world.py refresh OUT_DIR [--terrain TERRAIN_DIR [--anchors ANCHORS.json]]
  python3 map_maker/island_world.py run OUT_DIR --godot GODOT [--qa all|ground,solids,walk,edges,swim] [--samples N]
  python3 map_maker/island_world.py shots OUT_DIR --godot GODOT [--only NAME,NAME] [--jobs N] [--tag NAME]
  python3 map_maker/island_world.py verify REPORT.json

build makes island_play.py's project (loop 1, kept whole: its scene still opens) and adds the new world beside it:
isla/ (scripts, shaders, the terrain folder, places.json) and data/anchors_isla.json, and points the main scene at
isla/isla.tscn. Rollback: point run/main_scene back at play/island_play.tscn. refresh copies this repo's scripts (and a
new terrain) into a build. Every file's SHA-256 goes to PROVENANCE.json. Exit codes: 0 ok, 2 usage, 3 refused or a gate
failed."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import assemble_world  # noqa: E402
import island_play  # noqa: E402
from mom_slice import sha256  # noqa: E402

VERSION = "9.12"
TERRAIN = ("terrain.json", "height.f32", "surface.u8", "normal.rg8", "bounds.f32", "dry.u8", "waves.u8", "water.json", "tiles.json",
           "tiles.rgb8")
OPTIONAL = ("tint.rgb8",)
SCENE = """[gd_scene load_steps=2 format=3]

[ext_resource type="Script" path="res://isla/isla.gd" id="1"]

[node name="Isla" type="Node3D"]
script = ExtResource("1")
"""
MAIN = 'run/main_scene="res://isla/isla.tscn"'


def bare_anchors(anchors: dict, terrain: dict) -> dict:
    """The scan cities' anchors for a world whose ground is already level under each: nothing gives way, and each plate's
    top is the height the terrain's pad was made for."""
    a = json.loads(json.dumps(anchors))
    missing = [t for t in a["tiles"] if t not in terrain.get("cities", {})]
    if missing:
        raise ValueError(f"the terrain has no pad for {', '.join(missing)}: build it with these anchors")
    a["bare"], a["round11_embed"] = True, None
    for t, c in a["tiles"].items():
        top = float(terrain["cities"][t]["top"])
        c.update(tile_origin_y=top, ground_y=round(top - 0.5, 4), floor_y=round(top - 1.0, 4), island_buildings_over=[])
        p = c.get("plate")
        if p:                                              # its edge hangs from the new origin to the same height, or a metre
            p["skirt_bottom_local"] = round((min(float(p["skirt_bottom_world"]), top - 1.0) - top) / float(c.get("node_scale", 1.0)), 4)
    return a


def places(island: dict, height) -> dict:
    """Towns and landmarks, by name and place, for the HUD, the map and the shots; y is the new ground's."""
    def y(x, z):
        h = float(height(x, z))
        return round(h, 2) if h == h else None
    return {"format": "edon-island-places/1",
            "cities": [{"name": c["name"], "kind": c.get("kind", ""), "pos": [round(c["pos"][0], 1), round(c["pos"][1], 1)],
                        "y": y(c["pos"][0], c["pos"][1])} for c in island["cities"]],
            "landmarks": [{"name": m["name"], "pos": [m["pos"][0], y(m["pos"][0], m["pos"][2]), m["pos"][2]]}
                          for m in island["landmarks"]]}


def _isla(proj: Path, terrain: Path | None) -> dict:
    """This repo's isla/ scripts and shaders, and the terrain, into a project."""
    dst = proj / "isla"
    dst.mkdir(exist_ok=True)
    got = {}
    for p in sorted((HERE / "godot" / "isla").iterdir()):
        if p.suffix in (".gd", ".gdshader", ".gdshaderinc"):
            shutil.copy2(p, dst / p.name)
            got[p.name] = sha256(p)
    (dst / "isla.tscn").write_text(SCENE)
    if terrain is not None:
        lack = [n for n in TERRAIN if not (terrain / n).is_file()]
        if lack:
            raise ValueError(f"{terrain}: not a terrain folder (missing {', '.join(lack)})")
        meta = json.loads((terrain / "terrain.json").read_text())
        wrong = [n for n, h in meta.get("files", {}).items() if not (terrain / n).is_file() or sha256(terrain / n) != h]
        if wrong:
            raise ValueError(f"{terrain}: {', '.join(wrong)} not the file(s) terrain.json was written for")
        (dst / "ter").mkdir(exist_ok=True)
        for n in TERRAIN + OPTIONAL:
            if (terrain / n).is_file():
                shutil.copy2(terrain / n, dst / "ter" / n)
        for d in (dst / "ter").iterdir():
            if d.name not in TERRAIN + OPTIONAL and d.name not in _others(terrain):
                d.unlink()
        for n in _others(terrain):
            shutil.copy2(terrain / n, dst / "ter" / n)
        got["terrain"] = sha256(terrain / "terrain.json")
    return got


def _others(terrain: Path) -> list:
    """What later steps put beside the terrain (plants, buildings, roads): any file with an isla_ name."""
    return sorted(p.name for p in Path(terrain).iterdir() if p.name.startswith("isla_"))


def build(world: Path, hero: Path, out: Path, terrain: Path, island: Path, anchors: Path, physics: str = "default") -> dict:
    prov = island_play.build(world, hero, out, physics, anchors, island)
    proj = Path(out) / "project"
    prov["isla"] = {"version": VERSION, "files": _isla(proj, Path(terrain))}
    meta = json.loads((Path(terrain) / "terrain.json").read_text())
    (proj / "data" / "anchors_isla.json").write_text(json.dumps(bare_anchors(json.loads(Path(anchors).read_text()), meta)))
    from island_terrain import HeightField
    hf = HeightField.load(Path(terrain))
    (proj / "isla" / "places.json").write_text(json.dumps(places(json.loads(Path(island).read_text()), hf.height), indent=0,
                                                          ensure_ascii=False))
    pg = proj / "project.godot"
    pg.write_text("\n".join(MAIN if x.startswith("run/main_scene=") else x for x in pg.read_text().splitlines()) + "\n")
    (Path(out) / "PROVENANCE.json").write_text(json.dumps(prov, indent=1))
    return prov


def refresh(out: Path, terrain: Path | None = None, anchors: Path | None = None) -> None:
    """This repo's current scripts into an existing build (and a new terrain, with its anchors and places; `anchors` when
    the cities moved too: the terrain must have been made for them)."""
    proj = Path(out) / "project"
    meta = json.loads((terrain / "terrain.json").read_text()) if terrain is not None else {}
    made_for = meta.get("inputs_sha256", {}).get("anchors")
    if anchors is not None and made_for and made_for != sha256(anchors):          # before anything is copied
        raise ValueError(f"{terrain} was made for other anchors than {anchors}")
    for names, src, dst in ((island_play.ISLAND, "island", "play"), (island_play.EDON_WORLD, ".", "scripts"),
                            (island_play.HERO, "mom", "slice")):
        for n in names:
            if (HERE / "godot" / src / n).exists():
                shutil.copy2(HERE / "godot" / src / n, proj / dst / n)
    _isla(proj, terrain)
    if terrain is not None:
        ap = proj / "data" / "anchors_isla.json"
        ap.write_text(json.dumps(bare_anchors(json.loads((anchors or ap).read_text()), meta)))
        from island_terrain import HeightField
        hf = HeightField.load(terrain)
        pp = proj / "isla" / "places.json"
        old = json.loads(pp.read_text())
        pp.write_text(json.dumps(places(old, hf.height), indent=0, ensure_ascii=False))


def shots(out: Path, godot: str, only: str = "", resolution: str = "1280x720", tag: str = "shots", jobs: int = 2,
          timeout: int = 900) -> Path:
    """The views of isla/shots.gd, dealt out to `jobs` processes (software drawing uses every core already)."""
    out = Path(out).resolve()                          # Godot would take a relative folder from the project
    island_play._import(out, godot)
    island_play.check_scripts(out, godot)
    rd = out / "runs" / tag
    rd.mkdir(parents=True, exist_ok=True)

    def one(k):
        cmd = [*island_play._xvfb(k), godot, "--audio-driver", "Dummy", "--path", str(out / "project"), "--resolution",
               resolution, "--fixed-fps", "30", "--disable-vsync", "--rendering-driver", "opengl3", "--", "--shots",
               "--shard", f"{k}/{jobs}", "--out", str(rd)] + (["--only", only] if only else [])
        with open(rd / f"godot{k}.log", "w") as log:
            return subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, text=True, timeout=timeout,
                                  env=island_play._env(out, k)).returncode
    with ThreadPoolExecutor(max_workers=jobs) as ex:
        codes = list(ex.map(one, range(jobs)))
    bad = sum(island_play._script_errors(rd / f"godot{k}.log") for k in range(jobs))
    print(f"ISLA_SHOTS exit codes {codes}, script errors {bad}: {rd}")
    return rd


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    for n in ("world", "hero", "out"):
        b.add_argument(n)
    for n in ("--terrain", "--island", "--anchors"):
        b.add_argument(n, required=True)
    b.add_argument("--physics", default="default", choices=("default", "jolt"))
    f = sub.add_parser("refresh")
    f.add_argument("out")
    f.add_argument("--terrain")
    f.add_argument("--anchors")
    r = sub.add_parser("run")
    s = sub.add_parser("shots")
    for p in (r, s):
        p.add_argument("out")
        p.add_argument("--godot", default=os.environ.get("EDON_GODOT", ""))
        p.add_argument("--tag", default="qa" if p is r else "shots")
        p.add_argument("--jobs", type=int, default=0 if p is r else 2)
    r.add_argument("--qa", default="all")
    r.add_argument("--samples", type=int, default=400)
    r.add_argument("--timeout", type=int, default=7200)
    s.add_argument("--only", default="")
    s.add_argument("--resolution", default="1280x720")
    v = sub.add_parser("verify")
    v.add_argument("report")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "build":
            print(json.dumps(build(Path(a.world), Path(a.hero), Path(a.out), Path(a.terrain), Path(a.island),
                                   Path(a.anchors), a.physics)["isla"], indent=1)[:900])
            return 0
        if a.cmd == "refresh":
            refresh(Path(a.out), Path(a.terrain) if a.terrain else None, Path(a.anchors) if a.anchors else None)
            return 0
        if a.cmd in ("run", "shots") and not a.godot:
            print("island_world: --godot GODOT (or EDON_GODOT)", file=sys.stderr)
            return 2
        if a.cmd == "shots":
            shots(Path(a.out), a.godot, a.only, a.resolution, a.tag, a.jobs)
            return 0
        if a.cmd == "run":
            rep = island_play.run(Path(a.out), a.godot, a.qa, a.samples, a.tag, a.timeout, a.jobs, ("ground", "solids", "roads"))
            print(json.dumps({k: rep.get(k) for k in ("passed", "failed_gates", "seconds", "script_errors")}))
            return island_play.verify(Path(a.out) / "runs" / a.tag / "REPORT.json")
        return island_play.verify(Path(a.report))
    except (ValueError, RuntimeError, OSError, assemble_world.AssemblyRefused) as e:
        print(f"ISLAND WORLD: refused: {e}")
        return 3


if __name__ == "__main__":
    sys.exit(main())
