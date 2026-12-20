"""Garment Studio V9.10.4 (Round 2): body normals in the cover test, small body shells culled with the cloth.

Failing-first: on V9.10.3 (b1a2919) correspond() takes no body normals and fit() has no cover_normals/cull_shells,
so the A-pose arm beside a shirt counted as a poke; and a pendant that touches the chest at one vertex joined the body's
shell, so it was never culled under the cloth (the playtest hero's pendant poked through every shirt).
"""
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import edon_garment as eg  # noqa: E402
import garment_synth as gs  # noqa: E402

TOOL = ROOT / "acceptance" / "garment_studio.py"


def sheet(z=0.01, half=0.1):
    P = np.array([[-half, -half, z], [half, -half, z], [half, half, z], [-half, half, z]], float)
    return P, np.array([[0, 1, 2], [0, 2, 3]])


def test_a_limb_beside_the_cloth_is_not_under_it_a_true_poke_still_is():
    gP, gF = sheet()                                   # faces +z
    body = np.array([[0.0, 0.0, 0.0],                  # skin under the cloth, facing +z
                     [0.0, 0.05, 0.004],               # an arm's side 6 mm under the cloth, facing +x (beside it)
                     [0.02, 0.0, 0.02]])               # skin through the cloth, facing +z: a poke
    N = np.array([[0, 0, 1.0], [1.0, 0, 0], [0, 0, 1.0]])
    old = eg.correspond(body, gP, gF, 1.8)
    new = eg.correspond(body, gP, gF, 1.8, body_N=N)
    assert old["covered"].tolist() == [True, True, True]
    assert new["covered"].tolist() == [True, False, True]
    assert new["s"][2] > 0 and new["s"][0] < 0          # the poke is still outside the cloth and counted


def test_inward_wound_cloth_keeps_the_rule():
    gP, gF = sheet()
    gF = gF[:, ::-1]                                    # wound inward: faces -z
    body = np.array([[0.0, 0.0, 0.0], [0.0, 0.05, 0.004]])
    N = np.array([[0, 0, 1.0], [1.0, 0, 0]])
    r = eg.correspond(body, gP, gF, 1.8, body_N=N)
    assert r["flipped"] and r["covered"].tolist() == [True, False]


def box(c, s):
    v = np.array([[x, y, z] for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)], float) * s + c
    f = [[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6],
         [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]]
    return v, np.array(f)


def test_a_pendant_touching_the_body_at_one_vertex_is_its_own_small_shell():
    # the body: 40 boxes in a row sharing faces' edges (one shell of 480 faces); the pendant: a box whose corner sits
    # exactly on a body vertex (welded with it) and shares no edge with it
    Ps, Fs, base = [], [], 0
    for i in range(40):
        v, f = box(np.array([0.2 * i, 0, 0]), 0.1)
        Ps.append(v)
        Fs.append(f + base)
        base += len(v)
    corner = Ps[0][7]                                   # (+0.1, +0.1, +0.1) of the first box
    pv, pf = box(corner + 0.02, 0.02)                   # its (-,-,-) corner is exactly that body vertex
    Ps.append(pv)
    Fs.append(pf + base)
    P, F = np.vstack(Ps), np.vstack(Fs)
    # the boxes of the body touch each other: weld box i's +x face to box i+1's -x face by moving them together
    P[:base, 0] = np.round(P[:base, 0], 6)
    lab, small = eg.small_shells(P, F)
    assert small[-12:].all()                            # the pendant's 12 faces
    assert not small[:-12].any()
    assert len(set(lab[-12:])) == 1 and lab[-1] != lab[0]


@pytest.fixture(scope="module")
def body():
    return gs.body_rig()


def test_fit_defaults_keep_v9103_and_report_the_new_fields(body):
    shirt = gs.shirt(body)
    rep_old, _ = eg.fit(body, shirt, cull=True)
    rep_new, _ = eg.fit(body, shirt, cull=True, cover_normals=True, cull_shells=True)
    assert rep_old["body_under_garment"]["cover_normals"] is False
    assert rep_new["body_under_garment"]["cover_normals"] is True
    assert "small_shells_culled" in rep_new["body_under_garment"]
    # the capsule figure's arms pierce the sleeveless shirt: still a FAIL with the new rule (no false PASS)
    assert rep_new["result"] == "FAIL"


def test_cli_defaults_on_and_flags_off(body, tmp_path):
    b, s = tmp_path / "b.glb", tmp_path / "s.glb"
    b.write_bytes(body)
    s.write_bytes(gs.shirt(body))
    import json
    for flags, want in (([], True), (["--no-cover-normals"], False)):
        js = tmp_path / f"r{len(flags)}.json"
        subprocess.run([sys.executable, "-I", str(TOOL), "fit", str(b), str(s), str(tmp_path / "o.glb"), "--cull",
                        "--json", str(js), *flags], capture_output=True, text=True, timeout=600)
        assert json.loads(js.read_text())["body_under_garment"]["cover_normals"] is want
