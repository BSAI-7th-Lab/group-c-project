"""GC-39 (sensitivity): how PSO's result depends on the number of units K and on the wind speed.

    cd backend
    python -m experiments.sensitivity              # writes experiments/results_real/sensitivity.csv + fig_sensitivity.png

  * K = 2, 3, 4, 5, 6 on the 5 moderate-wind scenarios
  * wind speed x0.5, x1.0, x1.5 of the moderate wind, K = 4
3 PSO runs (seeds 0-2) per setting, same budget as the main experiments,
burned area compared with no response at the same wind.
"""

from __future__ import annotations

import csv
import json
from multiprocessing import Pool
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

from firemodel.ca import simulate  # noqa: E402
from optimizer.runner import run  # noqa: E402

from .run_experiments import FIRE_SEEDS, FULL_BUDGET, GRID_DIR, OUT, SCENARIOS, _STATE, _init, _scenario  # noqa: E402

KS = (2, 3, 4, 5, 6)
SPEED_FACTORS = (0.5, 1.0, 1.5)
SEEDS = (0, 1, 2)


def job(args):
    s, k, factor, seed, method = args
    sc = dict(s, wind_speed_kmh=s["wind_speed_kmh"] * factor)
    r = run(method, _scenario(sc), _STATE["ctx"], simulate, n_units=k, seed=seed,
            fitness_kwargs={"seeds": FIRE_SEEDS}, optimiser_kwargs=dict(FULL_BUDGET) if method == "pso" else None)
    return {"scenario": s["id"], "k": k, "speed_factor": factor, "seed": seed, "method": method,
            "burned_cells": r["burned_cells"]}


def main() -> None:
    sc = [s for s in json.loads(SCENARIOS.read_text(encoding="utf-8"))["scenarios"] if s["wind"] == "moderate"]
    jobs = [(s, k, 1.0, seed, "pso") for s in sc for k in KS for seed in SEEDS]
    jobs += [(s, 4, f, seed, "pso") for s in sc for f in SPEED_FACTORS if f != 1.0 for seed in SEEDS]
    jobs += [(s, 4, f, 0, "none") for s in sc for f in SPEED_FACTORS]
    with Pool(initializer=_init, initargs=(str(GRID_DIR), FULL_BUDGET)) as pool:
        rows = pool.map(job, jobs, chunksize=1)
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / "sensitivity.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    none = {(r["scenario"], r["speed_factor"]): r["burned_cells"] for r in rows if r["method"] == "none"}

    def saved(r):
        base = none[(r["scenario"], r["speed_factor"])]
        return 100 * (base - r["burned_cells"]) / base if base else 0.0

    fig, ax = plt.subplots(1, 2, figsize=(9, 3.4), dpi=150)
    ks = [np.mean([saved(r) for r in rows if r["method"] == "pso" and r["speed_factor"] == 1.0 and r["k"] == k]) for k in KS]
    ax[0].plot(KS, ks, "o-", color="#b5462f")
    ax[0].set_xlabel("number of units K")
    ax[0].set_ylabel("burned area saved (%)")
    ax[0].set_title("Units")
    sp = [np.mean([saved(r) for r in rows if r["method"] == "pso" and r["k"] == 4 and r["speed_factor"] == f])
          for f in SPEED_FACTORS]
    ax[1].plot([f * sc[0]["wind_speed_kmh"] for f in SPEED_FACTORS], sp, "o-", color="#5b8e7d")
    ax[1].set_xlabel("wind speed (km/h)")
    ax[1].set_title("Wind speed (K = 4)")
    for a in ax:
        a.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(OUT / "fig_sensitivity.png")
    plt.close(fig)
    print("K:", dict(zip(KS, np.round(ks, 1))), " speed:", dict(zip(SPEED_FACTORS, np.round(sp, 1))))


if __name__ == "__main__":
    main()
