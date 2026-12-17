"""V9.10 map maker: scan tiles at Boriken-island anchors (map_maker/boriken_anchors.py), the world project
assembler (map_maker/assemble_world.py) and the mipmap audit (map_maker/mipmap_audit.py). Godot's own stream test (world.gd --stream-test) runs in the evidence.

The island and scan files here are small stand-ins with the same fields as Sigma's (boriken_real.json from round 2,
*_scan.json from round 5); they test the arithmetic and the refusals, not Sigma's data.
"""
import hashlib
import json
import math
import re
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "map_maker"))
import assemble_world as aw  # noqa: E402
import boriken_anchors as ba  # noqa: E402
import mipmap_audit as ma  # noqa: E402


def plane(x, z):
    return 10.0 + 0.002 * x - 0.001 * z


def island_fixture():
    x0, _ = ba.project(ba.LONW, ba.LATN)
    x1, _ = ba.project(ba.LONE, ba.LATN)
    _, z0 = ba.project(ba.LONW, ba.LATN)
    _, z1 = ba.project(ba.LONW, ba.LATS)
    verts = []
    for j in range(ba.TERRAIN_NZ):
        for i in range(ba.TERRAIN_NX):
            x = x0 + (x1 - x0) * i / (ba.TERRAIN_NX - 1)
            z = z0 + (z1 - z0) * j / (ba.TERRAIN_NZ - 1)
            verts.append([x, plane(x, z), z])
    cities = []
    for name, (lon, lat) in {"San Juan": (-66.106, 18.466), "Ponce": (-66.614, 18.011), "Mayagüez": (-67.14, 18.2)}.items():
        x, z = ba.project(lon, lat)
        cities.append({"name": name, "lonlat": [lon, lat], "pos": [round(x, 1), round(z, 1)], "kind": "city"})
    return {"cities": cities, "terrain": {"verts": verts}, "buildings": [], "trees": [], "extra_trees": [], "rocks": [],
            "lamps": [], "tile": {"anchor": [2120.2, -1629.1], "scale": 0.5, "base_y": 30.0,
                                  "prisms": [{"color": [0.8, 0.7, 0.6], "tris": []}, {"color": [0.5, 0.5, 0.5], "tris": []},
                                             {"color": [0.8, 0.7, 0.6], "tris": []}]}}


def scan_fixture(name):
    g = ba.TILES[name]["ground"]
    return {"ground": list(g), "buildings": [{"poly": [[-5, -5], [5, -5], [5, 5], [-5, 5]], "h": 10.0},
                                             {"poly": [[20, 20], [30, 20], [30, 28]], "h": 6.0}],
            "roads": [{"pts": [[-40, 0], [40, 0]], "kind": "residential"}]}


def write_inputs(root: Path, island=None, scans=None):
    root.mkdir(parents=True, exist_ok=True)
    (root / "scan").mkdir(exist_ok=True)
    ip = root / "boriken_real.json"
    ip.write_text(json.dumps(island or island_fixture()), encoding="utf-8")
    for n in ba.TILES:
        (root / "scan" / f"{n}_scan.json").write_text(json.dumps((scans or {}).get(n, scan_fixture(n))), encoding="utf-8")
    return ip, root / "scan"


@pytest.fixture()
def inputs(tmp_path):
    return write_inputs(tmp_path / "in")


# ---- anchors ----

def test_anchor_is_the_island_projection_of_the_box_centre(inputs):
    rep = ba.anchors(*inputs)
    for name, t in ba.TILES.items():
        lon1, lat1, lon2, lat2 = t["bbox"]
        ax, az = ba.project((lon1 + lon2) / 2, (lat1 + lat2) / 2)
        a = rep["tiles"][name]
        assert a["anchor"] == [round(ax, 2), round(az, 2)]
        assert a["ground_y"] == pytest.approx(plane(ax, az), abs=0.006)        # bilinear on a plane is the plane
        assert a["tile_origin_y"] == pytest.approx(a["ground_y"] + 0.5, abs=0.011)
        assert a["floor_y"] == pytest.approx(a["ground_y"] - 0.5, abs=0.011)
        sw, sd = a["footprint_size"]
        assert a["r_show"] == pytest.approx(0.5 * math.hypot(sw, sd), abs=0.06)
        assert a["r_load"] == pytest.approx(a["r_show"] + 400, abs=0.06) and a["r_unload"] == pytest.approx(a["r_load"] + 200, abs=0.06)
        assert (a["scan_buildings"], a["scan_roads"]) == (2, 1)
    assert rep["projection"]["cities_checked"] == 3 and rep["projection"]["worst_difference"] <= 0.05
    # round 5 builds at 0.25: the tile node is not scaled at 0.25, and scales with the tile scale otherwise
    assert rep["tiles"]["vsj"]["node_scale"] == 1.0
    assert ba.anchors(*inputs, tile_scale=0.2)["tiles"]["vsj"]["node_scale"] == pytest.approx(0.8)


def test_projection_must_reproduce_the_islands_cities(tmp_path):
    isl = island_fixture()
    isl["cities"][1]["pos"][0] += 0.2
    ip, sd = write_inputs(tmp_path / "in", island=isl)
    with pytest.raises(ba.AnchorRefused, match="does not reproduce"):
        ba.anchors(ip, sd)
    assert ba.main([str(ip), str(sd), str(tmp_path / "a.json")]) == 3
    assert not (tmp_path / "a.json").exists()


def test_ground_size_must_match_round_5(tmp_path):
    bad = scan_fixture("ponce")
    bad["ground"] = [130.0, 110.6]
    ip, sd = write_inputs(tmp_path / "in", scans={"ponce": bad})
    with pytest.raises(ba.AnchorRefused, match="ponce"):
        ba.anchors(ip, sd)


def test_island_instances_over_the_tile_and_above_its_floor(tmp_path):
    rep0 = ba.anchors(*write_inputs(tmp_path / "a"))
    t = rep0["tiles"]["ponce"]
    ax, az = t["anchor"]
    f, fl = t["footprint_tile"], t["floor_y"]
    isl = island_fixture()
    isl["buildings"] = [[ax, fl, az, 10, 4, 10, 0.3, [0.5, 0.5, 0.5]],              # top fl + 2: hidden
                        [ax + 5, fl - 3, az, 10, 4, 10, 0.0, [0.5, 0.5, 0.5]],      # top fl - 1: under the tile already
                        [f[2] + 1, fl, az, 10, 40, 10, 0.0, [0.5, 0.5, 0.5]]]       # centre just outside
    isl["trees"] = [[ax, fl - 30, az, 9.0, 0]]                                       # top fl - 30 + 9 + 10.35: under
    isl["extra_trees"] = [[ax, fl - 20, az, 9.0, 1]]                                 # top fl - 20 + 9 + 11.25: over
    isl["lamps"] = [[ax, fl - 16.5, az], [ax, fl - 17.5, az]]                         # tops fl + 0.5 / fl - 0.5
    isl["rocks"] = [[f[0], fl, f[1], 3.0, 0.0]]                                      # on the corner: inside
    rep = ba.anchors(*write_inputs(tmp_path / "b", island=isl))
    p = rep["tiles"]["ponce"]
    assert p["island_instances_over"] == {"buildings": 2, "trees": 2, "rocks": 1, "lamps": 2}
    assert p["island_instances_hidden"] == {"buildings": 1, "trees": 1, "rocks": 1, "lamps": 1}
    assert p["island_buildings_over"] == [0, 1]                                      # centre inside, by index
    assert rep["tiles"]["mayaguez"]["island_instances_over"] == {"buildings": 0, "trees": 0, "rocks": 0, "lamps": 0}


def test_inset_hidden_when_its_plane_overlaps_not_only_when_its_anchor_is_inside(inputs):
    """Santurce's footprint covers the round-11 inset's east side while the inset's anchor lies outside it: before
    V9.10 shipped, the rule was 'anchor inside', which left the inset's ground plane (at base_y - 1 = 29, above the
    Santurce tile) drawn over the tile."""
    rep = ba.anchors(*inputs)
    emb = rep["round11_embed"]
    assert emb["plane_size"] == 575.0 and emb["rect"] == [1832.7, -1916.6, 2407.7, -1341.6]
    assert emb["prisms"] == 3 and emb["colour_groups"] == 2
    s = rep["tiles"]["santurce"]
    assert not ba._inside(s["footprint_tile"], *emb["anchor"])
    assert s["hides_round11_embed"] is True
    assert rep["tiles"]["vsj"]["hides_round11_embed"] is True
    assert rep["tiles"]["ponce"]["hides_round11_embed"] is False and rep["tiles"]["mayaguez"]["hides_round11_embed"] is False


def test_overlapping_tiles_are_exclusive_until_the_scale_that_separates_them(inputs):
    rep = ba.anchors(*inputs)
    pairs = {tuple(p["tiles"]): p for p in rep["exclusive_pairs"]}
    assert set(pairs) == {("vsj", "santurce")}
    fit = pairs[("vsj", "santurce")]["largest_scale_without_overlap"]
    assert 0.14 < fit < 0.15
    assert ba.anchors(*inputs, tile_scale=fit - 1e-4)["exclusive_pairs"] == []
    assert [p["tiles"] for p in ba.anchors(*inputs, tile_scale=fit + 1e-3)["exclusive_pairs"]] == [["vsj", "santurce"]]


def test_terrain_under_the_footprint_and_input_hashes(inputs):
    rep = ba.anchors(*inputs)
    isl = json.loads(Path(inputs[0]).read_text(encoding="utf-8"))
    for name, t in rep["tiles"].items():
        ys = [v[1] for v in isl["terrain"]["verts"] if ba._inside(t["footprint_tile"], v[0], v[2])]
        assert t["terrain_under_footprint"] == {"vertices": len(ys), "min_y": min(ys), "max_y": max(ys)}
    assert rep["inputs_sha256"]["boriken_real.json"] == hashlib.sha256(Path(inputs[0]).read_bytes()).hexdigest()
    assert set(rep["inputs_sha256"]) == {"boriken_real.json"} | {f"{n}_scan.json" for n in ba.TILES}


def test_cli_exit_codes(inputs, tmp_path):
    ip, sd = inputs
    out = tmp_path / "anchors.json"
    assert ba.main([str(ip), str(sd), str(out)]) == 0
    # V9.10.1: the CLI default is the trimmed plate (Steven 12-16); --plate rect writes V9.10's anchors
    assert json.loads(out.read_text(encoding="utf-8"))["format"] == "edon-boriken-anchors/2"
    assert ba.main([str(ip), str(sd), str(out), "--plate", "rect"]) == 0
    assert json.loads(out.read_text(encoding="utf-8")) == json.loads(json.dumps(ba.anchors(ip, sd)))
    assert json.loads(out.read_text(encoding="utf-8"))["format"] == "edon-boriken-anchors/1"
    assert ba.main([str(ip), str(sd), str(out), "--plate", "round"]) == 2
    assert ba.main([str(ip), str(sd)]) == 2
    assert ba.main([str(ip), str(sd), str(out), "--tile-scale", "2"]) == 2
    (sd / "ponce_scan.json").unlink()
    assert ba.main([str(ip), str(sd), str(out)]) == 3


# ---- the world project assembler ----

def import_text(src, uid, mip=True):
    cache = f"{src.rsplit('/', 1)[1]}-{hashlib.md5(src.encode()).hexdigest()}"
    return (f'[remap]\n\nimporter="texture"\ntype="CompressedTexture2D"\nuid="{uid}"\n'
            f'path="res://.godot/imported/{cache}.ctex"\nmetadata={{\n"vram_texture": false\n}}\n\n[deps]\n\n'
            f'source_file="{src}"\ndest_files=["res://.godot/imported/{cache}.ctex"]\n\n[params]\n\n'
            f'compress/mode=0\nmipmaps/generate={"true" if mip else "false"}\nmipmaps/limit=-1\n')


ISLAND_GD = ('extends Node3D\nfunc _ready():\n\tvar data=JSON.parse_string(FileAccess.get_file_as_string('
             '"res://data/boriken_real.json"))\n\tvar t=load("res://textures/sand.png")\n'
             '\tget_viewport().get_texture().get_image().save_png("res://renders/x.png")\n')


@pytest.fixture()
def projects(tmp_path):
    ip, sd = write_inputs(tmp_path / "in")
    r5, r2 = tmp_path / "round5", tmp_path / "round2"
    for d in ("scripts", "data", "textures"):
        (r5 / d).mkdir(parents=True)
        (r2 / d).mkdir(parents=True)
    (r5 / "scripts" / "main.gd").write_text("extends Node3D\n# round 5\n", encoding="utf-8")
    for n in ba.TILES:
        (r5 / "data" / f"{n}_scan.json").write_bytes((sd / f"{n}_scan.json").read_bytes())
    (r5 / "textures" / "sand.png").write_bytes(b"\x89PNG round5 sand")
    (r5 / "textures" / "sand.png.import").write_text(import_text("res://textures/sand.png", "uid://r5sand"), encoding="utf-8")
    (r5 / "project.godot").write_text("\n".join(aw.RENDER_LINES) + "\n", encoding="utf-8")
    (r2 / "scripts" / "boriken.gd").write_text(ISLAND_GD, encoding="utf-8")
    (r2 / "data" / "boriken_real.json").write_bytes(Path(ip).read_bytes())
    (r2 / "textures" / "sand.png").write_bytes(b"\x89PNG island sand, other bytes")
    (r2 / "textures" / "sand.png.import").write_text(import_text("res://textures/sand.png", "uid://r2sand"), encoding="utf-8")
    anchors = tmp_path / "anchors.json"
    assert ba.main([str(ip), str(sd), str(anchors)]) == 0
    godot = tmp_path / "godot"
    godot.mkdir()
    for s in aw.OWN_SCRIPTS:
        (godot / s).write_text(f"# {s}\n", encoding="utf-8")
    return {"r5": r5, "r2": r2, "anchors": anchors, "godot": godot, "out": tmp_path / "world"}


def build(p, **kw):
    return aw.build(p["r5"], p["r2"], p["anchors"], p["out"], godot_dir=p["godot"], **kw)


def test_build_copies_bytes_and_moves_the_island_under_its_own_folder(projects):
    p = projects
    prov = build(p)
    out = p["out"]
    gd = (out / "island" / "boriken_island.gd").read_text(encoding="utf-8")
    assert "res://island/data/boriken_real.json" in gd and "res://island/textures/sand.png" in gd
    assert "res://island/renders/x.png" in gd and "res://data/" not in gd and "res://textures/" not in gd
    assert gd.replace("res://island/", "res://") == ISLAND_GD
    imp = (out / "island" / "textures" / "sand.png.import").read_text(encoding="utf-8")
    new_cache = "sand.png-" + hashlib.md5(b"res://island/textures/sand.png").hexdigest()
    assert 'source_file="res://island/textures/sand.png"' in imp and imp.count(new_cache) == 2
    assert 'uid="uid://r2sand"' in imp and "mipmaps/generate=true" in imp
    # both sand.png files are kept, each with its own bytes
    assert (out / "textures" / "sand.png").read_bytes() == b"\x89PNG round5 sand"
    assert (out / "island" / "textures" / "sand.png").read_bytes() == b"\x89PNG island sand, other bytes"
    assert (out / "textures" / "sand.png.import").read_bytes() == (p["r5"] / "textures" / "sand.png.import").read_bytes()
    assert (out / "data" / "anchors.json").read_bytes() == p["anchors"].read_bytes()
    assert (out / "scenes" / "world.tscn").is_file() and 'run/main_scene="res://scenes/world.tscn"' in (out / "project.godot").read_text()
    rows = {f["path"]: f for f in prov["files"]}
    assert {k for k, f in rows.items() if f["rewritten"]} == {"island/boriken_island.gd", "island/textures/sand.png.import"}
    for path, f in rows.items():
        assert hashlib.sha256((out / path).read_bytes()).hexdigest() == f["sha256"]
    assert json.loads((out / "PROVENANCE.json").read_text(encoding="utf-8"))["counts"]["files"] == len(rows)
    assert aw.main(["build", str(p["r5"]), str(p["r2"]), str(p["anchors"]), str(out)]) == 3      # out not empty


def test_refuses_an_import_without_mipmaps(projects):
    p = projects
    (p["r2"] / "textures" / "sand.png.import").write_text(import_text("res://textures/sand.png", "uid://r2sand", mip=False))
    with pytest.raises(aw.AssemblyRefused, match="mipmaps"):
        build(p)
    assert not p["out"].exists()


def test_refuses_a_texture_without_import(projects):
    p = projects
    (p["r5"] / "textures" / "grass.png").write_bytes(b"\x89PNG")
    with pytest.raises(aw.AssemblyRefused, match="no .import"):
        build(p)


def test_refuses_two_imports_with_one_uid(projects):
    p = projects
    (p["r2"] / "textures" / "sand.png.import").write_text(import_text("res://textures/sand.png", "uid://r5sand"))
    with pytest.raises(aw.AssemblyRefused, match="uid"):
        build(p)


def test_refuses_anchors_made_from_other_files(projects):
    p = projects
    scan = p["r5"] / "data" / "ponce_scan.json"
    scan.write_text(scan.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    with pytest.raises(aw.AssemblyRefused, match="ponce_scan.json"):
        build(p)


def test_refuses_an_island_script_with_other_project_paths(projects):
    p = projects
    (p["r2"] / "scripts" / "boriken.gd").write_text(ISLAND_GD + 'var s=load("res://scenes/x.tscn")\n')
    with pytest.raises(aw.AssemblyRefused, match="other project paths"):
        build(p)


def test_verify_after_import(projects):
    p = projects
    build(p)
    out = p["out"]
    rep = aw.verify(out)
    assert rep["textures"] == 2 and len(rep["problems"]) == 2                  # nothing imported yet
    for imp in list(out.glob("textures/*.import")) + list(out.glob("island/textures/*.import")):
        for d in re.findall(r'"res://(\.godot/imported/[^"]+)"', imp.read_text(encoding="utf-8")):
            (out / d).parent.mkdir(parents=True, exist_ok=True)
            (out / d).write_bytes(b"ctex")
    assert aw.verify(out) == {"textures": 2, "problems": []}
    assert aw.main(["verify", str(out)]) == 0
    imp = out / "island" / "textures" / "sand.png.import"
    imp.write_text(imp.read_text(encoding="utf-8").replace("mipmaps/generate=true", "mipmaps/generate=false"))
    assert aw.main(["verify", str(out)]) == 3


# ---- the mipmap audit (Sigma's rule: verify mipmaps on every texture import, default-false trap) ----

def small_project(root, mips):
    (root / "textures").mkdir(parents=True)
    (root / "renders").mkdir()
    for k, mip in enumerate(mips):
        name = f"t{k}.png"
        (root / "textures" / name).write_bytes(b"png")
        (root / "textures" / (name + ".import")).write_text(import_text(f"res://textures/{name}", f"uid://t{k}", mip=mip))
    (root / "renders" / "shot.png").write_bytes(b"png")
    (root / "renders" / "shot.png.import").write_text(import_text("res://renders/shot.png", "uid://shot", mip=False))
    (root / "car.glb.import").write_text('[remap]\n\nimporter="scene"\n')               # not a texture
    (root / ".godot" / "imported").mkdir(parents=True)
    (root / ".godot" / "imported" / "x.import").write_text('importer="texture"\nmipmaps/generate=false\n')
    return root


def test_mipmap_audit_finds_the_default_false_trap(tmp_path):
    proj = small_project(tmp_path / "p", [True, False])
    rep = ma.audit(proj)
    assert rep["texture_imports"] == 3 and rep["with_mipmaps"] == 1
    assert rep["without_mipmaps"] == ["renders/shot.png.import", "textures/t1.png.import"] and not rep["pass"]
    assert ma.main([str(proj)]) == 3
    rep2 = ma.audit(proj, skip=["renders"])
    assert rep2["without_mipmaps"] == ["textures/t1.png.import"] and rep2["skipped"]["texture_imports"] == 1
    assert ma.main([str(small_project(tmp_path / "q", [True, True])), "--skip", "renders"]) == 0
    assert ma.main([str(small_project(tmp_path / "r", [True, True]))]) == 3              # its screenshot import
    assert ma.main([]) == 2 and ma.main([str(proj), "--skip"]) == 2


def test_mipmap_fix_copy_changes_only_the_mipmap_line_and_leaves_the_original(tmp_path):
    proj = small_project(tmp_path / "p", [True, False])
    before = {p: p.read_bytes() for p in proj.rglob("*") if p.is_file()}
    out = tmp_path / "fixed"
    rep = ma.fix_copy(proj, out, skip=["renders"])
    assert [c["import"] for c in rep["changed"]] == ["textures/t1.png.import"] and rep["copy_audit_pass"]
    assert {p: p.read_bytes() for p in proj.rglob("*") if p.is_file()} == before
    assert not (out / ".godot").exists()
    a = (proj / "textures" / "t1.png.import").read_text().splitlines()
    b = (out / "textures" / "t1.png.import").read_text().splitlines()
    assert [(x, y) for x, y in zip(a, b) if x != y] == [("mipmaps/generate=false", "mipmaps/generate=true")]
    assert (out / "renders" / "shot.png.import").read_bytes() == (proj / "renders" / "shot.png.import").read_bytes()
    assert (out / "textures" / "t0.png.import").read_bytes() == (proj / "textures" / "t0.png.import").read_bytes()
    assert ma.main([str(proj), "--fix-copy", str(out)]) == 3                              # out not empty
    fixed = ma.fix_text('[remap]\n\nimporter="texture"\n\n[params]\n\ncompress/mode=0\n')
    assert "\n[params]\n\nmipmaps/generate=true\n" in fixed
