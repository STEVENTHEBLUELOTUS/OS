"""V9.10.3 (AgentGPT's 12-19 outfits pack, graded 12-20): Garment Studio orients inward-wound garments and pushes
the cloth out where the body breaks through at rest; outfit_prep.py splits a dressed static GLB into garment GLBs in
a rig's bind frame (vertex colours baked into materials, footwear centred on the feet, cylinder UVs).

Failing-first: on the V9.7 code an inward-wound garment is written inward (the CLI had no orientation) and a garment
the body breaks through keeps its rest pokes (the CLI had no push); both tests fail there and pass here.
"""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "acceptance"))
import edon_anim as ea  # noqa: E402
import edon_garment as eg  # noqa: E402
import fitrig_synth as fs  # noqa: E402
import garment_synth as gs  # noqa: E402
import outfit_prep as op  # noqa: E402
from edon_fit_rig import accessor  # noqa: E402

TOOL = ROOT / "acceptance" / "garment_studio.py"
PREP = ROOT / "acceptance" / "outfit_prep.py"


@pytest.fixture(scope="module")
def leg():
    return gs.leg_rig(49)


def _inward(garment_raw):
    """The same garment with every face reversed and every normal negated (wound into the body)."""
    g = eg.load_garment(garment_raw)
    N = np.vstack([p["N"] for p in g["prims"]])
    return gs._static(g["P"], -N, g["F"][:, ::-1], "Trousers", True)


def _garment_mesh(out_raw, name="Garment"):
    g, blob = eg.read_glb(out_raw)
    pr = [m for m in g["meshes"] if m["name"] == name][0]["primitives"][0]
    P = accessor(g, blob, pr["attributes"]["POSITION"]).astype(float)
    F = accessor(g, blob, pr["indices"]).astype(np.int64).reshape(-1, 3)
    N = accessor(g, blob, pr["attributes"]["NORMAL"]).astype(float)
    return P, F, N


def _cli(tmp_path, body, garment, *extra):
    b, gm, out = tmp_path / "body.glb", tmp_path / "garment.glb", tmp_path / "out.glb"
    b.write_bytes(body)
    gm.write_bytes(garment)
    p = subprocess.run([sys.executable, "-I", str(TOOL), "fit", str(b), str(gm), str(out), "--json",
                        str(tmp_path / "r.json"), "--write-failed", *extra], capture_output=True, text=True, timeout=600)
    return p, json.loads((tmp_path / "r.json").read_text()), out.read_bytes()


def test_cli_writes_an_inward_garment_facing_out(tmp_path, leg):
    p, rep, out = _cli(tmp_path, leg, _inward(gs.sleeve(leg)))
    P, F, N = _garment_mesh(out)
    body = ea.Rig(leg)
    corr = eg.correspond(body.P, P, F, body.height)
    assert not corr["flipped"], p.stdout                       # V9.7 wrote it as given: inward
    fn = eg.tri_normals(P, F)
    vn = N[F].mean(1)
    assert (np.einsum("ij,ij->i", fn, vn) > 0).mean() > 0.99    # the normals turned with the winding
    o = rep["fixes"]["orient"]
    assert o["components"] == 1 and o["flipped_components"] == 1 and o["flipped_faces"] == len(F)
    assert rep["result"] == "PASS", rep["gates"]


def test_python_default_keeps_v97_winding(leg):
    rep, out = eg.fit(leg, _inward(gs.sleeve(leg)), cull=True)
    P, F, _ = _garment_mesh(out)
    body = ea.Rig(leg)
    assert eg.correspond(body.P, P, F, body.height)["flipped"]      # rollback path: as given
    assert rep["fixes"] == {}


def test_cli_pushes_the_cloth_out_where_the_body_breaks_through(tmp_path, leg):
    garment = gs.sleeve(leg, poke=0.01)
    p, rep, out = _cli(tmp_path, leg, garment)
    assert rep["poke_through"]["rest_vertices"] == 0, p.stdout          # V9.7: >= 10 at rest, ~1 cm out
    assert rep["result"] == "PASS", rep["gates"]
    pu = rep["fixes"]["push_out"]
    assert pu["pokes_per_pass"][0] >= 10 and pu["pokes_per_pass"][pu["kept_pass"]] == 0
    src = eg.load_garment(garment)["P"]
    P, _, _ = _garment_mesh(out)
    move = np.linalg.norm(P - src, axis=1)
    H = ea.Rig(leg).height
    assert move.max() <= eg.PUSH_MAX_FRAC * H + 1e-6                  # bounded
    far = np.abs(src[:, 1] - np.median(src[:, 1])) > 0.06 + eg.PUSH_RADIUS_FRAC * H + 0.05
    assert move[far].max() < 1e-6                                       # the rest of the garment is untouched


def test_clean_garment_unchanged_by_the_fixes(leg):
    a = eg.fit(leg, gs.sleeve(leg), cull=True)[1]
    b_rep, b = eg.fit(leg, gs.sleeve(leg), cull=True, orient=True, push=True)
    assert a == b                                                       # byte for byte
    assert b_rep["fixes"]["orient"]["flipped_components"] == 0
    assert b_rep["fixes"]["push_out"]["vertices_moved"] == 0


def test_closed_shells_are_not_inflated(leg):
    """A closed component (a shoe, a watch case) is a rigid accessory: push_out leaves it whole."""
    body = ea.Rig(leg)
    ring = gs.sleeve(leg, y0=0.5, y1=0.62, offset=-0.004)              # a band inside the leg: every vertex pokes
    g = eg.load_garment(ring)
    P, F = g["P"], g["F"]
    # close the band into a shell by capping both hems (fan to each hem's centre; welded by position)
    loops, _, _ = eg.boundary_loops(P, F)
    P2, F2, n = [P], [F], len(P)
    for L, closed in loops:
        assert closed
        k = len(L)
        P2 += [L, L.mean(0, keepdims=True)]
        F2.append(np.array([[n + i, n + (i + 1) % k, n + k] for i in range(k)]))
        n += k + 1
    P2, F2 = np.vstack(P2), np.vstack(F2)
    assert eg._closed_signed_volume(P2, F2) is not None
    newP, rep = eg.push_out(P2, F2, body.P, body.height)
    assert rep["closed_components_kept"] == 1 and rep["vertices_moved"] == 0 and np.array_equal(newP, P2)


# ---------------------------------------------------------------- outfit_prep
def _dressed(base_scale=0.5, offset=None):
    """A static 'dressed' GLB: the leg rig's bind mesh as the base node (scaled), a two-colour garment node in world
    space (vertex colours), and the rig itself."""
    leg = gs.leg_rig(25)
    rig = ea.Rig(leg)
    base_P = rig.P.copy() + (offset if offset is not None else 0.0)
    gar = eg.load_garment(gs.sleeve(leg, y0=0.2, y1=0.9))
    gP = gar["P"] * base_scale                                    # world space = base space x base_scale
    col = np.where((gP[:, 1] > np.median(gP[:, 1]))[:, None], [[0.9, 0.1, 0.1]], [[0.1, 0.1, 0.9]])
    g = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0, 1]}],
         "nodes": [{"name": "base", "mesh": 0, "scale": [base_scale] * 3}, {"name": "pants", "mesh": 1}],
         "meshes": [], "accessors": [], "bufferViews": [], "materials": [{"name": "vc"}]}
    chunks = []
    g["meshes"].append({"name": "base", "primitives": [{"attributes": {
        "POSITION": fs._acc(g, chunks, base_P.astype("<f4"), 5126, "VEC3", 34962, True)},
        "indices": fs._acc(g, chunks, rig.F.reshape(-1).astype("<u4"), 5125, "SCALAR", 34963)}]})
    g["meshes"].append({"name": "pants", "primitives": [{"attributes": {
        "POSITION": fs._acc(g, chunks, gP.astype("<f4"), 5126, "VEC3", 34962, True),
        "COLOR_0": fs._acc(g, chunks, col.astype("<f4"), 5126, "VEC3", 34962)},
        "indices": fs._acc(g, chunks, gar["F"].reshape(-1).astype("<u4"), 5125, "SCALAR", 34963), "material": 0}]})
    return fs._glb(g, chunks), leg, gar


def test_prep_puts_the_garment_in_the_rig_bind_frame_with_colours():
    raw, leg, gar = _dressed()
    rep, out = op.prep(raw, "base", rig_raw=leg)
    assert rep["result"] == "PASS" and rep["frames"]["base_to_rig_max_m"] < 1e-5
    g = eg.load_garment(out["pants"])
    P = g["P"]
    u = lambda X: np.unique(np.round(X, 4), axis=0)                            # colour split duplicates seam vertices
    assert np.array_equal(u(P), u(gar["P"]))                                    # x 1/0.5 back to the bind frame
    cols = sorted(tuple(round(c, 2) for c in m["pbrMetallicRoughness"]["baseColorFactor"][:3])
                  for m in g["g"]["materials"])
    assert cols == [(0.1, 0.1, 0.9), (0.9, 0.1, 0.1)] and len(g["prims"]) == 2


def test_prep_refuses_a_base_that_is_not_the_rig_bind_mesh():
    raw, leg, _ = _dressed(offset=np.array([0.0, 0.0, 0.01]))
    rep, _ = op.prep(raw, "base", rig_raw=leg)
    assert rep["result"] == "FAIL" and not rep["gates"]["frames_agree"]


def test_prep_cli_writes_nothing_on_a_failed_gate(tmp_path):
    raw, leg, _ = _dressed(offset=np.array([0.0, 0.0, 0.01]))
    (tmp_path / "d.glb").write_bytes(raw)
    (tmp_path / "r.glb").write_bytes(leg)
    p = subprocess.run([sys.executable, "-I", str(PREP), str(tmp_path / "d.glb"), str(tmp_path / "out"), "--base", "base",
                        "--rig", str(tmp_path / "r.glb")], capture_output=True, text=True, timeout=300)
    assert p.returncode == 3 and not (tmp_path / "out").exists()


def test_cylinder_uv_is_metric_and_splits_the_seam():
    raw, leg, _ = _dressed()
    rep, out = op.prep(raw, "base", uv="cylinder")
    g, blob = eg.read_glb(out["pants"])
    for pr in g["meshes"][0]["primitives"]:
        uv = accessor(g, blob, pr["attributes"]["TEXCOORD_0"]).astype(float)
        F = accessor(g, blob, pr["indices"]).astype(np.int64).reshape(-1, 3)
        span = uv[F][:, :, 0].max(1) - uv[F][:, :, 0].min(1)
        P = accessor(g, blob, pr["attributes"]["POSITION"]).astype(float)
        r = np.median(np.linalg.norm(P[:, [0, 2]] - P[:, [0, 2]].mean(0), axis=1))
        assert span.max() < 0.5 * (2 * np.pi * r / op.UV_TILE)            # no face wraps across the seam
    assert rep["groups"]["pants"]["uv"]["seam_faces"] > 0


def _box(c, size):
    o = np.array([[x, y, z] for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)], float) * size / 2 + c
    F = np.array([[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6],
                  [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]])
    return o, F


def test_center_on_feet_moves_footwear_over_the_feet():
    """Two 'shoes' placed 5 cm too wide and 3 cm forward are moved over the rig's feet (by side); heights kept."""
    leg = gs.leg_rig(25)
    rig = ea.Rig(leg)
    boxes = op.feet_boxes(leg)
    scale = 0.5
    parts = []
    for sgn in (1, -1):
        lo, hi = boxes[sgn]
        c = (lo + hi) / 2 + [0.05 * sgn, 0.0, 0.03]
        c[0] = max(c[0], 0.01) if sgn > 0 else min(c[0], -0.01)     # keep each shoe on its own side of x = 0
        parts.append(_box(c, np.array([0.02, 0.02, 0.04])))
    sP = np.vstack([parts[0][0], parts[1][0]]) * scale              # world space
    sF = np.vstack([parts[0][1], parts[1][1] + 8])
    g = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0, 1]}],
         "nodes": [{"name": "base", "mesh": 0, "scale": [scale] * 3}, {"name": "shoes", "mesh": 1}],
         "meshes": [], "accessors": [], "bufferViews": []}
    chunks = []
    g["meshes"].append({"name": "base", "primitives": [{"attributes": {
        "POSITION": fs._acc(g, chunks, rig.P.astype("<f4"), 5126, "VEC3", 34962, True)},
        "indices": fs._acc(g, chunks, rig.F.reshape(-1).astype("<u4"), 5125, "SCALAR", 34963)}]})
    g["meshes"].append({"name": "shoes", "primitives": [{"attributes": {
        "POSITION": fs._acc(g, chunks, sP.astype("<f4"), 5126, "VEC3", 34962, True)},
        "indices": fs._acc(g, chunks, sF.reshape(-1).astype("<u4"), 5125, "SCALAR", 34963)}]})
    raw = fs._glb(g, chunks)
    rep, out = op.prep(raw, "base", {"shoes": ["shoes"]}, rig_raw=leg, center_feet="shoes")
    assert rep["result"] == "PASS"
    P = eg.load_garment(out["shoes"])["P"]
    for sgn in (1, -1):
        lo, hi = boxes[sgn]
        q = P[np.sign(P[:, 0]) == sgn]
        assert np.allclose(((q.min(0) + q.max(0)) / 2)[[0, 2]], ((lo + hi) / 2)[[0, 2]], atol=1e-5)
    assert np.allclose(np.sort(P[:, 1]), np.sort(sP[:, 1] / scale), atol=1e-6)       # heights kept
    shifts = rep["feet_shift_m"]
    assert abs(shifts["left(+x)"][2] + 0.03) < 1e-3 and abs(shifts["right(-x)"][2] + 0.03) < 1e-3


def test_prep_refuses_center_on_feet_without_a_rig():
    raw, _, _ = _dressed()
    with pytest.raises(op.PrepError):
        op.prep(raw, "base", {"pants": ["pants"]}, center_feet="pants")
