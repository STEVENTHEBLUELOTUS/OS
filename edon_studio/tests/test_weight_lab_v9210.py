"""V9.2.10 weight lab helpers: dense/sparse weights, locked smoothing, leg blend seam consistency."""
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "acceptance"))
import leg_blend as lb  # noqa: E402
import weight_lab as wl  # noqa: E402


def test_sparse4_keeps_four_largest_and_zero_slots_use_joint_zero():
    D = np.zeros((2, 8))
    D[0, [1, 2, 3, 4, 5]] = [0.3, 0.25, 0.2, 0.15, 0.1]
    D[1, 6] = 1.0
    J, W = wl.sparse4(D)
    assert np.allclose(W.sum(axis=1), 1.0)
    assert set(J[0]) == {1, 2, 3, 4} and np.isclose(W[0, 0], 0.3 / 0.9)
    assert J[1, 0] == 6 and list(J[1, 1:]) == [0, 0, 0] and np.all(W[1, 1:] == 0)


def test_smooth_moves_zone_only_and_never_locked():
    D = np.eye(4)[[0, 1, 2, 3]]
    edges = np.array([[0, 1], [1, 2], [2, 3]])
    locked = np.array([False, False, True, False])
    out = wl.smooth(D, edges, zone={1, 2}, lam=1.0, iters=1, locked=locked)
    assert np.allclose(out[2], D[2]) and np.allclose(out[0], D[0]) and np.allclose(out[3], D[3])
    assert np.allclose(out[1], (D[0] + D[2]) / 2)


class _Part:
    def __init__(self, P, J, W, tri, names):
        self.P, self.J, self.W, self.tri, self.joint_names, self.clips = P, J, W, tri, names, []


def test_leg_blend_rings_and_seam_partners():
    names = ["thigh_r", "calf_r", "foot_r"]
    ys = [0.66, 0.60, 0.55, 0.50, 0.12, 0.08]                     # knee rings near 0.6, cuff rings near 0.1
    P = np.array([[-0.1 + 0.02 * np.cos(a), y, 0.02 * np.sin(a)] for y in ys for a in (0, 2.1, 4.2)])
    J = np.zeros((len(P), 4), int); W = np.zeros((len(P), 4))
    J[:, 0] = [0 if y > 0.6 else 1 for y in P[:, 1]]; W[:, 0] = 1.0
    shoe_P = P[-3:].copy()                                        # the lowest cuff ring is welded to the shoe
    sJ = np.zeros((3, 4), int); sJ[:, 0] = 2; sW = np.zeros((3, 4)); sW[:, 0] = 1.0
    pants, shoes = _Part(P, J, W, np.array([[0, 1, 2]]), names), _Part(shoe_P, sJ, sW, np.array([[0, 1, 2]]), names)
    rest = {"calf_r": np.array([-0.1, 0.60, 0.0]), "foot_r": np.array([-0.1, 0.10, 0.0])}
    leg = lb.Leg(pants, shoes, "r", rest)
    assert len(leg.pairs) == 3
    prm = {"knee_reach": 0.12, "knee_w": 0.08, "knee_s0": 0.0, "knee_back_shift": 0.0,
           "ankle_reach": 0.08, "ankle_s0": 0.0, "ankle_w": 0.03, "foot_max": 0.7}
    (pj, pw), (sj, sw) = lb.blended_weights(leg, prm)[0]
    dense_p, dense_s = wl.dense(pj, pw, 3), wl.dense(sj, sw, 3)
    thigh = dense_p[:12, 0].reshape(4, 3)
    assert np.allclose(thigh, thigh[:, :1])                       # uniform around each ring
    assert np.all(np.diff(thigh[:, 0]) <= 1e-9)                   # thigh share falls with height
    assert 0 < dense_p[-1, 2] <= 0.7                              # cuff ring follows the foot, capped
    for i, k in leg.pairs:
        assert np.allclose(dense_p[i], dense_s[k])                # welded seam vertices stay identical
