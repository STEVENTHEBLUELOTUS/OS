"""Chaos A/B against the V9 bar (V9.10.1): Sigma's Ip-Man-Sensei PINO block, trained on the real chaos_control_v2
rows, next to classical baselines on the same splits, plus the data's own noise floor.

    python3 -I neural/tools/chaos_ab.py CHAOS.npz OUT_DIR [--ipman IPMAN_DIR] [--seeds 42,43,44,45,46]
                [--splits random,config,batch] [--models mean,ridge,hgb,pino] [--epochs 150] [--bar 0.173957]

Protocol, fixed before the first run (the bar's own split is not in hand: V9's notebook source and
metrics_v8_merged.json are on Kaggle, so 0.173957 is REPORTED, from one split we cannot reproduce):
- data: x (7018, 39) = 28 dials + 10 axis one-hot + batch, y = iou_mean_raw; loaded with allow_pickle=False.
- splits, 85/15, each with every seed: random rows; config = rows with byte-identical inputs stay together (no
  memorised duplicates across the split: 4,757 of 7,018 rows share their input vector); batch = whole ledger
  batches held out (13 batches). Validation (early stopping, ridge alpha) is carved from the training side only,
  the same way.
- models: train mean; ridge (alpha by 5-fold CV on train); HistGradientBoosting (scikit-learn, early stopping on a
  train-side split); pino = Sigma's IpManSenseiBlock architecture and init (1,791 parameters, 8 qubits x 4 layers,
  statevector SIMULATED), trained here with Adam on MSE. Its quantum layer runs in a batched simulator with exact
  adjoint gradients; before any training the tool checks it against Sigma's own ipman_pino.py (--ipman): forward
  and parameter-shift gradients must agree, or nothing is trained.
- inputs standardised with training-side statistics; RMSE, MAE and R^2 on the raw IoU scale. A column with no
  spread on the rows a model is fitted on is 0 for every row (fix after the first batch runs: see features()); each
  run records the dropped columns and the largest |z| on its test rows.
- decision: a model "is under the bar" on a split type only when its test RMSE is below the bar on every seed. That
  is a measurement, not a promotion: promotion needs the same split as v8b's run (Kaggle) and Steven's grade.
- floor: for rows whose inputs repeat, the spread of IoU at identical inputs (pooled within-group std) and the
  leave-one-out group-mean RMSE: no model of these 39 columns can beat it on those rows.
Writes OUT_DIR/CHAOS_AB.json and prints one line per model and split. Exit 0 when the parity gate passed (or pino
was not asked for) and every run finished; 3 otherwise; 2 usage.
"""
from __future__ import annotations

import json
import math
import sys
import time
from pathlib import Path

import numpy as np

BAR = 0.173957
TEST = 0.15
VAL = 0.10


# ------------------------------------------------------------------ data, splits, floor
def load_chaos(path) -> tuple:
    with np.load(path, allow_pickle=False) as z:
        return z["x"].astype(np.float64), z["y"].reshape(-1).astype(np.float64)


def config_groups(x: np.ndarray) -> np.ndarray:
    """Group id per row: rows with byte-identical inputs share one."""
    _, inv = np.unique(x, axis=0, return_inverse=True)
    return inv.reshape(-1)


def group_split(groups: np.ndarray, seed: int, frac: float = TEST) -> tuple:
    """Whole groups go to the held-out side, in a seeded shuffle, until it has at least frac of the rows."""
    rng = np.random.default_rng(seed)
    ids, counts = np.unique(groups, return_counts=True)
    order = rng.permutation(len(ids))
    held, n, need = [], 0, math.ceil(frac * len(groups))
    for k in order:
        if n >= need:
            break
        held.append(ids[k])
        n += counts[k]
    mask = np.isin(groups, held)
    return np.flatnonzero(~mask), np.flatnonzero(mask)


def split(kind: str, x: np.ndarray, seed: int, idx: np.ndarray | None = None, frac: float = TEST) -> tuple:
    """(train, held) row indices into idx (default: all rows) for split kind random / config / batch."""
    idx = np.arange(len(x)) if idx is None else idx
    if kind == "random":
        p = np.random.default_rng(seed).permutation(len(idx))
        k = math.ceil(frac * len(idx))
        return idx[np.sort(p[k:])], idx[np.sort(p[:k])]
    groups = config_groups(x[idx]) if kind == "config" else x[idx, 38]
    tr, te = group_split(groups, seed, frac)
    return idx[tr], idx[te]


def noise_floor(x: np.ndarray, y: np.ndarray) -> dict:
    g = config_groups(x)
    cnt = np.bincount(g)[g]
    rep = cnt >= 2
    s, s2 = np.bincount(g, weights=y)[g], np.bincount(g, weights=y * y)[g]
    loo = (s - y) / np.maximum(cnt - 1, 1)
    var = (s2 - s * s / cnt) / cnt
    return {"rows": int(len(y)), "distinct_inputs": int(g.max() + 1), "rows_with_repeated_inputs": int(rep.sum()),
            "largest_identical_group": int(np.bincount(g).max()),
            "within_group_std": float(np.sqrt(var[rep].mean())) if rep.any() else None,
            "loo_group_mean_rmse": float(np.sqrt(np.mean((y[rep] - loo[rep]) ** 2))) if rep.any() else None,
            "y_std_all": float(y.std())}


def metrics(y: np.ndarray, p: np.ndarray) -> dict:
    e = p - y
    ss = float(((y - y.mean()) ** 2).sum())
    return {"rmse": float(np.sqrt(np.mean(e * e))), "mae": float(np.mean(np.abs(e))),
            "r2": float(1 - (e * e).sum() / ss) if ss > 0 else None}


def standardiser(x: np.ndarray) -> tuple:
    mu, sd = x.mean(0), x.std(0)
    sd[sd == 0] = 1.0
    return mu, sd


def features(x: np.ndarray, stats_rows: np.ndarray, fit_rows: np.ndarray) -> tuple:
    """Inputs standardised with stats_rows' mean and std. A column with no spread on fit_rows (the rows the model's
    weights are fitted on) carries no information there and is 0 on every row. V9.10.1 fix: the old standardiser
    kept sd = 1 for such a column, so its raw held-out values went straight into the PINO's residual path (batch
    split, seed 42: column 27 is constant on the training side, the held-out batches reach 10,000, test RMSE 154.6)."""
    mu, sd = standardiser(x[stats_rows])
    keep = np.ptp(x[fit_rows], axis=0) > 0
    return np.where(keep, (x - mu) / sd, 0.0), [int(c) for c in np.flatnonzero(~keep)]


# ------------------------------------------------------------------ baselines
def fit_ridge(x: np.ndarray, y: np.ndarray, seed: int, alphas=(1e-3, 1e-2, 0.1, 1.0, 10.0, 100.0, 1000.0)):
    def solve(a, xa, ya):
        xm, ym = xa.mean(0), ya.mean()
        xc = xa - xm
        w = np.linalg.solve(xc.T @ xc + a * np.eye(xa.shape[1]), xc.T @ (ya - ym))
        return w, ym - xm @ w
    folds = np.array_split(np.random.default_rng(seed).permutation(len(y)), 5)
    best = None
    for a in alphas:
        err = 0.0
        for f in folds:
            m = np.ones(len(y), bool)
            m[f] = False
            w, b = solve(a, x[m], y[m])
            err += float(((x[f] @ w + b - y[f]) ** 2).sum())
        if best is None or err < best[0]:
            best = (err, a)
    w, b = solve(best[1], x, y)
    return (lambda z: z @ w + b), {"alpha": best[1]}


def fit_hgb(x: np.ndarray, y: np.ndarray, seed: int):
    from sklearn.ensemble import HistGradientBoostingRegressor
    m = HistGradientBoostingRegressor(max_iter=500, learning_rate=0.05, early_stopping=True, validation_fraction=VAL,
                                      n_iter_no_change=30, random_state=seed)
    m.fit(x, y)
    return m.predict, {"iterations": int(m.n_iter_)}


# ------------------------------------------------------------------ PINO: batched statevector + adjoint gradients
def _halves(psi: np.ndarray, q: int, n: int) -> tuple:
    v = psi.reshape(psi.shape[0], 1 << q, 2, 1 << (n - q - 1))
    return v[:, :, 0, :], v[:, :, 1, :]


def _gate(psi: np.ndarray, q: int, n: int, g00, g01, g10, g11) -> np.ndarray:
    """2x2 gate on qubit q (qubit 0 = most significant bit, as ipman_pino); entries are scalars or (B,) arrays."""
    a, b = _halves(psi, q, n)
    c = [g.reshape(-1, 1, 1) if np.ndim(g) else g for g in (g00, g01, g10, g11)]
    out = np.empty_like(psi).reshape(psi.shape[0], 1 << q, 2, 1 << (n - q - 1))
    out[:, :, 0, :] = c[0] * a + c[1] * b
    out[:, :, 1, :] = c[2] * a + c[3] * b
    return out.reshape(psi.shape)


def rx(psi, q, n, t):
    c, s = np.cos(t / 2), np.sin(t / 2)
    return _gate(psi, q, n, c, -1j * s, -1j * s, c)


def ry(psi, q, n, t):
    c, s = np.cos(t / 2), np.sin(t / 2)
    return _gate(psi, q, n, c, -s, s, c)


def rz(psi, q, n, t):
    return _gate(psi, q, n, np.exp(-0.5j * t), 0.0, 0.0, np.exp(0.5j * t))


def pauli(psi, q, n, p: str) -> np.ndarray:
    a, b = _halves(psi, q, n)
    out = np.empty_like(psi).reshape(psi.shape[0], 1 << q, 2, 1 << (n - q - 1))
    if p == "X":
        out[:, :, 0, :], out[:, :, 1, :] = b, a
    elif p == "Y":
        out[:, :, 0, :], out[:, :, 1, :] = -1j * b, 1j * a
    else:
        out[:, :, 0, :], out[:, :, 1, :] = a, -b
    return out.reshape(psi.shape)


def cnot_perm(c: int, t: int, n: int) -> np.ndarray:
    idx = np.arange(1 << n)
    return np.where((idx >> (n - 1 - c)) & 1, idx ^ (1 << (n - 1 - t)), idx)


def zsigns(n: int) -> np.ndarray:
    idx = np.arange(1 << n)
    return np.stack([1.0 - 2.0 * ((idx >> (n - 1 - q)) & 1) for q in range(n)])      # (n, 2^n)


def _im_inner(lam, ppsi) -> np.ndarray:
    return np.imag(np.einsum("bi,bi->b", lam.conj(), ppsi))


class Circuit:
    """Sigma's quantum-Fourier circuit per layer: RX(pi e), RY(pi e) on every qubit (data re-uploading), Rot(phi,
    theta, omega) = RZ(phi) RY(theta) RZ(omega) on every qubit, CNOT ring; Pauli-Z readout."""

    def __init__(self, n_qubits: int, n_layers: int):
        self.n, self.L = n_qubits, n_layers
        self.perms = [cnot_perm(q, (q + 1) % n_qubits, n_qubits) for q in range(n_qubits)]
        self.z = zsigns(n_qubits)

    def run(self, enc: np.ndarray, w: np.ndarray) -> np.ndarray:
        n, B = self.n, enc.shape[0]
        psi = np.zeros((B, 1 << n), complex)
        psi[:, 0] = 1.0
        for layer in range(self.L):
            for q in range(n):
                a = np.pi * enc[:, layer, q]
                psi = ry(rx(psi, q, n, a), q, n, a)
            for q in range(n):
                phi, theta, omega = w[layer, q]
                psi = rz(ry(rz(psi, q, n, omega), q, n, theta), q, n, phi)
            for q in range(n):
                psi = psi[:, self.perms[q]]
        return psi

    def expectations(self, psi: np.ndarray) -> np.ndarray:
        return (np.abs(psi) ** 2) @ self.z.T                                            # (B, n)

    def backward(self, psi: np.ndarray, enc: np.ndarray, w: np.ndarray, g: np.ndarray) -> tuple:
        """Adjoint method. psi: final state; g = dL/d<Z_q> (B, n). Returns (dL/denc (B, L, n), dL/dw (L, n, 3))."""
        n = self.n
        lam = psi * (g @ self.z)
        d_enc, d_w = np.zeros_like(enc), np.zeros_like(w)
        for layer in reversed(range(self.L)):
            for q in reversed(range(n)):
                psi, lam = psi[:, self.perms[q]], lam[:, self.perms[q]]               # CNOT is its own inverse
            for q in reversed(range(n)):
                phi, theta, omega = w[layer, q]
                d_w[layer, q, 0] = _im_inner(lam, pauli(psi, q, n, "Z")).sum()
                psi, lam = rz(psi, q, n, -phi), rz(lam, q, n, -phi)
                d_w[layer, q, 1] = _im_inner(lam, pauli(psi, q, n, "Y")).sum()
                psi, lam = ry(psi, q, n, -theta), ry(lam, q, n, -theta)
                d_w[layer, q, 2] = _im_inner(lam, pauli(psi, q, n, "Z")).sum()
                psi, lam = rz(psi, q, n, -omega), rz(lam, q, n, -omega)
            for q in reversed(range(n)):
                a = np.pi * enc[:, layer, q]
                gy = _im_inner(lam, pauli(psi, q, n, "Y"))
                psi, lam = ry(psi, q, n, -a), ry(lam, q, n, -a)
                gx = _im_inner(lam, pauli(psi, q, n, "X"))
                psi, lam = rx(psi, q, n, -a), rx(lam, q, n, -a)
                d_enc[:, layer, q] = np.pi * (gx + gy)
        return d_enc, d_w


class PinoBlock:
    """IpManSenseiBlock: x + decoder(<Z>(circuit(tanh(encoder x)))) -> tensor-train head (2 cores) -> 1 output."""

    KEYS = ("enc_w", "enc_b", "q_w", "dec_w", "dec_b", "tt_a", "tt_b")

    def __init__(self, p: dict, n_qubits: int, n_layers: int):
        self.p = {k: np.array(v, dtype=np.float64) for k, v in p.items()}
        self.circ = Circuit(n_qubits, n_layers)
        self.n, self.L = n_qubits, n_layers

    @classmethod
    def from_ipman(cls, block) -> "PinoBlock":
        """Copy the parameters of an ipman_pino.IpManSenseiBlock (2-core TT head with output modes (1, 1))."""
        q, cores = block.quantum, block.head.cores
        assert len(cores) == 2 and block.head.out_modes == (1, 1), "only the 2-core, 1-output head is mapped"
        p = {"enc_w": q.encoder_w, "enc_b": q.encoder_b, "q_w": q.q_weights, "dec_w": q.decoder_w,
             "dec_b": q.decoder_b, "tt_a": cores[0][0, 0], "tt_b": cores[1][:, 0, :, 0]}
        return cls(p, q.n_qubits, q.n_layers)

    def param_count(self) -> int:
        return int(sum(v.size for v in self.p.values()))

    def head_vector(self) -> np.ndarray:
        return (self.p["tt_a"] @ self.p["tt_b"]).reshape(-1)

    def forward(self, x: np.ndarray, keep: bool = False):
        p = self.p
        enc = np.tanh(x @ p["enc_w"].T + p["enc_b"]).reshape(len(x), self.L, self.n)
        psi = self.circ.run(enc, p["q_w"])
        e = self.circ.expectations(psi)
        h = x + e @ p["dec_w"].T + p["dec_b"]
        y = h @ self.head_vector()
        return (y, (enc, psi, e, h)) if keep else y

    def quantum_layer(self, x: np.ndarray) -> np.ndarray:
        """The QuantumFourierLayer output alone (B, input_dim): what ipman_pino's forward returns."""
        return self.forward(x, keep=True)[1][3]

    def grads(self, x: np.ndarray, y: np.ndarray) -> tuple:
        """Mean squared error and its gradient for every parameter."""
        p = self.p
        yhat, (enc, psi, e, h) = self.forward(x, keep=True)
        r = yhat - y
        dy = 2.0 * r / len(y)
        wv = self.head_vector()
        dwv = (h.T @ dy).reshape(p["tt_a"].shape[0], p["tt_b"].shape[1])
        dh = dy[:, None] * wv[None, :]
        g = {"tt_a": dwv @ p["tt_b"].T, "tt_b": p["tt_a"].T @ dwv, "dec_w": dh.T @ e, "dec_b": dh.sum(0)}
        d_enc, g["q_w"] = self.circ.backward(psi, enc, p["q_w"], dh @ p["dec_w"])
        du = d_enc.reshape(len(x), -1) * (1.0 - enc.reshape(len(x), -1) ** 2)
        g["enc_w"], g["enc_b"] = du.T @ x, du.sum(0)
        return float(np.mean(r * r)), g


class Adam:
    def __init__(self, params: dict, lr: float = 3e-3, b1: float = 0.9, b2: float = 0.999, eps: float = 1e-8):
        self.lr, self.b1, self.b2, self.eps, self.t = lr, b1, b2, eps, 0
        self.m = {k: np.zeros_like(v) for k, v in params.items()}
        self.v = {k: np.zeros_like(v) for k, v in params.items()}

    def step(self, params: dict, grads: dict, lr: float | None = None) -> None:
        self.t += 1
        lr = self.lr if lr is None else lr
        for k, gk in grads.items():
            self.m[k] = self.b1 * self.m[k] + (1 - self.b1) * gk
            self.v[k] = self.b2 * self.v[k] + (1 - self.b2) * gk * gk
            mh, vh = self.m[k] / (1 - self.b1 ** self.t), self.v[k] / (1 - self.b2 ** self.t)
            params[k] -= lr * mh / (np.sqrt(vh) + self.eps)


def train_pino(block: PinoBlock, xtr, ytr, xva, yva, seed: int, epochs: int = 150, batch: int = 256,
               lr: float = 3e-3, patience: int = 20, log=None) -> dict:
    rng = np.random.default_rng(seed)
    opt = Adam(block.p, lr)
    best = (metrics(yva, block.forward(xva))["rmse"], 0, {k: v.copy() for k, v in block.p.items()})
    t0, history = time.time(), []
    for ep in range(1, epochs + 1):
        order = rng.permutation(len(ytr))
        lr_ep = lr * 0.5 * (1 + math.cos(math.pi * (ep - 1) / epochs))
        for i in range(0, len(order), batch):
            j = order[i:i + batch]
            _, g = block.grads(xtr[j], ytr[j])
            opt.step(block.p, g, lr_ep)
        val = metrics(yva, block.forward(xva))["rmse"]
        history.append(round(val, 6))
        if val < best[0]:
            best = (val, ep, {k: v.copy() for k, v in block.p.items()})
        if log and (ep % 10 == 0 or ep == 1):
            log(f"  pino epoch {ep} val rmse {val:.5f} (best {best[0]:.5f} @ {best[1]}) {time.time() - t0:.0f}s")
        if ep - best[1] >= patience:
            break
    block.p = best[2]
    return {"best_val_rmse": best[0], "best_epoch": best[1], "epochs_run": len(history), "seconds": round(time.time() - t0, 1),
            "val_history": history}


def parity_gate(ipman_dir: Path, x: np.ndarray) -> dict:
    """This file's batched simulator against Sigma's ipman_pino.py on real rows: block forward, quantum-layer forward
    and the parameter-shift gradient of the quantum weights. Every gap must be under 1e-9."""
    sys.path.insert(0, str(ipman_dir))
    try:
        import ipman_pino as ip
    finally:
        sys.path.pop(0)
    ref = ip.IpManSenseiBlock(seed=5)
    mine = PinoBlock.from_ipman(ref)
    rows = x[:64]
    fwd = float(np.max(np.abs(ref.forward(rows).reshape(-1) - mine.forward(rows))))
    qf = float(np.max(np.abs(ref.quantum.forward(rows) - mine.quantum_layer(rows))))
    small = x[:4]
    up = np.random.default_rng(0).normal(size=(4, small.shape[1]))     # an arbitrary upstream gradient (fixture)
    ps = ref.quantum.parameter_shift_grad(small, up)
    enc, psi = mine.forward(small, keep=True)[1][:2]
    _, adj = mine.circ.backward(psi, enc, mine.p["q_w"], up @ mine.p["dec_w"])
    grad = float(np.max(np.abs(ps - adj)))
    return {"ipman_param_count": int(ref.param_count()), "mine_param_count": mine.param_count(),
            "block_forward_max_diff": fwd, "quantum_forward_max_diff": qf, "param_shift_vs_adjoint_max_diff": grad,
            "pass": max(fwd, qf, grad) < 1e-9 and ref.param_count() == mine.param_count()}


# ------------------------------------------------------------------ the A/B
def run(chaos: Path, out: Path, ipman: Path | None, seeds: list, kinds: list, models: list, epochs: int,
        bar: float = BAR, log=print) -> dict:
    x, y = load_chaos(chaos)
    rep = {"format": "edon-chaos-ab/1", "data": str(chaos), "rows": int(len(y)), "bar": bar,
           "bar_status": "REPORTED (v8b chaos_control_v2, Sigma's training_v9 report; split not in hand)",
           "noise_floor": noise_floor(x, y), "seeds": seeds, "splits": kinds, "models": models, "runs": []}
    if "pino" in models:
        if ipman is None:
            raise SystemExit("--ipman IPMAN_DIR is needed for pino (the parity gate runs against Sigma's code)")
        xs = (x - x.mean(0)) / np.where(x.std(0) == 0, 1, x.std(0))
        rep["parity_gate"] = parity_gate(ipman, xs)
        log(f"PARITY {'PASS' if rep['parity_gate']['pass'] else 'FAIL'}: {rep['parity_gate']}")
        if not rep["parity_gate"]["pass"]:
            models = [m for m in models if m != "pino"]
            rep["pino_skipped"] = "parity gate failed: nothing trained"
    groups = config_groups(x)
    for kind in kinds:
        for seed in seeds:
            tr, te = split(kind, x, seed)
            seen = np.isin(groups[te], groups[tr])         # test rows whose exact input is also on the training side
            fit_i, va_i = split(kind, x, seed + 1000, idx=tr, frac=VAL)
            z, dropped = features(x, tr, tr)           # ridge is fitted on the whole training side
            zp, dropped_p = features(x, tr, fit_i)     # pino's weights see fit_i only (va_i picks the epoch)
            for m in models:
                t0 = time.time()
                info, used = {}, None
                if m == "mean":
                    pred = np.full(len(te), y[tr].mean())
                elif m == "ridge":
                    f, info = fit_ridge(z[tr], y[tr], seed)
                    pred, used = f(z[te]), z
                    info["dropped_columns"] = dropped
                elif m == "hgb":
                    f, info = fit_hgb(x[tr], y[tr], seed)
                    pred = f(x[te])
                else:
                    sys.path.insert(0, str(ipman))
                    try:
                        import ipman_pino as ip
                    finally:
                        sys.path.pop(0)
                    block = PinoBlock.from_ipman(ip.IpManSenseiBlock(seed=seed))
                    info = train_pino(block, zp[fit_i], y[fit_i], zp[va_i], y[va_i], seed, epochs, log=log)
                    pred, used = block.forward(zp[te]), zp
                    info["dropped_columns"] = dropped_p
                row = {"split": kind, "seed": seed, "model": m, "train_rows": int(len(tr)), "test_rows": int(len(te)),
                       **metrics(y[te], pred), "seconds": round(time.time() - t0, 1), "info": info,
                       "test_absz_max": None if used is None else float(np.abs(used[te]).max()),
                       "seen_inputs": {"rows": int(seen.sum()), **(metrics(y[te][seen], pred[seen]) if seen.sum() > 1 else {})},
                       "unseen_inputs": {"rows": int((~seen).sum()),
                                         **(metrics(y[te][~seen], pred[~seen]) if (~seen).sum() > 1 else {})}}
                rep["runs"].append(row)
                log(f"AB {kind:<6} seed {seed} {m:<5} rmse {row['rmse']:.5f} mae {row['mae']:.5f} r2 "
                    f"{row['r2']:.4f} ({len(te)} test rows, {row['seconds']}s)")
                out.mkdir(parents=True, exist_ok=True)
                (out / "CHAOS_AB.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
    summary = {}
    for kind in kinds:
        for m in models:
            r = [q["rmse"] for q in rep["runs"] if q["split"] == kind and q["model"] == m]
            if r:
                runs = [q for q in rep["runs"] if q["split"] == kind and q["model"] == m]
                part = lambda key: [q[key]["rmse"] for q in runs if "rmse" in q[key]]  # noqa: E731
                summary[f"{kind}/{m}"] = {"rmse_mean": float(np.mean(r)), "rmse_sd": float(np.std(r)),
                                          "rmse_min": float(min(r)), "rmse_max": float(max(r)), "runs": len(r),
                                          "under_bar_every_seed": bool(max(r) < bar),
                                          "seen_inputs_rmse_mean": float(np.mean(part("seen_inputs"))) if part("seen_inputs") else None,
                                          "unseen_inputs_rmse_mean": float(np.mean(part("unseen_inputs"))) if part("unseen_inputs") else None,
                                          "seen_share_mean": float(np.mean([q["seen_inputs"]["rows"] / q["test_rows"] for q in runs]))}
    rep["summary"] = summary
    rep["pass"] = rep.get("parity_gate", {"pass": True})["pass"] and len(rep["runs"]) == len(kinds) * len(seeds) * len(models)
    out.mkdir(parents=True, exist_ok=True)
    (out / "CHAOS_AB.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
    for k, s in summary.items():
        su, un = s["seen_inputs_rmse_mean"], s["unseen_inputs_rmse_mean"]
        log(f"AB SUMMARY {k:<14} rmse {s['rmse_mean']:.5f} +- {s['rmse_sd']:.5f} (min {s['rmse_min']:.5f}, max "
            f"{s['rmse_max']:.5f}) {'UNDER' if s['under_bar_every_seed'] else 'not under'} the bar {bar} on every seed; "
            f"seen inputs {'-' if su is None else f'{su:.5f}'} ({s['seen_share_mean']:.0%} of test), unseen "
            f"{'-' if un is None else f'{un:.5f}'}")
    f = rep["noise_floor"]
    if f["within_group_std"] is None:
        log(f"AB FLOOR: no input repeats in {f['rows']:,} rows, so the data sets no floor")
    else:
        log(f"AB FLOOR: {f['rows_with_repeated_inputs']:,} of {f['rows']:,} rows repeat an input; IoU spread at "
            f"identical inputs {f['within_group_std']:.4f} (leave-one-out group mean rmse {f['loo_group_mean_rmse']:.4f})")
    return rep


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    opts = {"--seeds": "42,43,44,45,46", "--splits": "random,config,batch", "--models": "mean,ridge,hgb,pino",
            "--epochs": "150", "--bar": str(BAR), "--ipman": None}
    for flag in list(opts):
        if flag in a:
            i = a.index(flag)
            if i + 1 >= len(a):
                print(__doc__)
                return 2
            opts[flag] = a[i + 1]
            del a[i:i + 2]
    if len(a) != 2 or any(x.startswith("--") for x in a):
        print(__doc__)
        return 2
    try:
        seeds = [int(s) for s in opts["--seeds"].split(",")]
        kinds = opts["--splits"].split(",")
        models = opts["--models"].split(",")
        assert set(kinds) <= {"random", "config", "batch"} and set(models) <= {"mean", "ridge", "hgb", "pino"}
        epochs, bar = int(opts["--epochs"]), float(opts["--bar"])
    except (ValueError, AssertionError):
        print(__doc__)
        return 2
    rep = run(Path(a[0]), Path(a[1]), Path(opts["--ipman"]) if opts["--ipman"] else None, seeds, kinds, models,
              epochs, bar)
    return 0 if rep["pass"] else 3


if __name__ == "__main__":
    sys.exit(main())
