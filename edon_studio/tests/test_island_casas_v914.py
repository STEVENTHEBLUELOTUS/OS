"""V9.14, island loop 4: the baker of the cities' buildings (map_maker/island_casas.py) on a small town made up here: two bakes are
the same bytes, the independent checker (island_casas_check.py) finds nothing wrong with it, the solids' corners lie on the
grid, the kerb and the shadows are where the formulas put them, nothing solid hangs low over a step, trees and lamps keep
clear, and the rim round a city turns green once and only there. With EDON_GODOT (and xvfb-run) the packed numbers are read
back from the graphics card, and a city's trees are solid while it is shown and gone after."""
import hashlib
import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
import zlib
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("scipy")
pytest.importorskip("PIL")
HERE = Path(__file__).resolve().parent
MAP = HERE.parent / "map_maker"
sys.path[:0] = [str(MAP), str(HERE)]
import island_casas as ic  # noqa: E402
import island_casas_check as check  # noqa: E402
import island_plants as ip  # noqa: E402
import plate_trim as pt  # noqa: E402

GODOT = os.environ.get("EDON_GODOT", "")
godot_here = pytest.mark.skipif(not (GODOT and Path(GODOT).is_file()), reason="EDON_GODOT does not name a Godot binary")
ORIGIN = {"mayaguez": ([-4392.82, 119.45], 10.632), "santurce": ([2472.24, -1319.74], 5.5)}
ROADS = [("residential", [(-46, 0), (46, 0)]), ("residential", [(-46, 17), (46, 27)]), ("tertiary", [(3, -24), (3, 36)])]      # the second one slants
HALF = {"residential": 0.65 * 2.5 / 2, "tertiary": 0.85 * 2.5 / 2}                 # metres from a street's middle to its edge
PLAZA = (7.5, 4.6, 19.5, 13.4)
KNOWN = (3.2, 4.1, 4.3, 4.5, 4.7, 8.2, 8.3, 8.5, 8.7, 9.2, 12.4, 13.4)              # metres in the scan, 0.55 of that here: the lowest storeys there can be


def houses():
    """Rows of houses on both sides of the three streets, 1.8 to 5 m wide, some touching, some with a side yard."""
    r = random.Random(4)
    out = []
    for (ax, az), (bx, bz), gap in (((-45, 0), (45, 0), 1.5), ((-45, 17.1), (45, 26.9), 1.6)):
        ln = math.hypot(bx - ax, bz - az)
        t, n = ((bx - ax) / ln, (bz - az) / ln), (-(bz - az) / ln, (bx - ax) / ln)
        for side in (-1, 1):
            s = 0.5
            while s < ln - 5:
                w, d = r.choice((1.8, 2.1, 2.4, 2.9, 3.4, 4.6)), r.uniform(3.4, 5.6)
                g = gap + r.uniform(0.0, 0.7)
                p = [(ax + t[0] * u + n[0] * side * v, az + t[1] * u + n[1] * side * v) for u, v in ((s, g), (s + w, g), (s + w, g + d), (s, g + d))]
                s += w + r.choice((0.0, 0.0, 0.45, 1.3))
                x, z = [q[0] for q in p], [q[1] for q in p]
                if min(x) < 3 + 2.4 and max(x) > 3 - 2.4:                                      # the cross street
                    continue
                if min(x) < PLAZA[2] + 1.5 and max(x) > PLAZA[0] - 1.5 and min(z) < PLAZA[3] + 1.5 and max(z) > PLAZA[1] - 1.5:
                    continue
                if any(max(x) > min(q[0] for q in o) and min(x) < max(q[0] for q in o) and max(z) > min(q[1] for q in o) and min(z) < max(q[1] for q in o) for o in out):
                    continue
                out.append(p)
    return out


def write(d: Path, tile: str, more=(), high=None, H=None, roads=()) -> Path:
    """The town as the project keeps a city: its scan and its anchors. `more`: buildings of their own (name, corners, height);
    `high`: the heights the scan gives the others."""
    r = random.Random(5)
    H = H or houses()
    names = {0: "Farmacia del Pueblo", 7: "Iglesia de la Prueba", 15: "Panadería La Esquina"}
    high = high or ((6.2, 9.3, 9.3, 12.4) if tile == "mayaguez" else KNOWN)
    scan = {"buildings": [{"poly": [[round(x / 2.5, 4), round(z / 2.5, 4)] for x, z in p], "h": h, "name": name, "type": "yes"}
                          for name, p, h in [(names.get(k, ""), p, r.choice(high)) for k, p in enumerate(H)] + list(more)],
            "roads": [{"kind": k, "name": "Calle", "pts": [[x / 2.5, z / 2.5] for x, z in p]} for k, p in ROADS + list(roads)]}
    ground = (44.0, 32.0)
    pl = pt.Plate(scan, ground)
    (ox, oz), y = ORIGIN[tile]
    plate = {"ground": list(pl.ground), "n": [pl.nx_naip, pl.nz_naip], "m": [pl.mx, pl.mz], "nx": len(pl.xs), "nz": len(pl.zs), "cell": [pl.cx, pl.cz],
             "f": [float(v) for v in pl.f.ravel()]}
    data = d / "data"
    data.mkdir(parents=True)
    (data / f"{tile}_scan.json").write_text(json.dumps(scan))
    (data / "anchors_isla.json").write_text(json.dumps({"tiles": {tile: {"anchor": [ox, oz], "tile_origin_y": y, "ground_scan_units": list(ground), "plate": plate}}}))
    return data


@pytest.fixture(scope="module")
def town(tmp_path_factory):
    """Baked as Mayaguez (heights the scan does not know) twice, and once as Santurce (heights it does)."""
    d = tmp_path_factory.mktemp("pueblo")
    keep = dict(ic.CITY)
    got = {}
    try:
        for tile, times in (("mayaguez", 2), ("santurce", 1)):
            (ox, oz), _ = ORIGIN[tile]
            ic.CITY[tile] = dict(centre=(ox, oz), reach=(16.0, 34.0), plazas=[(PLAZA[0] + ox, PLAZA[1] + oz, PLAZA[2] + ox, PLAZA[3] + oz)], plaza_open=0, fronts={}, special={})
            data = write(d / tile, tile)
            for k in range(times):
                out = d / f"{tile}{k}"
                out.mkdir()
                ip.write_kinds(out)
                if k == 0:
                    ic.tiles_mod.write(out)
                meta = ic.bake(data, out, tile, say=lambda *a: None)
                got[tile, k] = dict(dir=out, data=data, meta=meta, plan=json.loads((out / f"isla_casas_{tile}_plan.json").read_text()))
    finally:
        ic.CITY.clear()
        ic.CITY.update(keep)
    return got


def ring(p):
    return np.array(p, float)


def to_ring(p, x, z):
    """Metres from places to a ring of corners, its sides."""
    a, b = p, np.roll(p, -1, 0)
    e = b - a
    t = np.clip(((x[:, None] - a[:, 0]) * e[:, 0] + (z[:, None] - a[:, 1]) * e[:, 1]) / (e ** 2).sum(1), 0, 1)
    return np.hypot(x[:, None] - a[:, 0] - t * e[:, 0], z[:, None] - a[:, 1] - t * e[:, 1]).min(1)


def to_street(x, z):
    """Metres from places to the edge of the nearest street, by the lines above: in the street less than 0."""
    best = np.full(len(x), 1e9)
    for kind, pts in ROADS:
        for (ax, az), (bx, bz) in zip(pts, pts[1:]):
            dx, dz = bx - ax, bz - az
            t = np.clip(((x - ax) * dx + (z - az) * dz) / (dx * dx + dz * dz), 0, 1)
            best = np.minimum(best, np.hypot(x - ax - t * dx, z - az - t * dz) - HALF[kind])
    return best


def test_two_bakes_are_the_same_bytes(town):
    a, b = town["mayaguez", 0]["dir"], town["mayaguez", 1]["dir"]
    names = sorted(p.name for p in b.iterdir() if "mayaguez" in p.name)
    assert len(names) == 5                                               # index, squares, plan, ground, light
    for n in names:
        assert (a / n).read_bytes() == (b / n).read_bytes(), n
    for n, sha in town["mayaguez", 0]["meta"]["files"].items():
        assert hashlib.sha256((a / n).read_bytes()).hexdigest() == sha, n


@pytest.mark.parametrize("tile", ["mayaguez", "santurce"])
def test_the_independent_checker_finds_nothing_wrong(town, tile):
    t = town[tile, 0]
    tiles = town["mayaguez", 0]["dir"] / "isla_casas_tiles.json"
    rep = check.run(t["dir"], tile, t["data"] / f"{tile}_scan.json", tiles, anchors=t["data"] / "anchors_isla.json")
    assert rep["passed"], json.dumps({k: v["bad"] for k, v in rep["checks"].items() if v["bad"]}, indent=1, ensure_ascii=False)[:3000]
    n = t["meta"]["counts"]
    assert n["buildings"] == len(houses()) > 50 and n["doors"] > 0.8 * n["buildings"] and n["balconies"] > 5 and n["porches"] > 3 and n["lamps"] > 4 and sum(n["plants"].values()) > 10


def solids(t, tile):
    raw = (t["dir"] / f"isla_casas_{tile}.bin").read_bytes()
    return np.concatenate([np.frombuffer(zlib.decompress(raw[at:at + n]), "<f4").reshape(-1, 3) for at, n, _, _ in t["meta"]["parts"]["solid"].values()])


def test_every_corner_of_the_solids_lies_on_the_grid(town):
    # between two steps of 1/2048 m Godot rounds it when it adds the city's place, and a step throws the hero (test_island_shove_v914.py)
    v = solids(town["mayaguez", 0], "mayaguez").astype(np.float64) * 2048
    assert len(v) > 3000 and np.array_equal(v, np.round(v))


@pytest.mark.parametrize("tile", ["mayaguez", "santurce"])
def test_nothing_solid_hangs_low_over_a_step(town, tile):
    # measured with the hero (1.80 m) on a step of more than 8 cm: under 2.16 m over the street nobody gets up, from 2.20 m everybody does
    t = town[tile, 0]
    steps = [d for d in t["meta"]["doors"] if d["step"] > 0.079]
    low = [r for r in t["plan"]["relief"] if r["solid"] and 0.40 < r["y"][0] < 2.20]
    assert len(steps) > 10
    for d in steps:
        x, z = np.array([d["at"][0]]) + d["out"][0] * np.array([0.15, 0.45]), np.array([d["at"][2]]) + d["out"][1] * np.array([0.15, 0.45])
        for r in low:
            assert to_ring(ring(r["q"]), x, z).min() > 0.215, (d["b"], r)


def test_the_kerb_is_where_the_street_ends_to_the_centimetre(town):
    # one step of the picture is a centimetre: with steps of 6 cm the kerb of a slanted street had teeth
    t = town["mayaguez", 0]
    g = t["meta"]["ground"]
    a = np.frombuffer((t["dir"] / g["file"]).read_bytes(), np.uint8).reshape(g["nz"], g["nx"], 4)
    j, i = np.mgrid[0:g["nz"], 0:g["nx"]]
    want = to_street((g["x0"] + (i + 0.5) * g["cell"]).ravel(), (g["z0"] + (j + 0.5) * g["cell"]).ravel()).reshape(j.shape)
    near = (want > -1.25) & (want < 1.25)
    assert near.sum() > 2000
    assert np.abs((a[..., 0][near] - 128.0) / 100 - want[near]).max() < 0.0056
    assert (a[..., 0][want > 1.3] == 255).all() and (a[..., 0][want < -1.3] == 0).all()


def test_the_shadow_is_as_high_as_the_sun_leaves_it():
    # a block of 8 x 8 m, 9 m high, alone: behind it the shadow comes down by the sun's slope
    block = [(-4.0, -4.0), (4.0, -4.0), (4.0, 4.0), (-4.0, 4.0)]
    P = ic.Plano([block], [], (-25.0, -25.0, 25.0, 25.0))
    L = ic.Luz([(block, 9.0)], P)
    h = L.shadow()
    sx, sy, sz = -0.412, 0.743, 0.527
    away, down = np.array((-sx, -sz)) / math.hypot(sx, sz), sy / math.hypot(sx, sz)
    leave = 4.0 / max(abs(away))                                         # where the line from the middle leaves the block
    for d in (1.0, 2.0, 3.0, 4.5, 6.0):
        x, z = away * (leave + d)
        assert h[int((z + 25) / L.CELL), int((x + 25) / L.CELL)] == pytest.approx(9.0 - down * d, abs=0.25), d
        x, z = -away * (leave + d)
        assert h[int((z + 25) / L.CELL), int((x + 25) / L.CELL)] < -0.25, d               # lit down to the ground, for casas.gdshader too


def test_a_narrow_way_counts_wherever_the_plan_s_cells_fall():
    # a metre between two houses: the hero, 0.43 m wide, stands before the wall. The plan has cells of 10 cm and draws a wall up
    # to one cell off: the answer may not hang on where they fall (with 0.30 m asked for instead of 0.25 it did)
    for k in range(10):
        o = 0.01 * k
        a, b = [(o, 0.0), (3 + o, 0.0), (3 + o, 4.0), (o, 4.0)], [(o, 5.0), (3 + o, 5.0), (3 + o, 8.0), (o, 8.0)]
        for turn in (False, True):
            pa, pb = ([(z, x) for x, z in reversed(p)] for p in (a, b)) if turn else (a, b)
            pa, pb = ic.tidy(pa), ic.tidy(pb)
            P = ic.Plano([pa, pb], [], (-8.0, -8.0, 14.0, 14.0))
            wall = next(e for e in (ic.Lado(pa[i], pa[(i + 1) % 4], i) for i in range(4)) if (e.n[0] if turn else e.n[1]) > 0.9)
            assert P.reach(wall, wall.L / 2), (k, turn)


@pytest.mark.parametrize("tile", ["mayaguez", "santurce"])
def test_trees_and_lamps_keep_clear(town, tile):
    t = town[tile, 0]
    walls = [ring(b["poly"]) for b in t["plan"]["buildings"]]
    doors = np.array([(d["at"][0], d["at"][2]) for d in t["meta"]["doors"]])
    kinds = {k["name"]: k for k in json.loads((t["dir"] / "isla_plants.json").read_text())["kinds"]}
    p = [q for q in t["meta"]["plants"]]
    x, z = np.array([q[1] for q in p]), np.array([q[2] for q in p])
    assert len(p) > 10 and set(q[0] for q in p) <= set(kinds)
    out = to_street(x, z)
    assert out.min() >= 0.38                                            # 0.40 round the plaza, 0.50 in the yards
    wall = np.min([to_ring(w, x, z) for w in walls], 0)
    assert wall.min() >= 0.38 and not any(ic._in(w, a, b) for w in walls for a, b in zip(x, z))
    assert np.hypot(x[:, None] - doors[:, 0], z[:, None] - doors[:, 1]).min() > 0.6
    lamps = [s for s in t["plan"]["street"] if s["kind"] == "lamp"]
    c = np.array([np.mean(s["q"], 0) for s in lamps])
    assert len(lamps) > 4 and np.min([to_ring(w, c[:, 0], c[:, 1]) for w in walls]) > 0.45
    e = to_street(c[:, 0], c[:, 1])
    assert e.min() > 0.0                                                # none stands in a street
    assert np.hypot(c[:, None, 0] - doors[:, 0], c[:, None, 1] - doors[:, 1]).min() > 0.6


def test_the_rim_round_a_city_turns_green_once_and_only_there(tmp_path, town):
    import island_terrain as T
    data = town["mayaguez", 0]["data"]
    a = json.loads((data / "anchors_isla.json").read_text())["tiles"]["mayaguez"]
    ox, oz = a["anchor"]
    n, cell = 90, 4.0
    x0, z0 = round(ox / 4) * 4 - 180.0, round(oz / 4) * 4 - 180.0
    ter = tmp_path / "ter"
    ter.mkdir()
    j, i = np.mgrid[0:n, 0:n]
    X, Z = x0 + i * cell - ox, z0 + j * cell - oz
    pad = (np.abs(X) < 72) & (np.abs(Z) < 60)
    surface = np.where(pad | (np.abs(X) < 90), T.URBAN, T.FOREST).astype(np.uint8)
    surface.tofile(ter / "surface.u8")
    pad.astype(np.uint8).tofile(ter / "keep.u8")
    plants = np.zeros((n, n), np.uint8)
    plants[~pad & (j % 7 == 0) & (i % 5 == 0)] = 3
    plants.tofile(ter / "isla_plants.u8")
    np.zeros((n, n), np.uint8).tofile(ter / "dry.u8")
    np.full((n, n), 10.632, "<f4").tofile(ter / "height.f32")
    ip.write_kinds(ter)
    (ter / "terrain.json").write_text(json.dumps({"nx": n, "nz": n, "cell": cell, "x0": x0, "z0": z0, "sea_y": 3.5, "files": {}}))
    rep = ic.orilla(data, ter, ["mayaguez"])["mayaguez"]
    assert rep["cells_turned"] > 200 and rep["trees"] > 10 and rep["bushes"] > 10
    new, green = (np.fromfile(ter / f, np.uint8).reshape(n, n) for f in ("surface.u8", "isla_plants.u8"))
    turned = new != surface
    inside = ic.leer_placa(a)["inside"](X, Z)
    assert turned.sum() == rep["cells_turned"] and not turned[inside].any() and not turned[surface != T.URBAN].any()
    assert (green[plants > 0] == plants[plants > 0]).all()                                  # what grew there grows on
    jj, ii = np.nonzero(green != plants)
    x, z, _, _ = ip.stand(ii, jj, x0, z0, cell)
    assert not ic.leer_placa(a)["inside"](x - ox, z - oz).any()                               # none stands on the city's plate
    keep = {p.name: p.read_bytes() for p in ter.iterdir()}
    again = ic.orilla(data, ter, ["mayaguez"])["mayaguez"]
    assert again["cells_turned"] == 0 and {p.name: p.read_bytes() for p in ter.iterdir()} == keep


# ------------------------------------------------------------------------------------------------ in Godot
READ = r'''
extends SceneTree
func _initialize() -> void:
	_go()
func _go() -> void:
	var box := {}
	load("res://isla/casas.gd")._load("res://ter/isla_casas_prueba", box)
	assert(not box.has("error"))
	var m := ShaderMaterial.new(); m.shader = load("res://bits.gdshader")
	for q in box.squares:
		if q[0] == "solid": continue
		var am := ArrayMesh.new(); am.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, q[2])
		var mi := MeshInstance3D.new(); mi.mesh = am; mi.material_override = m; root.add_child(mi)
	var cam := Camera3D.new(); cam.projection = Camera3D.PROJECTION_ORTHOGONAL; cam.size = 8.0; cam.position = Vector3(4, 4, 10); root.add_child(cam); cam.make_current()
	var out := []
	for what in 11:
		m.set_shader_parameter("what", what)
		var hi := what in [3, 5]
		var paint := PackedVector3Array()
		for k in 64:
			var b: int = k >> (3 if hi else 0)
			paint.append(Vector3(b & 1, b >> 1 & 1, b >> 2 & 1))
		m.set_shader_parameter("paint", paint)
		for f in 3: await process_frame
		await RenderingServer.frame_post_draw
		var im := root.get_texture().get_image()
		var w := im.get_width() / 8.0
		var row := []
		for k in 64:
			var c := im.get_pixel(int((k % 8 + 0.5) * w), int((7 - k / 8 + 0.5) * w))
			row.append(int(c.r > 0.5) + 2 * int(c.g > 0.5) + 4 * int(c.b > 0.5))
		out.append(row)
	print("OUT ", JSON.stringify(out))
	quit()
'''
BITS = '''shader_type spatial;
render_mode unshaded, cull_disabled;
uniform int what = 0;
#include "res://isla/casas.gdshaderinc"
vec3 bits(float n, float from) { return mod(floor(floor(n + 0.5) / (from * vec3(1.0, 2.0, 4.0))), 2.0); }
void fragment() {
	ALBEDO = what == 0 ? bits(layer, 1.0) : what == 1 ? bits(layer, 8.0) : what < 4 ? wall : what < 6 ? trim
		: what == 6 ? bits(light * 127.0, 1.0) : what == 7 ? bits(light * 127.0, 8.0) : what == 8 ? bits(light * 127.0, 64.0)
		: what == 9 ? vec3(greaterThan(out_, vec3(0.5))) : vec3(lessThan(out_, vec3(-0.5)));
}
'''


@godot_here
@pytest.mark.skipif(shutil.which("xvfb-run") is None, reason="no xvfb-run: the shader needs a screen")
def test_the_graphics_card_reads_the_packed_numbers(tmp_path):
    # tile, two paints and light in one number under 2^24, the face's direction in another: written by pack(), read by casas.gd's
    # loader and casas.gdshaderinc, bit by bit (a half added to the number had made it another one from 2^23 on)
    M = ic.Malla()
    r = np.random.default_rng(2)
    want = []
    for k in range(64):
        layer, wall, acc, light = k % len(ic.NAMES), k, 63 - k, int(127 - k if k % 2 else k * 2 % 128)
        n = [(1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)][int(r.integers(6))]
        x, y = k % 8, k // 8
        M.quad(("far", "near", "cut")[k % 3], ((x, y + 1, 0), (x + 1, y + 1, 0), (x + 1, y, 0), (x, y, 0)), ((0, 0), (1, 0), (1, 1), (0, 1)), n, ic.NAMES[layer], wall, acc, dim=light / 127)
        want.append((layer, wall, acc, light, n))
    ter = tmp_path / "ter"
    ter.mkdir()
    parts = ic.pack(M, ter, "prueba")["parts"]
    (ter / "g.rgba8").write_bytes(bytes(4))
    (ter / "l.rgh").write_bytes(bytes(4))
    (ter / "isla_casas_prueba.json").write_text(json.dumps({"format": "edon-island-casas/1", "parts": parts, "ground": {"file": "g.rgba8", "nx": 1, "nz": 1, "light": {"file": "l.rgh", "nx": 1, "nz": 1}}}))
    shutil.copytree(MAP / "godot" / "isla", tmp_path / "isla")
    text = (tmp_path / "isla" / "casas.gd").read_text().replace('const DIR := "res://isla/ter"', 'const DIR := "res://ter"')
    (tmp_path / "isla" / "casas.gd").write_text(text)
    (tmp_path / "project.godot").write_text('config_version=5\n[application]\nconfig/name="t"\n[rendering]\nrenderer/rendering_method="gl_compatibility"\n')
    (tmp_path / "t.gd").write_text(READ)
    (tmp_path / "bits.gdshader").write_text(BITS)
    q = subprocess.run(["xvfb-run", "-a", "-s", "-screen 0 640x480x24", GODOT, "--audio-driver", "Dummy", "--rendering-driver", "opengl3", "--resolution", "320x320", "--path", str(tmp_path),
                        "--script", "res://t.gd"], capture_output=True, text=True, timeout=100, env={**os.environ, "XDG_DATA_HOME": str(tmp_path / "user")})
    out = q.stdout + q.stderr
    assert "SCRIPT ERROR" not in out and "SHADER ERROR" not in out, out[-3000:]
    b = np.array(json.loads(re.search(r"^OUT (.*)$", out, re.M).group(1)))
    for k, (layer, wall, acc, light, n) in enumerate(want):
        c = b[:, k]
        got = (int(c[0] + 8 * c[1]), int(c[2] + 8 * c[3]), int(c[4] + 8 * c[5]), int(c[6] + 8 * c[7] + 64 * c[8]),
               tuple(int(c[9] >> i & 1) - int(c[10] >> i & 1) for i in range(3)))
        assert got == (layer, wall, acc, light, n), k


TREES = r'''
extends SceneTree
func _initialize() -> void:
	_go()
func ray(space, p: Vector3) -> float:
	var a := p + Vector3(1.5, 0.9, 0)
	var hit = space.intersect_ray(PhysicsRayQueryParameters3D.create(a, p + Vector3(0, 0.9, 0), 0xFFFFFFFF))
	return 1.5 - a.distance_to(hit.position) if hit else -1.0
func _go() -> void:
	var g = load("res://isla/terrain.gd").new(); root.add_child(g); g.setup(root.world_3d, "res://ter", false)
	var pl = load("res://isla/plants.gd").new(); root.add_child(pl); pl.setup(g, "res://ter", false)
	assert(g.error == "" and pl.error == "")
	for k in 3:
		await physics_frame
	var space: PhysicsDirectSpaceState3D = root.world_3d.direct_space_state
	var at := []
	for p in [[3.0, 5.0], [9.5, 5.5], [40.0, -31.0]]:
		at.append(Vector3(p[0], g.height(p[0], p[1]), p[1]))
	var out := {"before": [], "shown": [], "after": [], "rows": 0, "given": 0, "back": 0}
	for step in ["before", "shown", "after"]:
		if step == "shown":
			out.given = pl.city_plants("pueblo", [["mango", at[0], 0.5, 1.0], ["arbol", at[1], 1.5, 0.8], ["mango", at[2], 0.0, 0.6], ["no_such_tree", at[2], 0.0, 1.0]])
			for q in at:
				var c = pl.chunk_of(q)
				for k in pl._own(c):
					out.rows += 1
		elif step == "after":
			out.back = pl.city_plants("pueblo", [])
		for q in at:
			pl.solid_round(q, true)
			await physics_frame
			await physics_frame
			out[step].append(ray(space, q))
	print("OUT ", JSON.stringify(out))
	quit()
'''


@godot_here
def test_a_city_s_trees_are_solid_while_it_is_shown(tmp_path):
    import island_terrain as T
    import test_island_isla_v912 as isla
    import test_island_terrain_v912 as small
    H, cover = small.isle()
    res = T.compose(H, cover, cell=4.0, x0=-384.0, z0=-256.0, min_km2=2.0)
    ter = tmp_path / "ter"
    T.save({**res, "tint": None}, ter, {"x0": -384.0, "z0": -256.0, "cell": 4.0})
    ip.write_kinds(ter)
    np.zeros(res["h"].shape, np.uint8).tofile(ter / "isla_plants.u8")                       # nothing of the island's own
    shutil.copytree(MAP / "godot" / "isla", tmp_path / "isla")
    out = json.loads(re.search(r"^OUT (.*)$", isla.godot(tmp_path, TREES), re.M).group(1))
    trunk = {k["name"]: k["trunk"] for k in json.loads((ter / "isla_plants.json").read_text())["kinds"]}
    assert out["before"] == [-1, -1, -1] and out["after"] == [-1, -1, -1] and out["back"] == 0
    assert out["given"] == 3 and out["rows"] >= 3                                             # a kind the island does not have is left out
    for got, (kind, size) in zip(out["shown"], (("mango", 1.0), ("arbol", 0.8), ("mango", 0.6))):
        assert got == pytest.approx(max(0.08, trunk[kind] * size), abs=0.02), kind
