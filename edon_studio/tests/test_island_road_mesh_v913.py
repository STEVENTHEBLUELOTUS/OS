"""V9.13, island loop 3: the roads as meshes (map_maker/island_road_mesh.py) on a small island with a motorway, a river to
bridge, crossings and a dead end: what is drawn is where the road lies, everywhere, the right way up; the files say the same;
Godot 4.4.1 (when EDON_GODOT names it) loads them and its rays meet the road at every station."""
import json
import os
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
import island_plants as P  # noqa: E402
import island_road_mesh as M  # noqa: E402
import island_roads as R  # noqa: E402
import island_terrain as T  # noqa: E402
import island_tiles  # noqa: E402
from test_island_roads_v913 import lines, net_of  # noqa: E402
from test_island_terrain_v912 import isle  # noqa: E402

GODOT = os.environ.get("EDON_GODOT", "")


@pytest.fixture(scope="module")
def island(tmp_path_factory):
    """An island 760 m across: a motorway over a river, two lesser roads that cross it, one that ends in a field."""
    H, cover = isle(257, 257, 420.0)
    z, x = np.mgrid[0:257, 0:257]
    H = np.where(H > 0, np.maximum(H - 40 * np.exp(-((z - 128) / 9.0) ** 2) * (x > 128), 3), 0).astype(np.float32)
    src = lines((0, [[250, 330], [780, 330]]), (1, [[600, 250], [600, 330]]), (0, [[730, 330], [730, 700]]),
                (2, [[330, 330], [380, 700], [730, 690]]), (2, [[380, 560], [300, 640]]), (2, [[730, 620], [840, 600]]))
    res = T.compose(H, cover, cell=4.0, x0=0.0, z0=0.0, min_km2=2.0, roads=src)
    d = tmp_path_factory.mktemp("roads") / "ter"
    T.save({**res, "tint": None}, d, {"x0": 0.0, "z0": 0.0, "cell": 4.0})
    f = T.HeightField.load(d)
    rep = M.write(res["net"], f, res["road"], d)
    m, _ = M.mesh(res["net"], f)
    return {"net": res["net"], "field": f, "dir": d, "rep": rep, "soup": m.all(), "res": res}


def tops(P, x, z):
    """The heights of the triangles that lie over each point [x, z]: a list for each."""
    a, b, c = (P[:, k][:, [0, 2]] for k in range(3))
    lo, hi = P[..., [0, 2]].min(1) - 1e-6, P[..., [0, 2]].max(1) + 1e-6
    out = []
    for q in np.column_stack([x, z]):
        k = np.flatnonzero((lo <= q).all(1) & (hi >= q).all(1))
        cr = lambda u, v: u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]
        den = cr(b[k] - a[k], c[k] - a[k])
        k, den = k[np.abs(den) > 1e-9], den[np.abs(den) > 1e-9]
        v = cr(q - a[k], c[k] - a[k]) / den
        w = cr(b[k] - a[k], q - a[k]) / den
        on = (v >= -1e-4) & (w >= -1e-4) & (v + w <= 1 + 1e-4)
        k, v, w = k[on], v[on], w[on]
        out.append((1 - v - w) * P[k, 0, 1] + v * P[k, 1, 1] + w * P[k, 2, 1])
    return out


def test_normals_and_tags_come_back_out_of_two_floats():
    r = np.random.default_rng(3)
    n = r.normal(size=(5000, 3))
    n /= np.linalg.norm(n, axis=1)[:, None]
    t = np.stack([r.integers(0, 6, 5000), r.integers(0, 64, 5000), r.integers(0, 256, 5000), r.integers(0, 256, 5000)], 1).astype(np.uint8)
    w = M.pack(n, t)
    assert w.dtype == np.float32 and w.max() < 2 ** 24 and (w == np.rint(w)).all()       # whole numbers a float holds
    n2, t2 = M.unpack(w)
    assert np.abs(n2 - n).max() <= 0.5 / 127 + 1e-6
    assert (t2[:, :2] == t[:, :2]).all() and (t[:, 2:] - t2[:, 2:]).max() <= 1 and (t[:, 2:] >= t2[:, 2:]).all()


def test_every_face_looks_the_way_its_normal_does_and_the_asphalt_looks_up(island):
    p, n, _, t, _ = island["soup"]
    f = np.cross(p[:, 2] - p[:, 0], p[:, 1] - p[:, 0])                                     # Godot's front: clockwise
    area = np.linalg.norm(f, axis=1) / 2
    assert area.min() > 1e-6
    assert ((f * n.sum(1)).sum(1) > 0).all()
    a = t[:, 0, 0] == M.ASFALTO
    assert a.sum() > 300 and (f[a, 1] / (2 * area[a])).min() > 0.9
    assert island["rep"]["hulls"] == []


def test_the_road_is_there_all_over_it_and_nothing_lies_on_it(island):
    p, _, _, t, _ = island["soup"]
    net, f = island["net"], island["field"]
    far = 0
    for e in net.edges:
        q = np.asarray(e["p"])
        hw = R.WIDTH[e["kind"]] / 2
        for o in np.linspace(-hw + 0.2, hw - 0.2, 7) + 0.013:
            if e["kind"] == R.AUTOPISTA and abs(o) < 0.9:
                continue
            r = R._sides(q, o)
            x, z = q[:, 0] + r[:, 0], q[:, 1] + r[:, 1]
            for k, h in enumerate(tops(p, x, z)):
                h = h[h > q[k, 2] - 0.5]                                                     # a slab's underside is lower
                assert len(h), (e["kind"], k, o)
                far = max(far, abs(h.max() - q[k, 2]))
                assert h.max() > f.height(x[k], z[k]) + 0.02                                 # and the ground is under it
    assert far < 0.08


def test_the_outer_kerb_of_a_bend_in_a_crossing_goes_round_the_lane():
    """Found by the test above: the arc from one road's corner to the next cut the outside of a bend, and the lane there
    hung over the gravel (492 of 601,513 rays of the roads gate, before)."""
    n = net_of((1, [[0, 0], [50, 0]]), (1, [[50, 0], [80, 40]]), (2, [[50, 0], [50, 50]]))
    f = T.HeightField(np.zeros((60, 60), np.float32), -100, -100, 4.0)
    for e in n.edges:
        e["p"] = np.column_stack([e["p"][:, :2], np.full(len(e["p"]), 1.0)])
        e["deck"] = np.zeros(len(e["p"]), bool)
        e["mouth"] = tuple(12.0 if np.hypot(*(e["p"][k, :2] - [50, 0])) < 1 else 0.0 for k in (0, -1))
    m, rep = M.mesh(n, f)
    p, _, _, t, _ = m.all()
    a = p[t[:, 0, 0] == M.ASFALTO]
    assert rep["hulls"] == []
    for e in n.edges[:2]:
        w = R._even(np.asarray(e["p"]), 1.0)
        r = R._sides(w, -(R.WIDTH[1] / 2 - 0.2))                                             # the outside: north of it
        assert all(len(h) and abs(h.max() - 1.0) < 0.02 for h in tops(a, w[:, 0] + r[:, 0], w[:, 1] + r[:, 1]))


def test_a_bridge_has_parapets_and_a_slab_and_a_lesser_road_stops(island):
    p, n, _, t, g = island["soup"]
    net, f = island["net"], island["field"]
    decks = [(e, a, b) for e in net.edges for a, b in M._runs(e["deck"])]
    assert decks and max(b - a for _, a, b in decks) > 4
    e, a, b = max(decks, key=lambda q: q[2] - q[1])
    q = np.asarray(e["p"])
    k = (a + b) // 2
    hw = R.WIDTH[e["kind"]] / 2
    for s in (-1, 1):
        r = R._sides(q, s * (hw + M.PARAPET_W / 2))[k]
        h = tops(p, [q[k, 0] + r[0]], [q[k, 1] + r[1]])[0]
        assert abs(h.max() - q[k, 2] - M.PARAPET) < 0.05                                     # its top, waist high
    under = tops(p[n[:, 0, 1] < -0.9], [q[k, 0] + 0.3], [q[k, 1] + 0.3])[0]
    assert len(under) and q[k, 2] - 1.05 < under.min() < q[k, 2] - 0.5
    assert (g >= M.DECK).any()
    flags = t[t[:, 0, 0] == M.ASFALTO, 0, 1]
    assert (flags & 3 == R.TERCIARIA).any() and (flags[(flags & 3) == R.TERCIARIA] & (M.STOP_A | M.STOP_B)).any()


def test_at_a_junction_all_stop_but_the_two_that_run_through():
    def stops(*rows):
        n = net_of(*rows)
        for e in n.edges:
            e["p"] = np.column_stack([e["p"][:, :2], np.full(len(e["p"]), 1.0)])
            e["deck"] = np.zeros(len(e["p"]), bool)
            e["mouth"] = tuple(12.0 if np.hypot(*(e["p"][k, :2] - [100, 100])) < 1 else 0.0 for k in (0, -1))
        p, _, _, t, _ = M.mesh(n, T.HeightField(np.zeros((60, 60), np.float32), 0, 0, 4.0))[0].all()
        out = []
        for e in n.edges:
            q = e["p"][len(e["p"]) // 2]
            k = [i for i in np.flatnonzero(t[:, 0, 0] == M.ASFALTO) if np.hypot(*(p[i].mean(0)[[0, 2]] - q[:2])) < 8 and not t[i, 0, 1] & M.NOLINES]
            out.append(bool(t[k, 0, 1].max() & (M.STOP_A | M.STOP_B)))
        return out
    c, w, e, s, n = [100, 100], [20, 100], [180, 100], [100, 180], [100, 20]
    assert stops((1, [w, c]), (1, [c, e]), (2, [c, s])) == [False, False, True]              # the lesser road
    assert stops((2, [w, c]), (2, [c, s]), (2, [c, e])) == [False, True, False]              # three alike: the one from the side
    assert stops((0, [w, c]), (0, [c, e]), (0, [n, c]), (0, [c, s])).count(True) == 2        # a crossing of two motorways
    assert stops((1, [w, c]), (2, [c, e])) == [False, False]                                 # no junction: one road goes on


def test_a_bridge_over_a_gorge_stands_on_piers_and_a_road_along_a_drop_has_a_rail():
    h = np.full((80, 80), 9.8, np.float32)
    h[:, 30:52] = -4.0                                                                       # a gorge 14 m deep, 88 m wide
    h[60:, :] = 2.0                                                                          # and a drop beside the second road
    f = T.HeightField(h, 0.0, 0.0, 4.0)
    n = net_of((2, [[20, 100], [300, 100]]), (2, [[20, 232], [110, 232]]))
    for e in n.edges:
        e["p"] = np.column_stack([e["p"][:, :2], np.full(len(e["p"]), 10.0)])
        e["deck"] = (e["p"][:, 0] > 112) & (e["p"][:, 0] < 212) & (e["p"][:, 1] < 200)
        e["mouth"] = (0.0, 0.0)
    m, _ = M.mesh(n, f)
    p, nn, _, t, g = m.all()
    d = p[g == M.DECK]
    foot = np.unique(np.round(d[d[..., 1].min(1) < -3.5].reshape(-1, 3)[:, 0], 0))
    assert d[..., 1].min() < -4.5                                                            # they go into the ground
    assert len(np.unique(np.round(foot / 18))) >= 4                                          # one about every 18 m
    r = p[g == M.RAIL]
    assert len(r) and 9.4 < r[..., 1].min() and r[..., 1].max() < 11.0
    r = r[(np.abs(r[..., 0] - 65) < 25).all(1)]                                              # along its middle: on the drop's side
    assert len(r) and np.abs(r[..., 2] - 232 - 3.4 - 0.9).max() < 0.25 and set(np.unique(t[g == M.RAIL][:, 0, 0])) == {M.DEFENSA}


def test_the_files_hold_every_triangle_once_in_its_square(island):
    d = island["dir"]
    j = json.loads((d / "isla_roads.json").read_text())
    raw = (d / "isla_roads.bin").read_bytes()
    total, area = 0, 0.0
    for name, parts in j["chunks"].items():
        cx, cz = (int(v) for v in name.split(","))
        for part, (at, size, whole, nv, ni, solid) in parts.items():
            b = zlib.decompress(raw[at:at + size])
            assert part in ("near", "deck") and len(b) == whole == nv * 28 + ni * 4 and solid <= ni and ni % 3 == 0
            p = np.frombuffer(b, "<f4", nv * 3).reshape(-1, 3)
            ix = np.frombuffer(b, "<i4", ni, nv * 28)
            assert ix.min() >= 0 and ix.max() == nv - 1 and len(np.unique(ix)) == nv
            q = p[ix.reshape(-1, 3)]
            m = q.mean(1)[:, [0, 2]]
            assert (np.floor(m / M.CHUNK) == [cx, cz]).all()
            total += len(q)
            area += float(np.linalg.norm(np.cross(q[:, 1] - q[:, 0], q[:, 2] - q[:, 0]), axis=1).sum()) / 2
    p = island["soup"][0]
    assert total == island["rep"]["triangles"] == len(p)
    assert area == pytest.approx(float(np.linalg.norm(np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]), axis=1).sum()) / 2, rel=1e-4)
    n = json.loads((d / "isla_roadnet.json").read_text())
    at = np.fromfile(d / "isla_roadnet.bin", "<f4").reshape(-1, 3)
    assert len(at) == n["stations"] == sum(len(e["p"]) for e in island["net"].edges) and len(n["edges"]) == len(island["net"].edges)
    for e, w in zip(island["net"].edges, n["edges"]):
        q = at[w[3]:w[3] + w[4]]
        assert np.abs(q[:, [0, 2, 1]] - e["p"]).max() < 1e-3 and w[2] == e["kind"]
        assert [b - a + 1 for a, b in w[10]] == [b - a for a, b in M._runs(e["deck"])]
    road = np.fromfile(d / "isla_road.u8", np.uint8).reshape(island["field"].h.shape) / 255.0 * 16 - 8
    assert np.abs(np.clip(island["res"]["road"], -8, 8) - road).max() < 0.05


def test_two_crossings_that_overlap_are_reported_not_hidden():
    n = net_of((2, [[0, 0], [60, 0]]), (2, [[0, 0], [58, 6]]), (2, [[0, 0], [-60, 0]]))     # two roads out side by side
    f = T.HeightField(np.zeros((60, 60), np.float32), -100, -100, 4.0)
    for e in n.edges:
        e["p"] = np.column_stack([e["p"][:, :2], np.full(len(e["p"]), 1.0)])
        e["deck"] = np.zeros(len(e["p"]), bool)
        e["mouth"] = (2.0, 2.0)                                                              # far too short for these
    _, rep = M.mesh(n, f)
    assert len(rep["hulls"]) == 1


# ------------------------------------------------------------------ what stands beside them
def test_no_trunk_and_no_stone_stands_on_a_roads_gravel():
    nz, nx = 240, 300
    h = np.full((nz, nx), 20.0, np.float32)
    z, x = np.mgrid[0:nz, 0:nx] * 4.0
    side = np.abs(z - 480 - 30 * np.sin(x / 90.0)) / np.sqrt(1 + (np.cos(x / 90.0) / 3) ** 2) - 3.4      # a winding road's edge
    kinds = [{"name": k[0], "radius": {"piedra": 0.813, "pena": 2.149}.get(k[0], 1.0)} for k in P.KINDS]
    for s in (T.ROCK, T.FOREST):
        surface = np.full((nz, nx), s, np.uint8)
        a = P.plant_map(h, surface, np.zeros((nz, nx), np.float32), np.zeros((nz, nx), np.uint8))
        b = P.plant_map(h, surface, np.zeros((nz, nx), np.float32), np.zeros((nz, nx), np.uint8), roadside=side,
                        radii=[k["radius"] for k in kinds])
        assert ((b == a) | (b == 0)).all() and (b[side > 9] == a[side > 9]).all()            # only taken away, only there
        j, i = np.nonzero(b)
        px, pz, _, size = P.stand(i, j, 0.0, 0.0, 4.0)
        d = np.abs(pz - 480 - 30 * np.sin(px / 90.0)) / np.sqrt(1 + (np.cos(px / 90.0) / 3) ** 2) - 3.4
        k = b[j, i] - 1
        layer = np.array([q[2] for q in P.KINDS])[k]
        assert d[layer == 0].min() > 2.2 if (layer == 0).any() else s == T.ROCK
        stone = np.isin(k, [P.K["piedra"], P.K["pena"]])
        assert stone.any() and (d - np.array([q["radius"] for q in kinds])[k] * size)[stone].min() > 1.2


def test_the_road_tiles_are_the_layers_of_the_meshes(tmp_path):
    t = island_tiles.write_roads(tmp_path)
    j = json.loads((tmp_path / "isla_road_tiles.json").read_text())
    names = [q["name"] for q in j["tiles"]]
    assert names[:len(M.LAYERS)] == M.LAYERS
    raw = np.frombuffer((tmp_path / "isla_road_tiles.rgb8").read_bytes(), np.uint8).reshape(len(names), j["size"], j["size"], 3)
    assert all((raw[k] == t[n]).all() for k, n in enumerate(names))
    a = raw[0].astype(float)
    assert 70 < a.mean() < 115 and a.std() > 4                                               # asphalt: grey, not flat
    for k in range(3):                                                                       # and their edges meet
        s = raw[k].astype(float)
        step = np.abs(np.diff(s, axis=1)).mean()
        assert np.abs(s[:, 0] - s[:, -1]).mean() < 2.0 * step and np.abs(s[0] - s[-1]).mean() < 2.0 * np.abs(np.diff(s, axis=0)).mean()


# ------------------------------------------------------------------ in Godot
PROBE = r'''
extends SceneTree
func _initialize() -> void:
	_go()
func _go() -> void:
	var g = load("res://isla/terrain.gd").new(); root.add_child(g)
	g.setup(root.world_3d, "res://ter", false)
	var r = load("res://isla/roads.gd").new(); root.add_child(r)
	r.setup(g, "res://ter", false)
	assert(g.error == "" and r.error == "")
	for k in 3:
		await physics_frame
	var space: PhysicsDirectSpaceState3D = root.world_3d.direct_space_state
	var out := {"off": [], "rays": 0, "find": 0, "wrong": 0, "bridges": 0}
	for n in r.edges.size():
		var e: Array = r.edges[n]
		for k in range(int(e[3]), int(e[3]) + int(e[4])):
			var p: Vector3 = r.at[k]
			r.follow(p, true)
			await physics_frame
			var o := 1.31
			var t: Vector3 = r.at[mini(k + 1, int(e[3]) + int(e[4]) - 1)] - r.at[maxi(k - 1, int(e[3]))]
			var a: Vector3 = p + Vector3(-t.z, 0, t.x).normalized() * o
			var hit := space.intersect_ray(PhysicsRayQueryParameters3D.create(a + Vector3(0, 2, 0), a - Vector3(0, 3, 0), r.ROAD_BIT))
			out.rays += 1
			if not hit or absf(hit.position.y - p.y) > 0.08:
				out.off.append([n, k - int(e[3]), hit.position.y - p.y if hit else -99.0])
			var f: Dictionary = r.road_at(a, 6.0)
			out.find += int(not f.is_empty())
			out.wrong += int(not f.is_empty() and (absf(f.y - p.y) > 0.4 or absf(f.off) > 4.0))
			out.bridges += int(r.on_bridge(e, k))
	r.follow(Vector3(3000, 20, 3000), true)
	await physics_frame
	out.left = r.near.size() + r.deck.size()
	print("OUT ", JSON.stringify(out))
	quit()
'''


@pytest.mark.skipif(not (GODOT and Path(GODOT).is_file()), reason="EDON_GODOT does not name a Godot binary")
def test_godot_meets_the_road_at_every_station_and_lets_it_go_again(island, tmp_path):
    shutil.copytree(MAP / "godot" / "isla", tmp_path / "isla")
    shutil.copytree(island["dir"], tmp_path / "ter")
    (tmp_path / "project.godot").write_text('config_version=5\n[application]\nconfig/name="t"\n')
    (tmp_path / "t.gd").write_text(PROBE)
    r = subprocess.run([GODOT, "--headless", "--audio-driver", "Dummy", "--path", str(tmp_path), "--script", "res://t.gd"], capture_output=True,
                       text=True, timeout=120, env={**os.environ, "XDG_DATA_HOME": str(tmp_path / "user")})
    said = r.stdout + r.stderr
    assert "SCRIPT ERROR" not in said, said[-3000:]
    o = json.loads(said.split("OUT ")[1].splitlines()[0])
    n = sum(len(e["p"]) for e in island["net"].edges)
    assert o["rays"] == n == o["find"] and o["off"] == [] and o["wrong"] == 0
    assert o["bridges"] == sum(int(e["deck"].sum()) for e in island["net"].edges) and o["left"] == 0
