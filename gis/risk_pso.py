"""GC-21: learn the six factor weights with PSO, maximising AUC.

    python risk_pso.py          # needs out/grid/ (build_grid.py, travel_time.py, risk_factors.py)

Risk R(i) = sum_k w_k f_k(i), with w_k >= 0 and sum w_k = 1.
A particle is 6 numbers; before scoring, take absolute values and divide by
their sum. Fitness = AUC separating burned from unburned burnable cells.

No look-ahead: the training fire-history factor uses VIIRS detections from
2012-2016 only, and the labels are the cells with a detection in 2017-2021.
(Using the same years for both would let fire history "predict itself".)
GC-22 then tests the learned weights on 2022 onwards with history 2012-2021.

PSO (written from scratch): 30 particles, 100 iterations, inertia 0.9 -> 0.4,
c1 = c2 = 2, velocity limit 0.2, positions kept in [0, 1], seed 67.

Writes out/risk_weights.json and out/figures/risk_pso_convergence.png.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from scipy.stats import rankdata

import firms
import risk_factors as RF

HERE = Path(__file__).resolve().parent
RAW, GRID, OUT = HERE / "raw", HERE / "out" / "grid", HERE / "out"
TRAIN_HISTORY, TRAIN_LABELS = (2012, 2016), (2017, 2021)


def auc(scores: np.ndarray, labels: np.ndarray) -> float:
    """Area under the ROC curve (Mann-Whitney U), ties counted as half."""
    labels = labels.astype(bool)
    n_pos, n_neg = labels.sum(), (~labels).sum()
    if n_pos == 0 or n_neg == 0:
        raise ValueError("AUC needs both burned and unburned cells")
    ranks = rankdata(scores)
    return float((ranks[labels].sum() - n_pos * (n_pos + 1) / 2) / (n_pos * n_neg))


def normalise(x: np.ndarray) -> np.ndarray:
    a = np.abs(x)
    s = a.sum(axis=-1, keepdims=True)
    return np.where(s > 0, a / np.where(s > 0, s, 1), 1.0 / a.shape[-1])


def pso(fitness, dims: int, n_particles: int = 30, iterations: int = 100, seed: int = 67,
        w_start: float = 0.9, w_end: float = 0.4, c1: float = 2.0, c2: float = 2.0, vmax: float = 0.2):
    rng = np.random.default_rng(seed)
    x = rng.random((n_particles, dims))
    v = rng.uniform(-vmax, vmax, (n_particles, dims))
    f = np.array([fitness(p) for p in x])
    pbest, pbest_f = x.copy(), f.copy()
    g = int(pbest_f.argmax())
    gbest, gbest_f = pbest[g].copy(), float(pbest_f[g])
    curve = [gbest_f]
    for it in range(iterations):
        w = w_start - (w_start - w_end) * it / max(iterations - 1, 1)
        r1, r2 = rng.random((2, n_particles, dims))
        v = w * v + c1 * r1 * (pbest - x) + c2 * r2 * (gbest - x)
        v = np.clip(v, -vmax, vmax)
        x = np.clip(x + v, 0.0, 1.0)
        f = np.array([fitness(p) for p in x])
        better = f > pbest_f
        pbest[better], pbest_f[better] = x[better], f[better]
        g = int(pbest_f.argmax())
        if pbest_f[g] > gbest_f:
            gbest, gbest_f = pbest[g].copy(), float(pbest_f[g])
        curve.append(gbest_f)
    return gbest, gbest_f, curve


def stack(factors: dict) -> np.ndarray:
    return np.stack([factors[k] for k in RF.FACTORS], axis=-1)


def sample_mask(grid: Path) -> np.ndarray:
    """Cells used for training and testing: burnable cells of the whole grid."""
    return np.load(grid / "burnable.npy").astype(bool)


def train(raw: Path = RAW, grid: Path = GRID, out: Path = OUT, plot: bool = True) -> dict:
    det = firms.load_detections(raw)
    mask = sample_mask(grid)
    F = stack(RF.all_factors(det, TRAIN_HISTORY, grid, raw))[mask]          # (n_cells, 6)
    y = firms.count_grid(det, *TRAIN_LABELS)[mask] > 0

    def fitness(p):
        return auc(F @ normalise(p), y)

    best, best_auc, curve = pso(fitness, dims=F.shape[1])
    weights = normalise(best)
    single = {k: round(auc(F[:, j], y), 4) for j, k in enumerate(RF.FACTORS)}
    equal = auc(F.mean(axis=1), y)
    result = {
        "factors": list(RF.FACTORS),
        "weights": {k: round(float(w), 4) for k, w in zip(RF.FACTORS, weights)},
        "train_auc": round(best_auc, 4),
        "train_auc_equal_weights": round(equal, 4),
        "train_auc_single_factor": single,
        "train_history_years": TRAIN_HISTORY, "train_label_years": TRAIN_LABELS,
        "train_cells": int(mask.sum()), "train_burned_cells": int(y.sum()),
        "pso": {"particles": 30, "iterations": 100, "w": [0.9, 0.4], "c1": 2.0, "c2": 2.0, "vmax": 0.2, "seed": 67},
        "convergence": [round(c, 5) for c in curve],
    }
    (out / "risk_weights.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    if plot:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        (out / "figures").mkdir(parents=True, exist_ok=True)
        fig, ax = plt.subplots(figsize=(6, 3.4), dpi=150)
        ax.plot(range(len(curve)), curve, color="#c0392b", lw=1.8)
        ax.axhline(equal, color="#7f8c8d", ls="--", lw=1, label=f"equal weights ({equal:.3f})")
        ax.set_xlabel("PSO iteration")
        ax.set_ylabel("training AUC (best so far)")
        ax.set_title("Fire-risk weights: PSO convergence")
        ax.legend(frameon=False, loc="lower right")
        ax.grid(alpha=0.3)
        fig.tight_layout()
        fig.savefig(out / "figures" / "risk_pso_convergence.png")
        plt.close(fig)
    return result


if __name__ == "__main__":
    r = train()
    print(json.dumps({k: r[k] for k in ("weights", "train_auc", "train_auc_equal_weights", "train_auc_single_factor",
                                         "train_cells", "train_burned_cells")}, indent=1))
