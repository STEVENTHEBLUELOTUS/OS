"""Assemble the V9.10 world project: Sigma's round-2 Boriken island + Sigma's round-5 scan tiles + the tile streamer.

    python3 -I edon_studio/map_maker/assemble_world.py build ROUND5_PROJECT ROUND2_PROJECT ANCHORS_JSON OUT_DIR
    python3 -I edon_studio/map_maker/assemble_world.py verify OUT_DIR       # after `godot --headless --import`

build copies, byte for byte:
- from round 5 (VC/SA graphics 5, 2026-12-16): scripts/main.gd, data/{vsj,santurce,ponce,mayaguez}_scan.json and every
  file in textures/ (each image with its .import);
- from round 2 (Boriken real, 2026-12-15), under island/: data/boriken_real.json and every file in textures/, and
  scripts/boriken.gd as island/boriken_island.gd. The island script and the island .import files are the only
  rewritten files: their res://data/, res://textures/ and res://renders/ paths move under res://island/ (the two
  rounds ship different leaf_canopy.png, roof_tile.png and sand.png under the same names), the imports' cache names
  follow (Godot names them <file>-<md5 of the res:// path>), and nothing else changes (checked by undoing the rewrite);
- this folder's godot/ scripts (scan_tile_node.gd, tile_streamer.gd, world.gd) and the anchors JSON as data/anchors.json,
  which must have been made from the same island and scan files (boriken_anchors.py records their SHA-256);
then writes scenes/world.tscn, project.godot (round 5's display and render settings, main scene world.tscn) and
PROVENANCE.json (SHA-256 of every file, where it came from, whether it was rewritten).

Refused (exit 3): OUT_DIR exists and is not empty, a source file is missing, a texture has no .import or its import
does not generate mipmaps (Godot's default is false), two imports share a uid, the anchors were made from other files,
or a rewrite changed more than its paths. verify (exit 0 / 3): every texture's .import generates mipmaps and the
cached file it names exists.
Data: (c) OpenStreetMap contributors (ODbL); USGS 3DEP/NAIP (public domain). No Google data.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

TILES = ("vsj", "santurce", "ponce", "mayaguez")
OWN_SCRIPTS = ("scan_tile_node.gd", "tile_streamer.gd", "world.gd", "exterior_v2.gd", "interior_cell.gd",
               "interior_test.gd")   # the last three: V9.10.2
ISLAND_PATHS = ("data/", "textures/", "renders/")
GODOT_DIR = Path(__file__).resolve().parent / "godot"

PROJECT_GODOT = """; Engine configuration file (written by edon_studio/map_maker/assemble_world.py).
; Display and render settings as Sigma's round-5 and round-2 projects.

config_version=5

[application]

config/name="Edon Boriken World V9.10 (island + streamed scan tiles)"
run/main_scene="res://scenes/world.tscn"
config/features=PackedStringArray("4.4", "GL Compatibility")

[display]

window/size/viewport_width=1920
window/size/viewport_height=1080

[rendering]

renderer/rendering_method="gl_compatibility"
renderer/rendering_method.mobile="gl_compatibility"
textures/vram_compression/import_etc2_astc=true
anti_aliasing/quality/msaa_3d=2
"""

WORLD_TSCN = """[gd_scene load_steps=2 format=3]

[ext_resource type="Script" path="res://scripts/world.gd" id="1"]

[node name="World" type="Node3D"]
script = ExtResource("1")
"""

RENDER_LINES = ('renderer/rendering_method="gl_compatibility"', 'anti_aliasing/quality/msaa_3d=2',
                'window/size/viewport_width=1920', 'window/size/viewport_height=1080')


class AssemblyRefused(ValueError):
    pass


def sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def godot_md5(res_path: str) -> str:
    """Godot's import cache name suffix: md5 of the source's res:// path."""
    return hashlib.md5(res_path.encode("utf-8")).hexdigest()


def namespace_script(text: str) -> str:
    """Move the island script's res:// paths under res://island/; refuse anything else or any other change."""
    if "res://island/" in text:
        raise AssemblyRefused("the island script already refers to res://island/")
    out = text
    for p in ISLAND_PATHS:
        out = out.replace("res://" + p, "res://island/" + p)
    stray = sorted(set(re.findall(r"res://(?!island/)[\w./-]*", out)))
    if stray:
        raise AssemblyRefused(f"the island script refers to other project paths: {stray}")
    back = out
    for p in ISLAND_PATHS:
        back = back.replace("res://island/" + p, "res://" + p)
    if back != text:
        raise AssemblyRefused("the island script rewrite changed more than its paths")
    return out


def namespace_import(text: str, image: str) -> str:
    """An island texture's .import under res://island/textures/: source path and cache names; nothing else."""
    old_src, new_src = f"res://textures/{image}", f"res://island/textures/{image}"
    old_cache, new_cache = f"{image}-{godot_md5(old_src)}", f"{image}-{godot_md5(new_src)}"
    if f'source_file="{old_src}"' not in text:
        raise AssemblyRefused(f"{image}.import does not name {old_src} as its source")
    out = text.replace(f'"{old_src}"', f'"{new_src}"').replace(old_cache, new_cache)
    if out.replace(f'"{new_src}"', f'"{old_src}"').replace(new_cache, old_cache) != text:
        raise AssemblyRefused(f"{image}.import rewrite changed more than its paths")
    return out


def check_import(text: str, where: str) -> str:
    """Refuse an import that does not generate mipmaps (Sigma's default-false trap); return its uid ('' if none)."""
    if not re.search(r"^mipmaps/generate=true$", text, re.M):
        raise AssemblyRefused(f"{where} does not generate mipmaps (mipmaps/generate=true is required)")
    m = re.search(r'^uid="(uid://[^"]+)"$', text, re.M)
    return m.group(1) if m else ""


def _need(p: Path) -> Path:
    if not p.is_file():
        raise AssemblyRefused(f"{p} is missing")
    return p


def build(round5: Path, round2: Path, anchors_json: Path, out: Path, godot_dir: Path = GODOT_DIR) -> dict:
    round5, round2, anchors_json, out = Path(round5), Path(round2), Path(anchors_json), Path(out)
    if out.exists() and any(out.iterdir()):
        raise AssemblyRefused(f"{out} exists and is not empty")
    plan = []                                    # (dest relative path, bytes, from, rewritten)

    def take(src: Path, dest: str, origin: str, rewrite=None):
        b = _need(src).read_bytes()
        if rewrite is None:
            plan.append((dest, b, origin, False))
        else:
            nb = rewrite(b.decode("utf-8")).encode("utf-8")
            plan.append((dest, nb, origin, nb != b))

    take(round5 / "scripts" / "main.gd", "scripts/main.gd", "round5:scripts/main.gd")
    for t in TILES:
        take(round5 / "data" / f"{t}_scan.json", f"data/{t}_scan.json", f"round5:data/{t}_scan.json")
    take(round2 / "data" / "boriken_real.json", "island/data/boriken_real.json", "round2:data/boriken_real.json")
    take(round2 / "scripts" / "boriken.gd", "island/boriken_island.gd", "round2:scripts/boriken.gd", namespace_script)
    uids = {}
    for side, root, dest_root in (("round5", round5, "textures"), ("round2", round2, "island/textures")):
        tex = root / "textures"
        if not tex.is_dir():
            raise AssemblyRefused(f"{tex} is missing")
        files = sorted(p for p in tex.iterdir() if p.is_file())
        names = {p.name for p in files}
        for p in files:
            if p.suffix == ".import":
                image = p.name[:-len(".import")]
                if image not in names:
                    raise AssemblyRefused(f"{p} imports {image}, which is missing")
                uid = check_import(p.read_text(encoding="utf-8"), f"{side}:textures/{p.name}")
                if uid:
                    if uid in uids:
                        raise AssemblyRefused(f"{side}:textures/{p.name} has uid {uid}, as {uids[uid]} does")
                    uids[uid] = f"{side}:textures/{p.name}"
                rw = None if side == "round5" else (lambda s, i=image: namespace_import(s, i))
                take(p, f"{dest_root}/{p.name}", f"{side}:textures/{p.name}", rw)
            else:
                if p.name + ".import" not in names:
                    raise AssemblyRefused(f"{side}:textures/{p.name} has no .import (Godot would import it without mipmaps)")
                take(p, f"{dest_root}/{p.name}", f"{side}:textures/{p.name}")
    for s in OWN_SCRIPTS:
        take(Path(godot_dir) / s, f"scripts/{s}", f"edon:map_maker/godot/{s}")
    anchors = json.loads(_need(anchors_json).read_text(encoding="utf-8"))
    have = {Path(d).name: sha256(b) for d, b, _, rw in plan if d.endswith(".json") and not rw}
    for name, digest in anchors.get("inputs_sha256", {}).items():
        if have.get(name) != digest:
            raise AssemblyRefused(f"the anchors were made from another {name} (sha256 {digest[:12]}..., "
                                  f"assembling {str(have.get(name))[:12]}...)")
    if set(anchors.get("inputs_sha256", {})) != {"boriken_real.json"} | {f"{t}_scan.json" for t in TILES}:
        raise AssemblyRefused("the anchors do not record the island and the four scan files")
    take(anchors_json, "data/anchors.json", "edon:anchors (boriken_anchors.py)")
    p5 = (round5 / "project.godot").read_text(encoding="utf-8") if (round5 / "project.godot").is_file() else ""
    if p5 and not all(line in p5.splitlines() for line in RENDER_LINES):
        raise AssemblyRefused("round 5's project.godot has other display/render settings than the world project")
    plan.append(("project.godot", PROJECT_GODOT.encode(), "generated", False))
    plan.append(("scenes/world.tscn", WORLD_TSCN.encode(), "generated", False))
    out.mkdir(parents=True, exist_ok=True)
    files = []
    for dest, b, origin, rw in plan:
        p = out / dest
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b)
        files.append({"path": dest, "sha256": sha256(b), "bytes": len(b), "from": origin, "rewritten": rw})
    prov = {"format": "edon-world-provenance/1", "inputs": {"round5": str(round5), "round2": str(round2),
                                                           "anchors": str(anchors_json)},
            "anchors_inputs_sha256": anchors.get("inputs_sha256", {}), "files": files,
            "counts": {"files": len(files), "rewritten": sum(f["rewritten"] for f in files),
                       "round5_textures": sum(f["from"].startswith("round5:textures/") and not f["path"].endswith(".import") for f in files),
                       "island_textures": sum(f["from"].startswith("round2:textures/") and not f["path"].endswith(".import") for f in files)},
            "attribution": "(c) OpenStreetMap contributors (ODbL); USGS 3DEP/NAIP public domain; no Google data"}
    (out / "PROVENANCE.json").write_text(json.dumps(prov, indent=1), encoding="utf-8")
    return prov


def verify(project: Path) -> dict:
    """After Godot's import: each texture's .import generates mipmaps and the cache files it names exist."""
    project = Path(project)
    rows, bad = 0, []
    for tex in (project / "textures", project / "island" / "textures"):
        for p in sorted(tex.glob("*")) if tex.is_dir() else []:
            if p.suffix == ".import" or not p.is_file():
                continue
            rows += 1
            imp = p.with_name(p.name + ".import")
            if not imp.is_file():
                bad.append(f"{p.relative_to(project)}: no .import")
                continue
            text = imp.read_text(encoding="utf-8")
            try:
                check_import(text, str(imp.relative_to(project)))
            except AssemblyRefused as e:
                bad.append(str(e))
                continue
            m = re.search(r"^dest_files=\[(.*)\]$", text, re.M)
            dests = re.findall(r'"res://([^"]+)"', m.group(1)) if m else []
            if not dests or any(not (project / d).is_file() for d in dests):
                bad.append(f"{imp.relative_to(project)}: imported file missing ({dests})")
    return {"textures": rows, "problems": bad}


def set_anchors(project: Path, anchors_json: Path) -> dict:
    """V9.10.2: put new anchors (boriken_anchors.py --street, made after a street dump from this project) in an
    assembled project. Refused unless they were made from the same island and scan files the project holds; the
    provenance keeps the replaced file's SHA-256."""
    project, anchors_json = Path(project), Path(anchors_json)
    prov_p = _need(project / "PROVENANCE.json")
    prov = json.loads(prov_p.read_text(encoding="utf-8"))
    new = _need(anchors_json).read_bytes()
    a = json.loads(new)
    if a.get("inputs_sha256", {}) != prov.get("anchors_inputs_sha256"):
        raise AssemblyRefused("the new anchors were made from other island or scan files than this project's")
    rows = [f for f in prov["files"] if f["path"] == "data/anchors.json"]
    if len(rows) != 1:
        raise AssemblyRefused("the project's provenance has no single data/anchors.json entry")
    old = (project / "data" / "anchors.json").read_bytes()
    if sha256(old) != rows[0]["sha256"]:
        raise AssemblyRefused("data/anchors.json is not the file the provenance records")
    (project / "data" / "anchors.json").write_bytes(new)
    prov.setdefault("anchors_replaced", []).append({"old_sha256": sha256(old), "new_sha256": sha256(new),
                                                     "from": str(anchors_json)})
    streets = [t["plate"]["street"] for t in (a.get("tiles") or {}).values()     # boriken_anchors: tiles[name]["plate"]["street"]
               if isinstance(t, dict) and isinstance(t.get("plate"), dict) and isinstance(t["plate"].get("street"), dict)]
    clips = sorted({st["water_clip"].get("mode") for st in streets if isinstance(st.get("water_clip"), dict)})
    how = "boriken_anchors.py" + (" --street" if streets else "") + (f" --water-clip {'/'.join(map(str, clips))}" if clips else "")
    rows[0].update({"sha256": sha256(new), "bytes": len(new),          # a rollback to the first pass's anchors is no --street
                    "from": f"edon:anchors ({how})"})
    prov["inputs"]["anchors"] = str(anchors_json)
    prov_p.write_text(json.dumps(prov, indent=1), encoding="utf-8")
    return prov


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    for name in ("round5", "round2", "anchors", "out"):
        b.add_argument(name)
    v = sub.add_parser("verify")
    v.add_argument("project")
    n = sub.add_parser("anchors", help="replace an assembled project's anchors (same island and scan files)")
    n.add_argument("project")
    n.add_argument("anchors")
    try:
        a = ap.parse_args(argv)
    except SystemExit as e:
        return 2 if e.code else 0
    if a.cmd == "build":
        try:
            prov = build(Path(a.round5), Path(a.round2), Path(a.anchors), Path(a.out))
        except AssemblyRefused as e:
            print(f"ASSEMBLE REFUSED: {e}")
            return 3
        c = prov["counts"]
        print(f"ASSEMBLED {a.out}: {c['files']} files, {c['rewritten']} rewritten (island paths only), "
              f"{c['round5_textures']} round-5 and {c['island_textures']} island textures, every import with mipmaps")
        return 0
    if a.cmd == "anchors":
        try:
            set_anchors(Path(a.project), Path(a.anchors))
        except AssemblyRefused as e:
            print(f"ANCHORS REFUSED: {e}")
            return 3
        print(f"ANCHORS SET {a.project}/data/anchors.json from {a.anchors}")
        return 0
    rep = verify(Path(a.project))
    for p in rep["problems"]:
        print(f"VERIFY PROBLEM {p}")
    print(f"VERIFY {'PASS' if not rep['problems'] else 'FAIL'}: {rep['textures']} textures, {len(rep['problems'])} problems")
    return 0 if not rep["problems"] else 3


if __name__ == "__main__":
    sys.exit(main())
