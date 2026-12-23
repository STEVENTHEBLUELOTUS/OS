"""Round 3: the cloth check must not take a big garment for the body.

Failing-first: on V9.10.4 `ea.Rig` always took the skinned mesh with the most vertices as the body. A fitted GLB keeps
the body's vertex count but culls its faces; El Roble's jumpsuit grown from the clean hull (1,951 vertices) outnumbered
the hero's mesh, so `cloth_ipc_check.py --garment ElRoble_jumpsuit` refused the file ("no skinned mesh named
'ElRoble_jumpsuit' (have ['Dreadlock_Jeans'])"): the jumpsuit had been taken for the body.
"""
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
import garment_synth as gs  # noqa: E402


@pytest.fixture(scope="module")
def dense_on_coarse():
    coarse = gs.leg_rig(9)                       # 155 vertices
    rep, out = eg.fit(coarse, gs.sleeve(gs.leg_rig(97)), cull=True)   # the sleeve has 1,377
    assert rep["result"] == "PASS"
    return coarse, out


def test_rig_takes_the_mesh_it_is_told_and_keeps_the_old_default(dense_on_coarse):
    coarse, out = dense_on_coarse
    assert ea.Rig(out).names[ea.Rig(out).mesh_node] == "Garment"          # the default rule: most vertices
    r = ea.Rig(out, mesh="Body")
    assert r.names[r.mesh_node] == "Body"
    assert np.allclose(r.P, ea.Rig(coarse).P) and len(r.joint_names) == len(ea.Rig(coarse).joint_names)
    r2 = ea.Rig(out, mesh=r.mesh_node)                                      # a node index works too
    assert r2.mesh_node == r.mesh_node
    with pytest.raises(ea.AnimError):
        ea.Rig(out, mesh="NoSuchMesh")


def test_cloth_check_takes_the_largest_mesh_that_is_not_the_garment(dense_on_coarse):
    ipctk = pytest.importorskip("ipctk")
    import cloth_ipc_check as cc
    _, out = dense_on_coarse
    r = cc.check(out, garment="Garment", max_frames=3)
    assert r["body"] == "Body" and r["garment"] == "Garment"
    assert r["welded_vertices"]["garment"] > r["welded_vertices"]["body"]
    assert r["rest"]["crossings"] == 0
