"""V9.10.2 exterior close-out (Steven 12-19): pins on exterior_v2.gd and interior_test.gd for the door size, the
parapets and the road-hash yields. The Godot runs are the evidence (world.gd --stream-test, --slice-check,
--interior-test ponce --shots); each test here fails on the first pass's scripts (759382a).
"""
import re
from pathlib import Path

GODOT = Path(__file__).resolve().parent.parent / "map_maker" / "godot"
HERO_H = 0.45          # Sigma's playtest hero, 1.802 m at 1 unit = 4 m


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


def test_the_exterior_door_is_the_interior_cells_door():
    # first pass: 0.5 x 0.9 units (2.0 x 3.6 m), twice the hero's height; the cell's door is 0.35 x 0.55
    ext, cell = src("exterior_v2.gd"), src("interior_cell.gd")
    assert const(ext, "DOOR_W") == const(cell, "DOOR_W")
    assert const(ext, "DOOR_H") == const(cell, "DOOR_H")
    assert HERO_H < const(ext, "DOOR_H") <= 1.3 * HERO_H


def test_the_portal_takes_the_doors_own_size():
    t = src("interior_test.gd")
    assert "Portal.new(Vector3(0.5, 0.9, 0.3))" not in t
    assert "Portal.new(Vector3(float(door.w), float(door.h), 0.3))" in t
    assert '"h": h, "w": DOOR_W' in fn(src("exterior_v2.gd"), "run")


def test_every_roof_edge_gets_a_parapet():
    ext = src("exterior_v2.gd")
    run = fn(ext, "run")
    loop = run[run.find("for b in blds:"):run.find('_phase(n, "ext_walls_mesh")') if '_phase(n, "ext_walls_mesh")' in run
               else run.find("walls.mesh = wm")]
    assert "_parapet(par_v, par_n, par_c, par_u, pts, top, tint, col, row)" in loop
    assert const(ext, "PARAPET_H") > 0 and 0 < const(ext, "PARAPET_T") < const(ext, "PARAPET_H")
    p = fn(ext, "_parapet")
    assert "for v in [a0, b0, b1, a0, b1, a1]:" in p                  # the wall's own quad order: faces out
    assert "(t2 - t0).cross(t1 - t0).y < 0.0" in p                    # the cap faces up
    assert '"parapets_v2"' in run and '"parapet_triangles": par_v.size() / 3' in run
    # the plate-collision loop is "for pv ... in tops": the parapet arrays must not take that name
    assert re.search(r"^\tvar pv :?=", run, re.M) is None
    # the wall continued: the walls' material (Sigma's atlas x the tint) and the plain top strip of the wall's own atlas
    # cell. A band in the tint alone read as a pale rim on every roof from a distance, lightened (first close-out run)
    # or darkened (second); the cap is the wall's colour darkened, a coping line
    assert "lightened(" not in p and "var band := tint\n" in p and "var cap := tint.darkened(" in p
    assert "pu.append(uv)" in p and "pu.append(uv_cap)" in p
    assert "arr[Mesh.ARRAY_TEX_UV] = par_u.slice(s0, s1)" in run
    block = run[run.find('"parapets_v2"'):run.find('_phase(n, "ext_doors_signs")')]
    assert "walls.material_override.duplicate()" in block and "StandardMaterial3D.new()" not in block
    lo, hi = (float(x) for x in re.search(r"^const PLAIN_V := \[([0-9.]+), ([0-9.]+)\]", ext, re.M).groups())
    # inside the plain strip measured on Sigma's facade_atlas.png (all 10 cells; windows from row 29 of 512 = 0.057),
    # below the walls' own top (0.016)
    assert 0.016 < lo < hi <= 29 / 512


def test_the_road_hash_loop_yields():
    # end-to-end run (first pass): 10.53 ms from the exterior's parse into its buildings, no yield in this loop
    run = fn(src("exterior_v2.gd"), "run")
    a = run.find("for i in range(0, rv.size(), 6):")
    assert a >= 0
    body = run[a:run.find("var mid", a)]
    assert "await n.slicer.next()" in body
    assert "if (bidx & 7) == 0 and n._over(): await n.slicer.next()" in run
