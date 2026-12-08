"""Benchmark NeuralMind.evolve on a fixed regression task: 10 seeds, train and held-out MSE."""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
import numpy as np
from neural_mind import evolve
rng = np.random.default_rng(100)
f = lambda X: np.sin(2 * X[:, :1]) + 0.5 * X[:, 1:] ** 2
Xtr = rng.uniform(-1, 1, (128, 2)); Ytr = f(Xtr)
Xho = rng.uniform(-1, 1, (512, 2)); Yho = f(Xho)
res = []
for seed in range(10):
    mind, hist = evolve(Xtr, Ytr, [2, 16, 1], generations=200, pool=6, seed=seed)
    res.append({"seed": seed, "train_mse": hist[-1], "held_out_mse": float(np.mean((mind.forward(Xho) - Yho) ** 2)),
                "improving_generations": sum(1 for a, b in zip(hist, hist[1:]) if b < a)})
summ = {k: float(np.median([r[k] for r in res])) for k in ("train_mse", "held_out_mse", "improving_generations")}
summ["constant_mean_held_out_mse"] = float(np.mean((Yho - Ytr.mean()) ** 2))
print(json.dumps({"median": summ, "runs": res}))
