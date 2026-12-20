"""V9.7 (Sigma 12-14, item 2): Garment Studio V1 (edon_garment.py, acceptance/garment_studio.py).

A clean single-surface body (a 1.2 m leg tube on thigh_l / calf_l / foot_l, tests/garment_synth.py) and trousers cut
from it: a clean fit passes; an inward patch pokes through at rest and in poses and is caught (and --cull removes the
body faces under it); a tight garment on a coarse mesh pokes in poses; coarse knees fail the 108-triangle rule;
hems must be closed (and match the source); "GTA_SA" anywhere fails; the merged GLB passes Khronos; a texture variant
changes no geometry or weight byte.
"""
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import edon_anim as ea  # noqa: E402
import edon_garment as eg  # noqa: E402
import garment_synth as gs  # noqa: E402
from edon_fit_rig import accessor  # noqa: E402

TOOL = ROOT / "acceptance" / "garment_studio.py"
NODE = shutil.which("node")
VALIDATOR = ROOT / "tools" / "node" / "validate.mjs"
HAVE_VALIDATOR = NODE is not None and (ROOT / "tools" / "node" / "node_modules" / "gltf-validator").exists()


@pytest.fixture(scope="module")
def leg():
    return gs.leg_rig(49)


@pytest.fixture(scope="module")
def clean_fit(leg):
    return eg.fit(leg, gs.sleeve(leg), cull=True)


def _khronos(tmp_path, data, name="x.glb"):
    f = tmp_path / name
    f.write_bytes(data)
    p = subprocess.run([NODE, str(VALIDATOR), str(f)], capture_output=True, text=True, timeout=120)
    return p.stdout + p.stderr


def test_clean_trousers_pass(clean_fit, leg):
    rep, out = clean_fit
    assert rep["result"] == "PASS", rep["gates"]
    assert rep["poke_through"]["rest_vertices"] == 0 and rep["poke_through"]["pose_vertices"] == 0
    assert [h["vertices"] for h in rep["hems"]] == [16, 16] and all(h["closed"] for h in rep["hems"])
    assert rep["knees"]["l"]["covered"] and rep["knees"]["l"]["triangles"] >= 108 and rep["knees"]["l"]["rings"] >= 3
    assert rep["body_under_garment"]["faces_culled"] > 0
    g, _ = eg.read_glb(out)
    node = [n for n in g["nodes"] if n.get("name") == "Garment"][0]
    assert node["skin"] == 0 and "translation" not in node and g["nodes"].index(node) in g["scenes"][0]["nodes"]
    body = ea.Rig(leg)
    merged = ea.Rig(out)                                         # the body is still the biggest skinned mesh
    assert len(merged.F) == len(body.F) - rep["body_under_garment"]["faces_culled"]
    assert len(g["materials"]) == 1 and len(g["images"]) == 1


def test_garment_weights_blend_across_the_knee(clean_fit):
    _, out = clean_fit
    g, blob = eg.read_glb(out)
    pr = [m for m in g["meshes"] if m["name"] == "Garment"][0]["primitives"][0]
    P = accessor(g, blob, pr["attributes"]["POSITION"])
    J = accessor(g, blob, pr["attributes"]["JOINTS_0"]).astype(int)
    W = accessor(g, blob, pr["attributes"]["WEIGHTS_0"])
    assert np.allclose(W.sum(1), 1, atol=1e-5)
    knee = np.abs(P[:, 1] - 0.4) < 0.02
    calf = ((J == 1) * W).sum(1)
    assert (calf[knee] > 0.1).all() and (calf[knee] < 0.9).all()          # both bones at the knee: no hard cut
    inv, _ = ea.weld(P)
    for v in np.unique(inv):
        rows = np.flatnonzero(inv == v)
        if len(rows) > 1:
            D = [dict(zip(J[r], W[r])) for r in rows]
            assert all(abs(D[0].get(k, 0) - d.get(k, 0)) < 1e-5 for d in D[1:] for k in set(D[0]) | set(d))


def test_poke_through_is_caught_and_culling_removes_it(leg):
    garment = gs.sleeve(leg, poke=0.01)
    rep, _ = eg.fit(leg, garment)
    assert rep["result"] == "FAIL" and not rep["gates"]["poke_rest"] and not rep["gates"]["poke_poses"]
    assert rep["poke_through"]["rest_vertices"] >= 10 and 0.008 < rep["poke_through"]["rest_max_outside_m"] < 0.012
    rep, _ = eg.fit(leg, garment, cull=True)
    assert rep["result"] == "PASS" and rep["poke_through"]["rest_vertices"] == 0


def test_tight_garment_on_coarse_mesh_pokes_in_poses():
    body = gs.leg_rig(13)
    rep, _ = eg.fit(body, gs.sleeve(body, offset=0.002), cull=True)
    assert rep["poke_through"]["rest_vertices"] == 0 and rep["poke_through"]["pose_vertices"] > 0
    assert not rep["gates"]["poke_poses"]


def test_knee_rule(leg):
    body = gs.leg_rig(25)
    rep, _ = eg.fit(body, gs.sleeve(body), cull=True)
    assert rep["knees"]["l"]["triangles"] < 108 and not rep["gates"]["knees"]
    rep, _ = eg.fit(leg, gs.sleeve(leg, y0=0.6), cull=True)          # shorts above the knee: rule not applied
    assert rep["knees"]["l"] == {"covered": False} and rep["gates"]["knees"]


def test_hems_open_and_source_offset(leg):
    rep, _ = eg.fit(leg, gs.sleeve(leg), source_raw=gs.sleeve(leg), cull=True)
    assert rep["gates"]["hems_match_source"] and max(h["source_offset_frac"] for h in rep["hems"]) < 1e-4
    rep, _ = eg.fit(leg, gs.sleeve(leg), source_raw=gs.sleeve(leg, y0=0.16), cull=True)
    assert not rep["gates"]["hems_match_source"]                       # the hem moved 6 cm (5% of the height)
    body = gs.body_rig()                                               # capsule figure: a jagged sleeveless cut
    rep, out = eg.fit(body, gs.shirt(body))
    assert rep["result"] == "FAIL" and not rep["gates"]["hems_closed"] and not rep["gates"]["poke_rest"]
    assert out[:4] == b"glTF"                                          # still written for inspection on request


def test_names_gate(leg):
    rep, _ = eg.fit(leg, gs.sleeve(leg, name="GTA_SA_Pants"), name="Pants", cull=True)
    assert not rep["gates"]["names"] and any("materials" in h or "images" in h for h in rep["name_gate_hits"])
    rep, _ = eg.fit(leg, gs.sleeve(leg), cull=True, out_name="gta_sa_leg.glb")
    assert not rep["gates"]["names"] and rep["result"] == "FAIL"


def test_variant_keeps_every_geometry_byte(clean_fit):
    _, out = clean_fit
    red = eg.variant(out, "Garment", eg.png_rgb(4, 4, (200, 30, 30)))
    g0, b0 = eg.read_glb(out)
    g1, b1 = eg.read_glb(red)
    for m0, m1 in zip(g0["meshes"], g1["meshes"]):
        for p0, p1 in zip(m0["primitives"], m1["primitives"]):
            for k in p0["attributes"]:
                assert np.array_equal(accessor(g0, b0, p0["attributes"][k]), accessor(g1, b1, p1["attributes"][k]))
            assert np.array_equal(accessor(g0, b0, p0["indices"]), accessor(g1, b1, p1["indices"]))
    pr = [m for m in g1["meshes"] if m["name"] == "Garment"][0]["primitives"][0]
    tex = g1["textures"][g1["materials"][pr["material"]]["pbrMetallicRoughness"]["baseColorTexture"]["index"]]
    assert tex["source"] == len(g1["images"]) - 1 and len(g1["images"]) == len(g0["images"]) + 1


@pytest.mark.skipif(not HAVE_VALIDATOR, reason="gltf-validator not installed (cd tools/node && npm install)")
def test_outputs_pass_khronos(clean_fit, tmp_path):
    _, out = clean_fit
    assert "errors 0 warnings 0" in _khronos(tmp_path, out, "fit.glb")
    assert "errors 0 warnings 0" in _khronos(tmp_path, eg.variant(out, "Garment", eg.png_rgb(4, 4, (9, 9, 9))), "v.glb")
    body = gs.body_rig()
    _, out = eg.fit(body, gs.shirt(body), cull=True)                   # a fitted UAL65-named rig with two clips
    assert "errors 0" in _khronos(tmp_path, out, "capsule.glb")


def test_cli(tmp_path, leg):
    run = lambda *x: subprocess.run([sys.executable, "-I", str(TOOL), *map(str, x)], cwd=tmp_path,
                                    capture_output=True, text=True, timeout=300)
    (tmp_path / "leg.glb").write_bytes(leg)
    (tmp_path / "pants.glb").write_bytes(gs.sleeve(leg))
    (tmp_path / "poke.glb").write_bytes(gs.sleeve(leg, poke=0.01))
    p = run("fit", tmp_path / "leg.glb", tmp_path / "pants.glb", tmp_path / "out.glb", "--cull", "--json",
            tmp_path / "r.json")
    assert p.returncode == 0 and (tmp_path / "out.glb").exists(), p.stdout + p.stderr
    # V9.10.3: the CLI pushes the cloth out by default (tests/test_outfit_fixes_v9103.py); --no-push-out is V9.7
    p = run("fit", tmp_path / "leg.glb", tmp_path / "poke.glb", tmp_path / "bad.glb", "--no-push-out")
    assert p.returncode == 3 and not (tmp_path / "bad.glb").exists() and "poke_rest" in p.stdout
    assert run("swatch", tmp_path / "red.png", "200,30,30").returncode == 0
    p = run("variant", tmp_path / "out.glb", tmp_path / "red.glb", "--mesh", "Garment", "--texture", tmp_path / "red.png")
    assert p.returncode == 0 and (tmp_path / "red.glb").exists(), p.stdout + p.stderr
    assert run("fit", tmp_path / "leg.glb").returncode == 2
