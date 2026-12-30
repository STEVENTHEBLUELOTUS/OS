"""V9.14, island loop 4: a piece of a baked city as a GLB (map_maker/island_casas_glb.py): what is in it is what the game draws."""
import json
import shutil
import struct
import subprocess
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("scipy")
from test_island_casas_v914 import ORIGIN, ic, ip, write  # noqa: E402
import island_casas_glb as G  # noqa: E402

NODE = Path(__file__).resolve().parent.parent / "tools" / "node"


def read(path):
    raw = path.read_bytes()
    assert struct.unpack("<4sII", raw[:12]) == (b"glTF", 2, len(raw))
    n = struct.unpack("<I", raw[12:16])[0]
    g, blob = json.loads(raw[20:20 + n]), raw[28 + n:]

    def get(k):
        a = g["accessors"][k]
        v = g["bufferViews"][a["bufferView"]]
        t, w = {5126: "<f4", 5123: "<u2", 5125: "<u4"}[a["componentType"]], {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[a["type"]]
        return np.frombuffer(blob, t, a["count"] * w, v["byteOffset"]).reshape(-1, w)
    return g, get


@pytest.fixture(scope="module")
def baked(tmp_path_factory):
    d = tmp_path_factory.mktemp("glb")
    data, out = write(d / "m", "mayaguez"), d / "ter"
    out.mkdir()
    ip.write_kinds(out)
    ic.tiles_mod.write(out)
    ic.bake(data, out, "mayaguez")
    return out


def test_the_whole_town_is_there_and_faces_out(baked, tmp_path):
    rep = G.export(baked, "mayaguez", tmp_path / "town.glb", px=64)
    head = json.loads((baked / "isla_casas_mayaguez.json").read_text())
    assert rep["triangles"] == sum(e[4] // 3 for p in ("far", "near", "cut") for e in head["parts"][p].values())
    g, get = read(tmp_path / "town.glb")
    seen, cut, area = 0, 0, 0.0
    for p in g["meshes"][0]["primitives"]:
        v, n, t = get(p["attributes"]["POSITION"]), get(p["attributes"]["NORMAL"]), get(p["indices"]).reshape(-1, 3)
        c = np.cross(v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]])
        assert ((c * n[t[:, 0]]).sum(1) > 0).all()                    # counter-clockwise from the side it looks to
        seen, area = seen + len(t), area + np.linalg.norm(c, axis=1).sum() / 2
        cut += len(t) if g["materials"][p["material"]].get("alphaMode") == "MASK" else 0
    assert seen == rep["triangles"] and cut == sum(e[4] // 3 for e in head["parts"]["cut"].values())
    P = G.triangles(baked, "mayaguez")[1]
    assert area == pytest.approx(np.linalg.norm(np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]), axis=1).sum() / 2, rel=1e-4)
    looks = [m["name"] for m in g["materials"]]
    assert len(set(looks)) == len(looks) and any("__" in m for m in looks)


def street(baked):
    """The town's triangles, its houses and lamps, which lamp each triangle is of, and which lamps stand by a house."""
    plan = json.loads((baked / "isla_casas_mayaguez_plan.json").read_text())
    houses, posts = [np.array(b["poly"], float) for b in plan["buildings"]], np.array([np.mean(s["q"], 0) for s in plan["street"]])
    T = G.triangles(baked, "mayaguez")[1]
    return plan, T, houses, posts, G._street(plan, T), np.min([G._away(posts, h) for h in houses], 0) < 3.0


def test_a_box_takes_whole_houses(baked, tmp_path, capsys):
    """Two halves of the town are the town, but for the lamps that stand by no house."""
    ox, oz = ORIGIN["mayaguez"][0]
    x = float(np.median(G.triangles(baked, "mayaguez")[1][:, :, 0]))
    whole = G.export(baked, "mayaguez", tmp_path / "a.glb", px=64)["triangles"]
    left, right = (G.export(baked, "mayaguez", tmp_path / "b.glb", b, 64) for b in ((ox - 500, oz - 500, ox + x, oz + 500), (ox + x, oz - 500, ox + 500, oz + 500)))
    _, _, _, _, lamp, by_a_house = street(baked)
    alone = np.isin(lamp, np.nonzero(~by_a_house)[0]).sum()
    assert left["triangles"] + right["triangles"] == whole - alone and min(left["triangles"], right["triangles"]) > 0
    assert G.main([str(baked), "mayaguez", str(tmp_path / "c.glb"), "--box", "0,0,1,1"]) == 2 and "no house" in capsys.readouterr().err
    assert G.main([str(baked), "mayaguez", str(tmp_path / "c.glb"), "--box", "0,0,1"]) == 2
    assert ox < 0 and G.main([str(baked), "mayaguez", str(tmp_path / "c.glb"), "--box", f"{ox - 500},{oz - 500},{ox + x},{oz + 500}", "--px", "64"]) == 0
    assert (tmp_path / "c.glb").stat().st_size == left["bytes"]


@pytest.mark.skipif(not (NODE / "node_modules" / "gltf-validator").exists() or not shutil.which("node"), reason="Khronos validator not installed (tools/node)")
def test_khronos_finds_nothing(baked, tmp_path):
    ox, oz = ORIGIN["mayaguez"][0]
    G.export(baked, "mayaguez", tmp_path / "town.glb", (ox - 20, oz - 20, ox + 20, oz + 20), 64)
    r = subprocess.run(["node", str(NODE / "validate.mjs"), str(tmp_path / "town.glb")], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0 and "errors 0 warnings 0" in r.stdout, r.stdout + r.stderr


def test_each_wall_and_each_lamp_goes_with_one_house_and_whole(baked):
    """Two houses touch: what each of the two shows on that line is its own wall. A lamp comes whole, with the house its post is
    nearest to, or not at all. One house at a time makes the whole town, but for the lamps that stand by no house."""
    plan, T, houses, posts, lamp, by_a_house = street(baked)
    assert len(posts) == 7 and 0 < by_a_house.sum() < 7 and np.bincount(lamp[lamp >= 0]).min() > 10
    seen, touching, lit = 0, 0, np.zeros(len(posts), int)
    for k, h in enumerate(houses):
        mid = (h.min(0) + h.max(0)) / 2 + np.array(ORIGIN["mayaguez"][0])
        P, n = (G.triangles(baked, "mayaguez", (*(mid - 0.01), *(mid + 0.01)))[i] for i in (1, 3))
        seen += len(P)
        mine = G._street(plan, P)
        lit += [int((mine == i).sum() > 0) for i in range(len(posts))]
        assert all((mine == i).sum() in (0, (lamp == i).sum()) for i in range(len(posts))), k
        up = (np.abs(n[:, 1]) < 0.1) & (mine < 0)
        behind = P[up].mean(1)[:, [0, 2]] - 0.05 * n[up][:, [0, 2]]
        for j, other in enumerate(houses):
            if j != k and G._away(h, other).min() < 0.01:
                touching += 1
                assert not ((G._away(behind, other) == 0) & (G._away(behind, h) > 0)).any(), (k + 1, j + 1)
    assert touching > 4 and lit.tolist() == by_a_house.astype(int).tolist()
    assert seen == len(T) - np.isin(lamp, np.nonzero(~by_a_house)[0]).sum()


def test_a_house_alone_brings_all_that_hangs_on_it(baked, tmp_path):
    """Its balcony leans over the street, past the box round its footprint, and comes along; the house beside it does not."""
    plan = json.loads((baked / "isla_casas_mayaguez_plan.json").read_text())
    b = next(r["b"] for r in plan["relief"] if r["kind"] == "balcony")
    poly = np.array(plan["buildings"][b - 1]["poly"])
    mid = (poly.min(0) + poly.max(0)) / 2 + np.array(ORIGIN["mayaguez"][0])
    P, cut = (G.triangles(baked, "mayaguez", (*(mid - 0.05), *(mid + 0.05)))[k] for k in (1, 6))
    away = G._away(P.mean(1)[:, [0, 2]], poly)
    assert cut.any() and 0.3 < away.max() < 1.6 and (away[~cut] < 1.2).all()
    others = [G._away(P.mean(1)[:, [0, 2]], q["poly"]) for q in plan["buildings"] if q["b"] != b]
    assert (away <= np.min(others, 0)).all()
