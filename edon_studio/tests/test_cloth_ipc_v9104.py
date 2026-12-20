"""Cloth IPC check (V9.10.4, Round 2): ipctk's intersection and distance queries on a fitted garment.

Needs ipctk (pip install ipctk); skipped without it. Failing-first: the module did not exist on V9.10.3, and the
poke metric of Garment Studio passed the hero's tee at rest (1 vertex) while ipctk found 110 crossings.
"""
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ipctk = pytest.importorskip("ipctk")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "acceptance"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import cloth_ipc_check as cc  # noqa: E402
import edon_garment as eg  # noqa: E402
import garment_synth as gs  # noqa: E402

TOOL = ROOT / "acceptance" / "cloth_ipc_check.py"


def box(s=0.1):
    v = np.array([[x, y, z] for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)], float) * s
    f = np.array([[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6],
                  [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]])
    return v, f


def sheet(y, half=0.05):
    return (np.array([[-half, y, -half], [half, y, -half], [half, y, half], [-half, y, half]], float),
            np.array([[0, 1, 2], [0, 2, 3]]))


def test_a_sheet_through_the_body_crosses_and_a_lifted_one_is_clear():
    ipctk.set_num_threads(1)
    bP, bF = box()
    gP, gF = sheet(0.0)                                   # through the middle of the box
    gP = gP * np.array([3.0, 1.0, 3.0])                   # wider than the box, so it cuts all four side walls
    pair = cc.Pair(bF, gF, len(bP), len(gP))
    r, body_v = cc.check_frame(ipctk, pair, bP, gP, 0.01)
    assert r["crossings"] > 0 and r["has_intersections_agrees"] and r["min_distance_m"] is None
    assert body_v and all(v < len(bP) for v in body_v)
    gP2, gF2 = sheet(0.105)                               # 5 mm above the top face
    pair2 = cc.Pair(bF, gF2, len(bP), len(gP2))
    r2, _ = cc.check_frame(ipctk, pair2, bP, gP2, 0.01)
    assert r2["crossings"] == 0 and r2["self_crossings"] == 0 and r2["has_intersections_agrees"]
    assert r2["contact_pairs"] >= 1 and abs(r2["min_distance_m"] - 0.005) < 1e-6


def test_a_cloth_crossing_itself_is_counted():
    ipctk.set_num_threads(1)
    bP, bF = box()
    gP = np.array([[0.3, 0, 0], [0.5, 0, 0], [0.4, 0.2, 0],                 # one triangle in z = 0
                   [0.4, 0.1, -0.1], [0.4, 0.1, 0.1], [0.4, -0.1, 0.0]])    # another through it, no shared vertex
    gF = np.array([[0, 1, 2], [3, 4, 5]])
    r, _ = cc.check_frame(ipctk, cc.Pair(bF, gF, len(bP), len(gP)), bP, gP, 0.01)
    assert r["crossings"] == 0 and r["self_crossings"] >= 1


@pytest.fixture(scope="module")
def leg():
    return gs.leg_rig(49)


def test_clean_trousers_pass_and_the_poked_patch_fails(leg):
    rep, out = eg.fit(leg, gs.sleeve(leg), cull=True)
    assert rep["result"] == "PASS"
    r = cc.check(out)
    assert r["result"] == "PASS", r["totals"]
    assert r["rest"]["crossings"] == 0 and r["rest"]["self_crossings"] == 0
    assert r["totals"]["frames"] > 2 and r["totals"]["has_intersections_agrees"]
    assert r["welded_vertices"]["garment"] < len(eg.load_garment(gs.sleeve(leg))["P"])   # the UV seam was welded
    rep2, out2 = eg.fit(leg, gs.sleeve(leg, poke=0.01))     # no cull: the patch is inside the leg
    r2 = cc.check(out2)
    assert rep2["result"] == "FAIL" and r2["result"] == "FAIL" and r2["rest"]["crossings"] > 0


def test_cli_exit_codes(leg, tmp_path):
    _, good = eg.fit(leg, gs.sleeve(leg), cull=True)
    _, bad = eg.fit(leg, gs.sleeve(leg, poke=0.01))
    for name, data in (("good.glb", good), ("bad.glb", bad), ("body.glb", leg)):
        (tmp_path / name).write_bytes(data)

    def run(*a):
        return subprocess.run([sys.executable, "-I", str(TOOL), *a], capture_output=True, text=True, timeout=600)
    p = run(str(tmp_path / "good.glb"), "--json", str(tmp_path / "g.json"))
    assert p.returncode == 0 and "PASS" in p.stdout and (tmp_path / "g.json").exists()
    assert run(str(tmp_path / "bad.glb")).returncode == 3
    p = run(str(tmp_path / "good.glb"), "--clips", "NoSuchClip")
    assert p.returncode == 3 and "clips not in the file" in p.stdout
    p = run(str(tmp_path / "body.glb"))
    assert p.returncode == 3 and "one skinned mesh" in p.stdout
    assert run().returncode == 2
