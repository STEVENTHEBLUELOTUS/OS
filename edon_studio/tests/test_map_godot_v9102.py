"""V9.10.2 map maker: pins on the Godot scripts for the fixes found in the Godot runs (the runs themselves are the
evidence: world.gd --stream-test, --slice-check and --interior-test; these tests stop the same faults coming back
in the text, each one failing on the code before its fix).
"""
import re
from pathlib import Path

GODOT = Path(__file__).resolve().parent.parent / "map_maker" / "godot"


def src(name):
    return (GODOT / name).read_text(encoding="utf-8")


def fn(text, name):
    a = text.find("\nfunc " + name + "(")
    assert a >= 0, name
    b = text.find("\nfunc ", a + 1)
    return text[a + 1:b + 1 if b >= 0 else len(text)]


def const(text, name):
    m = re.search(r"^const %s := ([0-9.]+)" % name, text, re.M)
    assert m, name
    return float(m.group(1))


def test_world_runs_the_interior_test_before_the_other_modes():
    # first run: "--interior-test ponce --shots" fell into the --shots branch and rendered the island instead
    w = src("world.gd")
    i = w.find('if "--interior-test" in args')
    assert i >= 0
    for other in ('"--stream-test" in args', '"--shots" in args', '"--slice-check" in args'):
        assert w.find(other) > i, other


def test_the_trim_reads_each_round5_mesh_back_once_and_one_per_slice():
    # stream test: six read-backs in one slice and the same meshes read again later made 16-17 ms slices on VSJ
    t = fn(src("scan_tile_node.gd"), "trim_to_plate")
    assert t.count("surface_get_arrays(") == 1
    read = t.find("surface_get_arrays(")
    assert "if _over(): await slicer.next()" in t[t.rfind("for k in STREET.size():", 0, read):read]
    assert "mesh_arrays[k] = arr" in t


def test_the_street_check_yields_by_vertices_tested_not_by_items():
    # a tree is 60 vertices: a check every 64 items was 3,840 plate tests between yields (17.7 ms on VSJ's discs)
    s = src("scan_tile_node.gd")
    t = fn(s, "trim_to_plate")
    assert "(item & 63) == 0" not in t
    assert "var step := maxi(1, TEST_STEP / per)" in t and const(s, "TEST_STEP") <= 256


def test_the_plate_mesh_is_built_in_bounded_surfaces():
    s = src("scan_tile_node.gd")
    t = fn(s, "trim_to_plate")
    assert "range(0, pv[s].size(), PLATE_SURFACE_VERTS)" in t and const(s, "PLATE_SURFACE_VERTS") <= 24576


def test_sigmas_scan_file_parse_starts_its_own_slice():
    b = fn(src("scan_tile_node.gd"), "build")
    i = b.find("await preload_textures()")
    j = b.find("scan_tile_sliced(")
    assert 0 <= i < j
    assert "\tawait slicer.next()" in b[i:j]


def test_the_exterior_pass_reuses_the_trims_arrays_and_bounds_its_steps():
    e = src("exterior_v2.gd")
    assert "n.mesh_arrays[0] if n.mesh_arrays.has(0)" in e and "n.mesh_arrays[1] if n.mesh_arrays.has(1)" in e
    assert "n.plate_flat" in e
    assert const(e, "CHUNK_FACES") <= 2048                       # 4096-face shapes: 6-8 ms slices; whole plates 40 ms
    signs = e[e.find("for l in sign_nodes:"):]
    assert signs.split("\n")[1].strip() == "if n._over(): await n.slicer.next()"


def test_the_streamer_compiles_the_exterior_script_at_setup():
    # Ponce's first build: a 17.2 ms slice that loaded exterior_v2.gd inside the build
    t = fn(src("tile_streamer.gd"), "setup")
    assert "load(EXTERIOR_SCRIPT)" in t


def test_interior_lamps_textures_and_blowout_gate():
    c = src("interior_cell.gd")
    assert const(c, "LAMP_ENERGY") <= 0.85                       # first run: 1.6 left 36% of the upstairs render white
    assert "img.generate_mipmaps()" in c and "TEXTURE_FILTER_NEAREST_WITH_MIPMAPS" in c
    assert "camera.environment = environment" in c               # the room's own environment, swapped while black
    t = src("interior_test.gd")
    assert const(t, "WHITE_MAX") <= 0.02
    assert "_white_fraction(img)" in t and '"interior" and moves[1][5] == "world"' in t


def test_pendants_hang_from_the_ceiling():
    # a lamp shade with nothing above it floats; every visible lamp gets a cord up to the ceiling over it
    c = src("interior_cell.gd")
    light = fn(c, "_light")
    assert "if ceiling > p.y:" in light and "ceiling - top" in light
    calls = re.findall(r"^\t_light\((.*)\)$", c, re.M)
    lamps = [x for x in calls if "0.35, Color(0.70, 0.84, 1.0)" not in x]          # window daylight: no fixture
    assert lamps and all(x.rstrip().endswith(("2 * H", "H - WALL")) for x in lamps)
