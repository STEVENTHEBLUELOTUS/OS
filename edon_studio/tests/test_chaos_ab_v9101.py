"""V9.10.1 chaos A/B (neural/tools/chaos_ab.py): the batched PINO simulator against a dense matrix reference, every
gradient against finite differences and the parameter-shift rule, splits that keep groups whole, the noise floor,
and the parity gate that blocks training when the simulator disagrees with the reference module.

Arrays here are small mathematical fixtures for the checks, never training data; none of Sigma's files are used.
"""
import json
import sys
from functools import reduce
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
TOOLS = HERE.parent.parent / "neural" / "tools"
sys.path.insert(0, str(TOOLS))
import chaos_ab as ab  # noqa: E402

I2 = np.eye(2)
X = np.array([[0, 1], [1, 0]], complex)
Y = np.array([[0, -1j], [1j, 0]])
Z = np.diag([1.0, -1.0]).astype(complex)


def m_rx(t):
    return np.cos(t / 2) * I2 - 1j * np.sin(t / 2) * X


def m_ry(t):
    return np.cos(t / 2) * I2 - 1j * np.sin(t / 2) * Y


def m_rz(t):
    return np.cos(t / 2) * I2 - 1j * np.sin(t / 2) * Z


def on(g, q, n):
    """Full 2^n matrix of a one-qubit gate on qubit q, qubit 0 the most significant (leftmost kron factor)."""
    return reduce(np.kron, [g if k == q else I2 for k in range(n)])


def cnot(c, t, n):
    m = np.zeros((1 << n, 1 << n))
    for i in range(1 << n):
        j = i ^ (1 << (n - 1 - t)) if (i >> (n - 1 - c)) & 1 else i
        m[j, i] = 1
    return m


def dense_state(enc_row, w, n, L):
    psi = np.zeros(1 << n, complex)
    psi[0] = 1
    for layer in range(L):
        for q in range(n):
            a = np.pi * enc_row[layer, q]
            psi = on(m_ry(a), q, n) @ (on(m_rx(a), q, n) @ psi)
        for q in range(n):
            phi, theta, omega = w[layer, q]
            psi = on(m_rz(phi) @ m_ry(theta) @ m_rz(omega), q, n) @ psi
        for q in range(n):
            psi = cnot(q, (q + 1) % n, n) @ psi
    return psi


def small_block(seed=0, din=6, n=3, L=2):
    rng = np.random.default_rng(seed)
    p = {"enc_w": rng.normal(0, 0.5, (n * L, din)), "enc_b": rng.normal(0, 0.1, n * L), "q_w": rng.normal(0, 1, (L, n, 3)),
         "dec_w": rng.normal(0, 0.5, (din, n)), "dec_b": rng.normal(0, 0.1, din), "tt_a": rng.normal(0, 0.5, (2, 2)),
         "tt_b": rng.normal(0, 0.5, (2, 3))}
    return ab.PinoBlock(p, n, L), rng


def test_batched_circuit_equals_the_dense_matrix_reference():
    n, L = 3, 2
    rng = np.random.default_rng(1)
    enc, w = rng.uniform(-1, 1, (5, L, n)), rng.normal(0, 1, (L, n, 3))
    c = ab.Circuit(n, L)
    psi = c.run(enc, w)
    ref = np.stack([dense_state(e, w, n, L) for e in enc])
    assert np.max(np.abs(psi - ref)) < 1e-12
    zref = np.stack([[np.real(r.conj() @ on(Z, q, n) @ r) for q in range(n)] for r in ref])
    assert np.max(np.abs(c.expectations(psi) - zref)) < 1e-12
    assert np.allclose(np.linalg.norm(psi, axis=1), 1, atol=1e-12)


def test_every_gradient_matches_central_finite_differences():
    block, rng = small_block()
    x, y = rng.normal(size=(7, 6)), rng.normal(size=7)
    _, g = block.grads(x, y)
    eps = 1e-6
    for k in ab.PinoBlock.KEYS:
        num = np.zeros_like(block.p[k])
        for idx in np.ndindex(num.shape):
            keep = block.p[k][idx]
            block.p[k][idx] = keep + eps
            lp = np.mean((block.forward(x) - y) ** 2)
            block.p[k][idx] = keep - eps
            lm = np.mean((block.forward(x) - y) ** 2)
            block.p[k][idx] = keep
            num[idx] = (lp - lm) / (2 * eps)
        assert np.max(np.abs(num - g[k])) < 1e-7 * max(1.0, np.max(np.abs(num))), k


def test_adjoint_equals_the_parameter_shift_rule():
    n, L = 3, 2
    rng = np.random.default_rng(2)
    enc, w, up = rng.uniform(-1, 1, (4, L, n)), rng.normal(0, 1, (L, n, 3)), rng.normal(size=(4, n))
    c = ab.Circuit(n, L)
    _, adj = c.backward(c.run(enc, w), enc, w, up)
    ps = np.zeros_like(w)
    for idx in np.ndindex(w.shape):
        for sign in (1, -1):
            ws = w.copy()
            ws[idx] += sign * np.pi / 2
            ps[idx] += sign * 0.5 * np.sum(c.expectations(c.run(enc, ws)) * up)
    assert np.max(np.abs(ps - adj)) < 1e-12


def test_splits_keep_groups_whole_and_validation_comes_from_training():
    x = np.zeros((200, 39))
    x[:, 0] = np.repeat(np.arange(40), 5)          # 40 input configurations, 5 identical rows each
    x[:, 38] = np.repeat(np.arange(8), 25)         # 8 ledger batches
    for kind in ("random", "config", "batch"):
        tr, te = ab.split(kind, x, 42)
        assert len(set(tr) & set(te)) == 0 and len(tr) + len(te) == 200 and len(te) >= 30
        fit, va = ab.split(kind, x, 1042, idx=tr, frac=ab.VAL)
        assert set(fit) | set(va) == set(tr) and not set(va) & set(te)
        if kind != "random":
            col = 0 if kind == "config" else 38
            assert not set(x[tr, col]) & set(x[te, col]), kind
            assert not set(x[fit, col]) & set(x[va, col]), kind
    tr2, te2 = ab.split("random", x, 42)
    assert np.array_equal(te, ab.split("batch", x, 42)[1]) and np.array_equal(te2, ab.split("random", x, 42)[1])


def test_noise_floor_of_repeated_inputs():
    x = np.array([[0.0], [0.0], [1.0], [1.0], [2.0]])
    y = np.array([0.2, 0.6, 0.5, 0.5, 0.9])
    f = ab.noise_floor(x, y)
    assert (f["distinct_inputs"], f["rows_with_repeated_inputs"], f["largest_identical_group"]) == (3, 4, 2)
    assert abs(f["within_group_std"] - np.sqrt((0.04 + 0.04 + 0 + 0) / 4)) < 1e-12
    assert abs(f["loo_group_mean_rmse"] - np.sqrt((0.16 + 0.16 + 0 + 0) / 4)) < 1e-12


def test_ridge_recovers_a_linear_map_and_metrics_are_exact():
    rng = np.random.default_rng(4)
    x = rng.normal(size=(120, 5))
    y = x @ np.array([1.0, -2.0, 0.5, 0.0, 3.0]) + 0.25
    f, info = ab.fit_ridge(x, y, 0)
    assert np.max(np.abs(f(x) - y)) < 1e-3 and info["alpha"] == 1e-3
    m = ab.metrics(np.array([0.0, 1.0]), np.array([0.5, 1.0]))
    assert (m["rmse"], m["mae"], m["r2"]) == (np.sqrt(0.125), 0.25, 0.5)


def write_fake_ipman(d: Path, break_gradient: bool) -> Path:
    """A stand-in for ipman_pino.py with Sigma's interface, computed with chaos_ab's own circuit; break_gradient
    makes its parameter-shift gradient wrong, which the gate must catch."""
    d.mkdir()
    (d / "ipman_pino.py").write_text(f'''
import numpy as np, chaos_ab as ab
class Head:
    def __init__(self, rng):
        self.cores = [rng.normal(0, .3, (1, 1, 3, 4)), rng.normal(0, .3, (4, 1, 13, 1))]
        self.out_modes = (1, 1)
class Q:
    n_qubits, n_layers = 8, 4
    def __init__(self, rng):
        self.encoder_w = rng.normal(0, 39 ** -.5, (32, 39)); self.encoder_b = np.zeros(32)
        self.q_weights = .01 * rng.normal(size=(4, 8, 3)); self.decoder_w = rng.normal(0, 8 ** -.5, (39, 8))
        self.decoder_b = np.zeros(39)
    def _block(self):
        return ab.PinoBlock({{"enc_w": self.encoder_w, "enc_b": self.encoder_b, "q_w": self.q_weights,
            "dec_w": self.decoder_w, "dec_b": self.decoder_b, "tt_a": np.eye(3, 4), "tt_b": np.ones((4, 13))}}, 8, 4)
    def forward(self, x):
        return self._block().quantum_layer(x)
    def parameter_shift_grad(self, x, up):
        b = self._block(); enc, psi = b.forward(x, keep=True)[1][:2]
        g = b.circ.backward(psi, enc, b.p["q_w"], up @ b.p["dec_w"])[1]
        return g + (1.0 if {break_gradient} else 0.0)
class IpManSenseiBlock:
    def __init__(self, seed=0):
        rng = np.random.default_rng(seed); self.quantum = Q(rng); self.head = Head(rng)
    def param_count(self):
        q = self.quantum
        return sum(a.size for a in (q.encoder_w, q.encoder_b, q.q_weights, q.decoder_w, q.decoder_b, *self.head.cores))
    def forward(self, x):
        b = ab.PinoBlock.from_ipman(self); return b.forward(x)[:, None]
''')
    return d


def chaos_like(path: Path) -> Path:
    rng = np.random.default_rng(5)
    x = np.zeros((300, 39), np.float32)
    x[:, :28] = rng.random((300, 28))
    x[np.arange(300), 28 + rng.integers(0, 10, 300)] = 1
    x[:, 38] = rng.integers(0, 6, 300)
    np.savez(path, x=x, y=rng.random((300, 1)).astype(np.float32), param_keys=np.array([f"d{i}" for i in range(28)]),
             axes=np.array([f"a{i}" for i in range(10)]))
    return path


def test_parity_gate_blocks_training_when_the_gradient_disagrees(tmp_path):
    data = chaos_like(tmp_path / "chaos.npz")
    good = write_fake_ipman(tmp_path / "good", False)
    x, _ = ab.load_chaos(data)
    gate = ab.parity_gate(good, (x - x.mean(0)) / x.std(0))
    assert gate["pass"] and gate["param_shift_vs_adjoint_max_diff"] < 1e-12 and gate["mine_param_count"] == 1791
    sys.modules.pop("ipman_pino", None)
    bad = write_fake_ipman(tmp_path / "bad", True)
    out = tmp_path / "out"
    assert ab.main([str(data), str(out), "--ipman", str(bad), "--seeds", "42", "--splits", "random",
                    "--models", "mean,pino", "--epochs", "1"]) == 3
    rep = json.loads((out / "CHAOS_AB.json").read_text())
    assert not rep["parity_gate"]["pass"] and rep["pino_skipped"].startswith("parity gate failed")
    assert [r["model"] for r in rep["runs"]] == ["mean"]
    sys.modules.pop("ipman_pino", None)


def test_baseline_run_writes_the_report(tmp_path, capsys):
    data = chaos_like(tmp_path / "chaos.npz")
    out = tmp_path / "out"
    assert ab.main([str(data), str(out), "--seeds", "42,43", "--splits", "random,config,batch",
                    "--models", "mean,ridge"]) == 0
    rep = json.loads((out / "CHAOS_AB.json").read_text())
    assert len(rep["runs"]) == 12 and set(rep["summary"]) == {f"{k}/{m}" for k in ("random", "config", "batch")
                                                             for m in ("mean", "ridge")}
    assert rep["bar_status"].startswith("REPORTED") and rep["noise_floor"]["rows"] == 300
    for r in rep["runs"]:                       # every test row is either seen or unseen on the training side
        assert r["seen_inputs"]["rows"] + r["unseen_inputs"]["rows"] == r["test_rows"]
        if r["split"] == "config":
            assert r["seen_inputs"]["rows"] == 0  # whole configurations are held out
    assert "AB SUMMARY" in capsys.readouterr().out
    assert ab.main([str(data)]) == 2 and ab.main([str(data), str(out), "--models", "xgb"]) == 2


def test_a_column_constant_on_the_fitting_rows_cannot_move_a_held_out_prediction(tmp_path):
    """Batch seed 42 on the real rows: column 27 never varies on the training side, the held-out batches reach 10,000;
    the old standardiser kept sd=1 there and the PINO's residual path carried it to an RMSE of 154.6."""
    base = chaos_like(tmp_path / "base.npz")
    with np.load(base, allow_pickle=False) as f:
        arrays = {k: f[k] for k in f.files}
    x = arrays["x"].astype(np.float64)
    tr, te = ab.split("random", x, 42)              # the random split does not depend on the values
    rmse = {}
    for name, held_value in (("same", 0.5), ("far", 1.0e4)):
        xx = arrays["x"].copy()
        xx[tr, 5], xx[te, 5] = 0.5, held_value
        data = tmp_path / f"{name}.npz"
        np.savez(data, **{**arrays, "x": xx})
        sys.modules.pop("ipman_pino", None)
        ipman = write_fake_ipman(tmp_path / f"ipman_{name}", False)
        out = tmp_path / f"out_{name}"
        assert ab.main([str(data), str(out), "--ipman", str(ipman), "--seeds", "42", "--splits", "random",
                        "--models", "ridge,pino", "--epochs", "1"]) == 0
        rep = json.loads((out / "CHAOS_AB.json").read_text())
        rmse[name] = {r["model"]: r for r in rep["runs"]}
    sys.modules.pop("ipman_pino", None)
    assert abs(rmse["far"]["pino"]["rmse"] - rmse["same"]["pino"]["rmse"]) < 1e-12
    assert abs(rmse["far"]["ridge"]["rmse"] - rmse["same"]["ridge"]["rmse"]) < 1e-12
    for name in rmse:
        assert 5 in rmse[name]["pino"]["info"]["dropped_columns"] and rmse[name]["pino"]["test_absz_max"] < 50
