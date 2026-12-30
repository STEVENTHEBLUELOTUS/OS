"""The playable island (V9.11.1, Steven 12-23: one seamless whole-island experience): the assembled world project
(assemble_world.py / run_world.sh: Sigma's round-2 island and the round-5 scan-tile cities) with ground under every
step, the Mom slice's hero, camera and controls, and a traversal QA bot over the whole island.

  python3 -I map_maker/island_play.py build WORLD_PROJECT HERO.glb OUT_DIR [--island SEATED.json]
                                            [--anchors ANCHORS.json] [--physics default|jolt]
  python3 -I map_maker/island_play.py run OUT_DIR --godot GODOT [--qa ground,walk,edges,swim|all] [--samples N]
                                          [--jobs N] [--tag NAME] [--timeout S]
  python3 -I map_maker/island_play.py shots OUT_DIR --godot GODOT [--resolution 1280x720] [--tag NAME]
  python3 -I map_maker/island_play.py verify REPORT.json

build copies WORLD_PROJECT (never edited), swaps in SEATED (island_seat.py: everything on its ground) and ANCHORS (boriken_anchors.py ... --offset santurce=60,180: no two
cities overlap), puts this repo's current scripts over Edon's own (the streamer, exterior,
interior; Sigma's main.gd and island files stay as they are), adds the island scene (godot/island/) and the hero's
controller (godot/mom/), points the copy's main scene at it, and writes PROVENANCE.json (SHA-256 of every source).
It refuses a project whose texture imports do not generate mipmaps. run plays the QA at 60 fixed fps with nothing drawn
(under xvfb: headless Godot keeps no instance data, so the streamer cannot read the island), its parts in --jobs
processes side by side (the walk is dealt out in shards), and merges them into OUT_DIR/runs/<tag>/REPORT.json; verify
exits 0 only if every gate passed.
Exit codes: 0 ok, 2 usage, 3 refused or a gate failed.
"""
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
import mipmap_audit  # noqa: E402
from mom_slice import sha256, tree_hash  # noqa: E402

VERSION = "9.11.1"
EDON_WORLD = ("tile_streamer.gd", "exterior_v2.gd", "scan_tile_node.gd", "interior_cell.gd", "interior_test.gd", "world.gd")
ISLAND = ("island_play.gd", "ground.gd", "qa_bot.gd", "shots.gd")
HERO = ("mom_player.gd", "foot_lock.gd", "mom_touch.gd")
SCENE = """[gd_scene load_steps=2 format=3]

[ext_resource type="Script" path="res://play/island_play.gd" id="1"]

[node name="Island" type="Node3D"]
script = ExtResource("1")
"""
MAIN = 'run/main_scene="res://play/island_play.tscn"'


def build(world: Path, hero: Path, out: Path, physics: str = "default", anchors: Path | None = None,
          island: Path | None = None) -> dict:
    world, hero, out = Path(world), Path(hero), Path(out)
    need = ("project.godot", "scripts/tile_streamer.gd", "scripts/main.gd", "island/boriken_island.gd",
            "island/data/boriken_real.json", "data/anchors.json")
    missing = [n for n in need if not (world / n).is_file()]
    if missing:
        raise ValueError(f"{world}: not an assembled world project (missing {', '.join(missing)})")
    if not hero.is_file() or hero.read_bytes()[:4] != b"glTF":
        raise ValueError(f"{hero}: not a GLB")
    audit = mipmap_audit.audit(world)
    if not audit["pass"]:
        raise ValueError(f"{world}: {len(audit['without_mipmaps'])} texture imports do not generate mipmaps")
    if out.exists() and any(out.iterdir()):
        raise ValueError(f"{out}: exists and is not empty")
    before = tree_hash(world)
    proj = out / "project"
    shutil.copytree(world, proj, ignore=shutil.ignore_patterns(".godot", "renders"))
    seated = None
    if island is not None:
        seated = _swap_island(proj, Path(island))
        if anchors is None:
            raise ValueError("--island needs --anchors made from it (they list buildings by index)")
    if anchors is not None:
        assemble_world.set_anchors(proj, Path(anchors))        # refuses anchors made from other island or scan files
    updated = {}
    for s in EDON_WORLD:
        src, dst = HERE / "godot" / s, proj / "scripts" / s
        if dst.exists() and src.exists():
            updated[s] = {"was": sha256(dst), "now": sha256(src)}
            shutil.copy2(src, dst)
    (proj / "play").mkdir()
    for s in ISLAND:
        if (HERE / "godot" / "island" / s).exists():
            shutil.copy2(HERE / "godot" / "island" / s, proj / "play" / s)
    (proj / "slice" / "assets").mkdir(parents=True)
    for s in HERO:
        shutil.copy2(HERE / "godot" / "mom" / s, proj / "slice" / s)
    shutil.copy2(hero, proj / "slice" / "assets" / "hero.glb")
    (proj / "play" / "island_play.tscn").write_text(SCENE)
    pg = proj / "project.godot"
    lines = pg.read_text().splitlines()
    if sum(1 for x in lines if x.startswith("run/main_scene=")) != 1:
        raise ValueError(f"{pg}: expected one run/main_scene line")
    lines = [MAIN if x.startswith("run/main_scene=") else x for x in lines]
    if physics == "jolt":
        if "[physics]" not in lines:
            lines += ["", "[physics]", ""]
        k = lines.index("[physics]")
        lines = [x for x in lines if not x.startswith("3d/physics_engine=")]
        lines.insert(k + 1, '3d/physics_engine="Jolt Physics"')
    pg.write_text("\n".join(lines) + "\n")
    if tree_hash(world) != before:
        raise RuntimeError("the world project changed during the build")
    prov = {"format": "edon-island-play/1", "version": VERSION, "world_project": before, "physics": physics,
            "hero_glb": {"sha256": sha256(hero), "bytes": hero.stat().st_size}, "edon_world_scripts": updated,
            "island_scripts": {s: sha256(HERE / "godot" / "island" / s) for s in ISLAND
                               if (HERE / "godot" / "island" / s).exists()},
            "hero_scripts": {s: sha256(HERE / "godot" / "mom" / s) for s in HERO},
            "anchors": sha256(proj / "data" / "anchors.json"), "island_data": seated,
            "note": "the assembled world is copied; Sigma's main.gd and island files are unchanged"}
    (out / "PROVENANCE.json").write_text(json.dumps(prov, indent=1))
    return prov


def _swap_island(proj: Path, island: Path) -> dict:
    """Put a seated island in the built project; its provenance then takes anchors made from that file only."""
    dst, prov_p = proj / "island" / "data" / "boriken_real.json", proj / "PROVENANCE.json"
    if json.loads(island.read_bytes()).get("format") != json.loads(dst.read_bytes()).get("format"):
        raise ValueError(f"{island}: not the same kind of island file as the project's")
    prov = json.loads(prov_p.read_text())
    was = sha256(dst)
    shutil.copy2(island, dst)
    now = sha256(dst)
    keys = [k for k, v in prov.get("anchors_inputs_sha256", {}).items() if v == was]
    if len(keys) != 1:
        raise ValueError(f"{prov_p}: no single island file among the anchors' inputs")
    del prov["anchors_inputs_sha256"][keys[0]]
    prov["anchors_inputs_sha256"][island.name] = now
    prov["island_data_replaced"] = {"was": was, "now": now, "from": island.name, "tool": "island_seat.py"}
    prov_p.write_text(json.dumps(prov, indent=1))
    return {"was": was, "now": now}


def _import(out: Path, godot: str) -> None:
    proj = out / "project"
    if (proj / ".godot" / "imported").is_dir():
        return
    r = subprocess.run([godot, "--headless", "--audio-driver", "Dummy", "--path", str(proj), "--import"],
                       capture_output=True, text=True, timeout=1800)
    (out / "import.log").write_text(r.stdout + r.stderr)


MODES = ("ground", "solids", "walk", "edges", "swim")
EXTRA = ("roads", "kerb", "casas")                      # gates only some worlds have: named in `split` or asked for
WALK_SUMS = ("samples", "ok", "blocked", "steep", "covered", "fell", "swam_on_land", "stuck", "no_floor", "swam_in_water")
STUCK_MAX = 0.002                                   # qa_bot.gd's share of walk samples
EDGE_SHARDS = 4                                     # one city each
WAY = ("ok", "blocked", "fell", "stuck")
SWIM_SUMS = ("points", "ok", "waded", "no_swim", "not_back", "fell", "skipped")


def parts(qa: str, jobs: int, split: tuple = ()) -> list:
    """The independent runs a QA splits into: (name, mode, shard, shards). Edges go by city, the walk and the swim by
    sample; more parts than jobs is fine (they queue)."""
    every = MODES + EXTRA
    modes = [m for m in every if (qa == "all" and (m in MODES or m in split)) or m in qa.split(",")]
    unknown = [m for m in qa.split(",") if m != "all" and m not in every]
    if unknown or not modes:
        raise ValueError(f"unknown QA mode {', '.join(unknown) or qa!r} (use {', '.join(every)} or all)")
    n = {"roads": jobs, "ground": jobs if "ground" in split else 1, "solids": min(2, jobs) if "solids" in split else 1, "walk": max(1, jobs), "edges": EDGE_SHARDS, "swim": max(1, min(2, jobs)),
         "kerb": 1, "casas": EDGE_SHARDS}
    return [(m if n[m] == 1 else f"{m}{k}", m, k, n[m]) for m in ("edges", "walk", "swim", "solids", "roads", "ground", "kerb", "casas") if m in modes
            for k in range(n[m])]


def _sum(a, b):
    """Two shards' numbers as one: counts added, the largest max_*, lists joined."""
    if a is None or b is None:
        return b if a is None else a
    if isinstance(a, dict):
        return {k: (max(a[k], b[k]) if k.startswith("max") else _sum(a.get(k), b.get(k))) if k in a and k in b else a.get(k, b.get(k))
                for k in {**a, **b}}
    return a + b if isinstance(a, (int, float, list)) and not isinstance(a, bool) else a


def merge(reports: dict) -> dict:
    """One report from the parts' (name -> report). A part that left no report fails the whole."""
    out = {"format": "edon-island-qa/1", "gates": {}, "parts": {}, "rescues": []}
    walks, edges, swims = [], [], []
    for name, r in reports.items():
        out["parts"][name] = {k: r.get(k) for k in ("passed", "failed_gates", "seconds", "exit_code", "script_errors")}
        if not r.get("gates"):
            out["gates"][f"{name}_ran"] = {"ok": False, "value": "no report"}
            continue
        out["godot"] = r.get("godot")
        out.setdefault("solids", r.get("solids"))
        out["rescues"] += r.get("rescues", [])
        for k, got in (("walk", walks), ("edges", edges), ("swim", swims)):
            if k in r:
                got.append(r[k])
        for k in ("ground", "solids_check", "roads", "kerb", "casas"):
            if k in r:
                out[k] = _sum(out.get(k), r[k])
        for k, g in r["gates"].items():
            if k.startswith(("ground", "roads", "kerb", "casas")) or k == "solids_as_drawn":
                was = out["gates"].get(k)
                out["gates"][k] = g if was is None else {"ok": was["ok"] and g["ok"], "value": _sum(was["value"], g["value"])}
    if walks:
        w = {k: sum(x[k] for x in walks) for k in WALK_SUMS}
        w["land_cells"] = walks[0]["land_cells"]
        w["defects"] = [d for x in walks for d in x["defects"]]
        out["walk"] = w
        bad = {k: w[k] for k in ("fell", "no_floor", "swam_on_land")}
        out["gates"]["walk_no_falls"] = {"ok": not any(bad.values()) and w["samples"] > 0, "value": bad}
        out["gates"]["walk_no_stuck"] = {"ok": w["stuck"] <= STUCK_MAX * w["samples"],
                                         "value": {"stuck": w["stuck"], "samples": w["samples"]}}
    if edges:
        e = {way: {k: sum(x["total"][way][k] for x in edges) for k in WAY} for way in ("in", "out")}
        for k in ("skipped", "at_sea"):
            e[k] = sum(x["total"].get(k, 0) for x in edges)
        e["not_shown"] = [t for x in edges for t in x["total"]["not_shown"]]
        out["edges"] = {"total": {**e, "defects": [d for x in edges for d in x["total"]["defects"]],
                                  "blocked_by": [d for x in edges for d in x["total"].get("blocked_by", [])]},
                        "per_city": {t: v for x in edges for t, v in x["per_city"].items()}}
        out["gates"]["edges_crossed"] = {"value": e, "ok": not e["not_shown"] and all(
            e[w]["fell"] == 0 and e[w]["stuck"] == 0 and e[w]["ok"] > 0 for w in ("in", "out"))}
    if swims:
        w = {k: sum(x[k] for x in swims) for k in SWIM_SUMS}
        w["shore_crossings"] = swims[0]["shore_crossings"]
        w["awash"] = sum(x.get("awash", 0) for x in swims)   # bars level with the sea: no land to come back to
        out["swim"] = {**w, "defects": [d for x in swims for d in x["defects"]]}
        out["gates"]["swim_and_back"] = {"ok": w["ok"] > 0 and not w["fell"] and not w["not_back"] and not w["no_swim"],
                                         "value": w}
    out["gates"]["no_rescues"] = {"ok": not out["rescues"], "value": len(out["rescues"])}
    out["failed_gates"] = [k for k, g in out["gates"].items() if not g["ok"]]
    out["script_errors"] = sum(int(p.get("script_errors") or 0) for p in out["parts"].values())
    out["seconds"] = max([p.get("seconds") or 0 for p in out["parts"].values()], default=0)
    out["passed"] = not out["failed_gates"] and out["script_errors"] == 0
    return out


def check_scripts(out: Path, godot: str) -> None:
    """Every script this build adds must parse: a script that does not leaves Godot idling until the timeout."""
    proj = Path(out) / "project"
    files = sorted(str(p.relative_to(proj)) for d in ("play", "slice", "isla") for p in (proj / d).glob("*.gd"))
    probe = proj / "parse_check.gd"
    probe.write_text("extends SceneTree\nfunc _initialize() -> void:\n" + "".join(
        f"\tprint(\"PARSED {f} \", load(\"res://{f}\") != null)\n" for f in files) + "\tquit()\n")
    try:
        r = subprocess.run([godot, "--headless", "--audio-driver", "Dummy", "--path", str(proj), "--script",
                            "res://parse_check.gd"], capture_output=True, text=True, timeout=120)
    finally:
        for p in (probe, probe.with_suffix(".gd.uid")):
            p.unlink(missing_ok=True)
    said = (r.stdout + r.stderr).splitlines()
    bad = [" ".join(x.strip() for x in said[k:k + 2]) for k, m in enumerate(said) if "Parse Error" in m or "Compile Error" in m]
    bad += [f"{f}: not loaded" for f in files if f"PARSED {f} true" not in said]
    if bad:
        raise ValueError("scripts that do not parse: " + "; ".join(bad[:6]))


def _env(out: Path, k: int) -> dict:
    """A user folder for each process side by side: they would write over each other's shader cache."""
    d = Path(out) / "user" / str(k)
    d.mkdir(parents=True, exist_ok=True)
    return {**os.environ, "XDG_DATA_HOME": str(d.resolve())}


def _xvfb(k: int) -> list:
    return ["xvfb-run", "-a", "-n", str(120 + 20 * k), "-s", "-screen 0 1920x1920x24"]     # a range each: no race


def _script_errors(log: Path) -> int:
    return sum(1 for x in log.read_text(errors="replace").splitlines() if "SCRIPT ERROR" in x or x.startswith("ERROR:"))


def run(out: Path, godot: str, qa: str = "all", samples: int = 400, tag: str = "qa", timeout: int = 7200,
        jobs: int = 0, split: tuple = ()) -> dict:
    out = Path(out).resolve()                          # Godot would take a relative folder from the project
    todo = parts(qa, jobs or min(4, os.cpu_count() or 1), split)
    _import(out, godot)
    check_scripts(out, godot)
    rd = out / "runs" / tag
    rd.mkdir(parents=True, exist_ok=True)

    def one(k_part):
        k, (name, mode, shard, shards) = k_part
        pd = rd / name
        pd.mkdir(exist_ok=True)
        rp = pd / "REPORT.json"
        rp.unlink(missing_ok=True)
        cmd = [*_xvfb(k), godot, "--audio-driver", "Dummy", "--path", str(out / "project"), "--fixed-fps", "60",
               "--disable-vsync", "--resolution", "320x180", "--rendering-driver", "opengl3", "--", "--qa", mode,
               "--samples", str(samples), "--shard", f"{shard}/{shards}", "--out", str(pd)]
        with open(pd / "godot.log", "w") as log:
            try:
                code = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, text=True, timeout=timeout,
                                      env=_env(out, k)).returncode
            except subprocess.TimeoutExpired:
                code = "timeout"
        rep = json.loads(rp.read_text()) if rp.exists() else {"passed": False, "gates": {}}
        rep["exit_code"] = code
        rep["script_errors"] = _script_errors(pd / "godot.log")
        return name, rep

    with ThreadPoolExecutor(max_workers=jobs or min(4, os.cpu_count() or 1)) as ex:
        rep = merge(dict(ex.map(one, enumerate(todo))))
    (rd / "REPORT.json").write_text(json.dumps(rep, indent=1))
    return rep


def shots(out: Path, godot: str, resolution: str = "1280x720", tag: str = "shots", timeout: int = 1800) -> Path:
    out = Path(out).resolve()                          # Godot would take a relative folder from the project
    _import(out, godot)
    check_scripts(out, godot)
    rd = out / "runs" / tag
    rd.mkdir(parents=True, exist_ok=True)
    cmd = [*_xvfb(5), godot, "--audio-driver", "Dummy", "--path", str(out / "project"), "--resolution", resolution,
           "--fixed-fps", "30", "--disable-vsync", "--rendering-driver", "opengl3", "--", "--shots", "--out", str(rd)]
    with open(rd / "godot.log", "w") as log:
        subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, text=True, timeout=timeout)
    return rd


def verify(report: Path) -> int:
    rep = json.loads(Path(report).read_text())
    for k, g in rep.get("gates", {}).items():
        print(f"{'PASS' if g.get('ok') else 'FAIL'}  {k:<22} {json.dumps(g.get('value'))[:200]}")
    ok = bool(rep.get("gates")) and rep.get("passed") is True and rep.get("script_errors", 0) == 0
    print(f"ISLAND_PLAY {'PASS' if ok else 'FAIL'} gates={len(rep.get('gates', {}))} failed={rep.get('failed_gates')} "
          f"script_errors={rep.get('script_errors')}")
    return 0 if ok else 3


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("world")
    b.add_argument("hero")
    b.add_argument("out")
    b.add_argument("--anchors")
    b.add_argument("--island")
    b.add_argument("--physics", default="default", choices=("default", "jolt"))
    r = sub.add_parser("run")
    r.add_argument("out")
    r.add_argument("--godot", default=os.environ.get("EDON_GODOT", ""))
    r.add_argument("--qa", default="all")
    r.add_argument("--samples", type=int, default=400)
    r.add_argument("--tag", default="qa")
    r.add_argument("--timeout", type=int, default=7200)
    r.add_argument("--jobs", type=int, default=0, help="processes side by side (default: the CPUs, at most 4)")
    s = sub.add_parser("shots")
    s.add_argument("out")
    s.add_argument("--godot", default=os.environ.get("EDON_GODOT", ""))
    s.add_argument("--resolution", default="1280x720")
    s.add_argument("--tag", default="shots")
    v = sub.add_parser("verify")
    v.add_argument("report")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "build":
            print(json.dumps(build(Path(a.world), Path(a.hero), Path(a.out), a.physics,
                                   Path(a.anchors) if a.anchors else None,
                                   Path(a.island) if a.island else None), indent=1)[:1500])
            return 0
        if a.cmd in ("run", "shots") and not a.godot:
            print("island_play: --godot GODOT (or EDON_GODOT)", file=sys.stderr)
            return 2
        if a.cmd == "run":
            rep = run(Path(a.out), a.godot, a.qa, a.samples, a.tag, a.timeout, a.jobs)
            print(json.dumps({k: rep.get(k) for k in ("passed", "failed_gates", "seconds", "exit_code", "script_errors")}))
            return verify(Path(a.out) / "runs" / a.tag / "REPORT.json")
        if a.cmd == "shots":
            print(shots(Path(a.out), a.godot, a.resolution, a.tag))
            return 0
        return verify(Path(a.report))
    except (ValueError, RuntimeError, OSError, assemble_world.AssemblyRefused) as e:
        print(f"ISLAND PLAY: refused: {e}")
        return 3


if __name__ == "__main__":
    sys.exit(main())
