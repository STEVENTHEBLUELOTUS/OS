"""Body hull (V9.10.5, Round 3): a dressed body's outside as one closed shell, skinned like the body.

Needs scikit-image and fast-simplification (pip, the ipctk venv); skipped without them. Failing-first: the tool did
not exist on V9.10.4, where the El Roble garments grown from the hero crossed it 57-241 times at rest.
The fixture body is the V9.2.11 capsule figure: a union of overlapping capsules (19 edge shells, 680 self-crossings
welded), so it has inner surfaces like the dressed hero.
"""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("skimage")
pytest.importorskip("fast_simplification")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "acceptance"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import body_hull as bh  # noqa: E402
import edon_anim as ea  # noqa: E402
import edon_garment as eg  # noqa: E402
import garment_synth as gs  # noqa: E402

TOOL = ROOT / "acceptance" / "body_hull.py"


@pytest.fixture(scope="module")
def figure():
    return gs.body_rig()


@pytest.fixture(scope="module")
def hull(figure):
    return bh.build(figure, voxel=0.01, faces=3000)


def test_the_capsule_figure_becomes_one_closed_shell_without_its_inner_surfaces(figure, hull):
    r = ea.Rig(figure)
    assert eg._edge_shells(r.P, r.F)[1] > 1                                # the input: many shells
    glb, rep = hull
    assert rep["result"] == "PASS" and rep["edge_shells"] == 1 and rep["edges_not_2"] == 0 and rep["closed"]
    assert rep["euler"] == 2 and rep["genus"] == 0
    assert rep["body_inner_faces"] > 100                                   # faces no outside air reaches
    h = ea.Rig(glb)
    assert len(h.F) == rep["faces"] and eg._edge_shells(h.P, h.F)[1] == 1
    assert rep["body_outside_hull"]["max_m"] < 0.02 and rep["hull_outside_body_median_m"] < 0.01
    if rep["self_crossings_rest"] is not None:                             # ipctk in the venv
        inv, n = ea.weld(r.P, 1e-5)
        rv = np.zeros(n, np.int64)
        rv[inv[::-1]] = np.arange(len(inv))[::-1]
        assert bh.self_crossings(r.P[rv], inv[r.F]) > 0 and rep["self_crossings_rest"] == 0


def test_the_hull_keeps_the_skeleton_and_clips_and_takes_weights_from_the_body(figure, hull):
    glb, _ = hull
    b, h = ea.Rig(figure), ea.Rig(glb)
    assert h.joint_names == b.joint_names and [c.name for c in h.clips] == [c.name for c in b.clips]
    assert np.allclose(h.ibm, b.ibm)
    assert np.allclose(h.W.sum(1), 1.0, atol=1e-5) and h.J.shape[1] == 4
    # the dominant joint of each hull vertex is the dominant joint of the body's nearest outer point
    from scipy.spatial import cKDTree
    _, nearest = cKDTree(b.P).query(h.P)
    same = h.J[np.arange(len(h.P)), h.W.argmax(1)] == b.J[nearest, b.W[nearest].argmax(1)]
    assert same.mean() > 0.85
    # and it moves with them: the hull's wrist follows the body's wrist in a clip
    clip = b.clips[0]
    t = b.frames(clip, 5.0, lo=2, hi=4)
    _, Mb = b.pose(clip, t)
    _, Mh = h.pose(clip, t)
    assert np.allclose(Mb, Mh)


def test_a_decimation_fold_is_removed_whole():
    V = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1], [1, 1, 1]], float)
    F = np.array([[0, 1, 2], [0, 2, 3], [1, 3, 2], [0, 3, 1], [1, 2, 4], [1, 4, 2]])   # the last two: a fold
    V2, F2, removed = bh.drop_folds(V, F)
    assert removed == 2 and len(F2) == 4 and len(V2) == 4                  # vertex 4 is gone with the fold


def test_cli_build_writes_the_hull_and_refuses_bad_input(figure, tmp_path):
    (tmp_path / "body.glb").write_bytes(figure)

    def run(*a):
        return subprocess.run([sys.executable, "-I", str(TOOL), *a], capture_output=True, text=True, timeout=600)
    p = run("build", str(tmp_path / "body.glb"), str(tmp_path / "hull.glb"), "--voxel", "0.012", "--faces", "2000",
            "--json", str(tmp_path / "r.json"))
    assert p.returncode == 0, p.stdout + p.stderr
    rep = json.loads((tmp_path / "r.json").read_text())
    assert rep["result"] == "PASS" and rep["faces"] <= 2000 and "PASS" in p.stdout
    assert ea.Rig((tmp_path / "hull.glb").read_bytes()).names[0]
    (tmp_path / "bad.glb").write_bytes(b"not a glb")
    assert run("build", str(tmp_path / "bad.glb"), str(tmp_path / "x.glb")).returncode == 2
    assert run().returncode == 2


def test_a_bubble_pinched_off_at_a_vertex_is_removed():
    # a closed box of 12 faces (shell 1) plus a tetrahedron (4 faces) sharing one vertex with it
    bv = np.array([[x, y, z] for x in (0, 1) for y in (0, 1) for z in (0, 1)], float)
    bf = np.array([[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6],
                   [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]])
    tv = np.array([[1.1, 1.1, 1.0], [1.2, 1.0, 1.0], [1.1, 1.2, 1.1]], float)       # with box vertex 7 (1, 1, 1)
    V = np.vstack([bv, tv])
    tf = np.array([[7, 8, 9], [7, 9, 10], [7, 10, 8], [8, 10, 9]])
    F = np.vstack([np.repeat(bf, 10, axis=0), tf])          # the box's faces repeated so the bubble is < 1%
    V2, F2, removed = bh.drop_crumbs(V, F, frac=0.05)
    assert removed == 4 and len(V2) == 8 and len(F2) == 120
    V3, F3, removed3 = bh.drop_crumbs(bv, bf)                # one shell: nothing removed
    assert removed3 == 0 and len(F3) == 12
