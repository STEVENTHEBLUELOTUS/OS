"""Garment Grow (Round 2, V9.10.4): garments grown from a rigged body's surface, and the wrap step.

The wrap test is the failing-first case: a tube with a narrow groove (the jeans' waistband fold and the armpits of the
playtest hero, in small) offset along its vertex normals folds over itself in the groove; wrap() smooths the cloth and
projects it back out to the offset, so no face is flipped and every vertex is at least the offset outside.
The grow tests run the El Roble tee on the capsule figure of tests/fitrig_synth.py (a real fitted UAL65 rig).
"""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "acceptance"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import edon_anim as ea  # noqa: E402
import edon_garment as eg  # noqa: E402
import garment_grow as gg  # noqa: E402
import garment_synth as gs  # noqa: E402
from edon_fit_rig import accessor  # noqa: E402

TOOL = ROOT / "acceptance" / "garment_grow.py"


def grooved_tube(rings=12, seg=96, r=0.10, depth=0.03, width=0.12, length=0.6):
    """An open tube along y with a narrow groove down its front (welded, outward normals)."""
    th = np.linspace(0, 2 * np.pi, seg, endpoint=False)
    rad = r - depth * np.exp(-(np.angle(np.exp(1j * th)) / width) ** 2)
    ys = np.linspace(0, length, rings)
    P = np.array([[rad[j] * np.sin(th[j]), y, rad[j] * np.cos(th[j])] for y in ys for j in range(seg)])
    F = []
    for i in range(rings - 1):
        for j in range(seg):
            a, b = i * seg + j, i * seg + (j + 1) % seg
            c, d = a + seg, b + seg
            F += [[a, c, b], [b, c, d]]
    F = np.array(F)
    return P, F, eg.vertex_normals(P, F)


def flipped_faces(P, F, ref_P):
    n0 = np.cross(ref_P[F[:, 1]] - ref_P[F[:, 0]], ref_P[F[:, 2]] - ref_P[F[:, 0]])
    n1 = np.cross(P[F[:, 1]] - P[F[:, 0]], P[F[:, 2]] - P[F[:, 0]])
    return int(((n0 * n1).sum(1) < 0).sum())


def outside_distance(X, P, F, N):
    tri, bary, _ = eg.closest_points(X, P, F)
    c = np.einsum("vk,vkd->vd", bary, P[F[tri]])
    n = np.einsum("vk,vkd->vd", bary, N[F[tri]])
    n /= np.linalg.norm(n, axis=1, keepdims=True)
    return ((X - c) * n).sum(1)


def test_offset_alone_folds_in_a_groove_and_wrap_removes_the_fold():
    P, F, N = grooved_tube()
    gap = 0.02
    offset_only = P + gap * N
    assert flipped_faces(offset_only, F, P) > 0                  # the fold the g8 garments had at the waist
    loops, adj = gg._boundary_cycles(F)
    W, st = gg.wrap(offset_only, F, P, F, N, gap, iters=12, hem_adj=adj)
    assert flipped_faces(W, F, P) == 0
    assert outside_distance(W, P, F, N).min() >= 0.97 * gap
    assert st["wrap_iters"] == 12 and st["wrap_moved_max_m"] > 0
    # the hem rings keep their height: a hem vertex moves only along its loop and out
    ends = np.r_[np.arange(96), np.arange(11 * 96, 12 * 96)]
    assert np.abs(W[ends, 1] - P[ends, 1]).max() < 1e-9


def test_wrap_zero_is_the_offset_alone():
    P, F, N = grooved_tube()
    W, st = gg.wrap(P + 0.02 * N, F, P, F, N, 0.02, iters=0)
    assert np.array_equal(W, P + 0.02 * N) and st["wrap_iters"] == 0


@pytest.fixture(scope="module")
def body():
    return gs.body_rig()


@pytest.fixture(scope="module")
def tee(body, tmp_path_factory):
    out = tmp_path_factory.mktemp("grow")
    rep = gg.grow_set(body, out, "el_roble", {"tee"}, wrap_iters=12)
    return rep, out


def _garment(rep):
    return [r for r in rep["garments"] if r["name"] == "tee"][0]


def test_tee_on_the_capsule_figure(body, tee):
    rep, out = tee
    r = _garment(rep)
    assert r["source_type"] == "synthetic" and r["faces"] > 100 and r["hem_loops"] >= 3
    assert r["wrap_iters"] == 12 and r["wrap_pushed_last_pass"] >= 0
    assert gg.WRAP_ITERS == 0                                    # the default stays offset only (the hero: see docs)
    raw = (out / "el_roble_tee.glb").read_bytes()
    g, blob = eg.read_glb(raw)
    s = g["samplers"][0]
    assert (s["magFilter"], s["minFilter"]) == (9728, 9984)
    assert (s["wrapS"], s["wrapT"]) == (10497, 10497)            # Godot has one repeat flag: both must repeat
    pr = g["meshes"][0]["primitives"][0]
    P = accessor(g, blob, pr["attributes"]["POSITION"])
    Nn = accessor(g, blob, pr["attributes"]["NORMAL"])
    inv, n = ea.weld(P)
    assert n < len(P)                                            # the front seam has u + 1 copies
    for v in np.flatnonzero(np.bincount(inv) > 1)[:50]:
        rows = np.flatnonzero(inv == v)
        assert np.abs(Nn[rows] - Nn[rows[0]]).max() < 1e-6      # copies share the welded normal (no lighter seam)
    bv = g["bufferViews"][g["images"][0]["bufferView"]]
    png = bytes(blob[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + 24])
    assert png[:8] == b"\x89PNG\r\n\x1a\n" and int.from_bytes(png[16:20], "big") == 128


def test_wrapped_tee_stays_outside_the_body_it_was_cut_from(body, tee):
    rep, out = tee
    rig = ea.Rig(body)
    g, blob = eg.read_glb((out / "el_roble_tee.glb").read_bytes())
    P = accessor(g, blob, g["meshes"][0]["primitives"][0]["attributes"]["POSITION"])
    d = outside_distance(P, rig.P, rig.F, eg.vertex_normals(rig.P, rig.F))
    gap = _garment(rep)["offset_m"]
    assert np.percentile(d, 1) > 0.5 * gap                      # outside the closest body surface (pre-wrap: folds)


def test_cli_wrap_option(body, tmp_path):
    f = tmp_path / "body.glb"
    f.write_bytes(body)
    p = subprocess.run([sys.executable, "-I", str(TOOL), "grow", str(f), str(tmp_path / "o"), "--only", "tee",
                        "--json", str(tmp_path / "r.json")], capture_output=True, text=True, timeout=600)
    assert p.returncode == 0, p.stdout + p.stderr
    r = json.loads((tmp_path / "r.json").read_text())
    assert [x["wrap_iters"] for x in r["garments"]] == [0]      # the CLI default: offset only
