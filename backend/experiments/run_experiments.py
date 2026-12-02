"""GC-38: run the experiments on the real park grid.

    cd backend
    python -m experiments.run_experiments                       # full plan, writes experiments/results_real/
    python -m experiments.run_experiments --runs 3 --quick      # short check

Design (from the evaluation plan):
  * Khubaib's scenarios.json (GC-31): 5 high-risk ignition points x 3 real winds = 15 scenarios
  * methods through Mustafa's interface optimizer.runner.run(): PSO, GWO, greedy, random, no response
  * 10 runs per method and scenario (seeds 0-9); greedy and no response are deterministic, so 1 run
  * K = 4 units, 3 common fire seeds per plan, the CA fire model (firemodel/ca.py) with slope from the DEM
  * PSO and GWO get the same evaluation budget: 20 particles/wolves, 30 iterations,
    stop after 10 iterations without improvement
  * re-planning vs fixed plan on the 5 wind-change scenarios (optimizer/replan.py), 10 seeds each

Writes results.csv (one row per run), replan.csv, convergence.json and meta.json.
"""

from __future__ import annotations

import argparse
import csv
import json
from multiprocessing import Pool
from pathlib import Path
import time

import numpy as np

from firemodel.ca import simulate
from optimizer.replan import run_wind_change
from optimizer.response import GridContext
from optimizer.runner import METHODS, run
from park_grid import fire_scenario, load_grid

HERE = Path(__file__).resolve().parent
GRID_DIR = HERE.parent / "data" / "grid"
SCENARIOS = HERE.parent / "data" / "scenarios_real.json"
OUT = HERE / "results_real"

FIRE_SEEDS = (11, 22, 33)
N_UNITS = 4
MINUTES_PER_STEP = 5.0
# Same budget for PSO and GWO. Smaller than the 30 x 60 of GC-25: one fire run on the real grid
# takes ~8 ms, so 30 x 60 x 3 seeds for 300 optimiser runs would be ~4 h on a laptop.
FULL_BUDGET = {"n_particles": 20, "iterations": 30, "patience": 10}
QUICK_BUDGET = {"n_particles": 10, "iterations": 8, "patience": None}

_STATE: dict = {}


def _init(grid_dir: str, budget: dict) -> None:
    grid = load_grid(grid_dir)
    travel = grid.layers["travel_time"].astype(float)
    _STATE.update(grid=grid, budget=budget,
                  ctx=GridContext(grid.burnable(), travel, minutes_per_step=MINUTES_PER_STEP))


def _scenario(s: dict) -> dict:
    sc = fire_scenario(_STATE["grid"], s["ignition"], s["wind_dir_deg"], s["wind_speed_kmh"], s.get("steps", 30))
    if "wind_change" in s:
        sc["wind_change"] = s["wind_change"]
    return sc


def one_run(job) -> dict:
    s, method, seed = job
    budget = _STATE["budget"]
    r = run(method, _scenario(s), _STATE["ctx"], simulate, n_units=N_UNITS, seed=seed,
            fitness_kwargs={"seeds": FIRE_SEEDS},
            optimiser_kwargs=dict(budget) if method in ("pso", "gwo") else None)
    r.update(scenario=s["id"], wind=s["wind"], wind_speed_kmh=s["wind_speed_kmh"], wind_dir_deg=s["wind_dir_deg"],
             ignition=s["ignition"])
    return r


def one_replan(job) -> dict:
    s, seed = job
    base = {k: v for k, v in s.items() if k != "wind_change"}
    sc = _scenario(base)
    budget = _STATE["budget"]
    row = run_wind_change(sc, _STATE["ctx"], simulate, t_change=s["wind_change"]["step"],
                          new_wind_dir_deg=s["wind_change"]["wind_dir_deg"], n_units=N_UNITS, seed=seed,
                          fitness_kwargs={"seeds": FIRE_SEEDS}, pso_kwargs=dict(budget),
                          replan_kwargs={**budget, "iterations": max(budget["iterations"] // 2, 4)})
    row.update(scenario=s["id"])
    return row


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--grid", type=Path, default=GRID_DIR)
    ap.add_argument("--scenarios", type=Path, default=SCENARIOS)
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--runs", type=int, default=10, help="runs (seeds) per stochastic method")
    ap.add_argument("--quick", action="store_true", help="small optimiser budget, for a fast check")
    ap.add_argument("--workers", type=int, default=None)
    args = ap.parse_args()
    budget = QUICK_BUDGET if args.quick else FULL_BUDGET
    all_sc = json.loads(args.scenarios.read_text(encoding="utf-8"))["scenarios"]
    main_sc = [s for s in all_sc if s["wind"] != "change"]
    change_sc = [s for s in all_sc if s["wind"] == "change"]
    jobs = [(s, m, seed) for s in main_sc for m in METHODS
            for seed in (range(args.runs) if m in ("pso", "gwo", "random") else [0])]
    rjobs = [(s, seed) for s in change_sc for seed in range(args.runs)]
    args.out.mkdir(parents=True, exist_ok=True)
    start = time.perf_counter()
    with Pool(args.workers, initializer=_init, initargs=(str(args.grid), budget)) as pool:
        rows = pool.map(one_run, jobs, chunksize=1)
        replans = pool.map(one_replan, rjobs, chunksize=1)
    runtime = time.perf_counter() - start

    cell_ha = (load_grid(args.grid).cell_m / 100.0) ** 2
    none = {r["scenario"]: r["burned_cells"] for r in rows if r["method"] == "none"}
    fields = ["scenario", "wind", "wind_speed_kmh", "wind_dir_deg", "ignition_row", "ignition_col", "method", "seed",
              "burned_cells", "burned_ha", "reduction_vs_none_pct", "fitness", "travel_minutes", "penalty",
              "n_evals", "runtime_s", "unit_cells"]
    with (args.out / "results.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        for r in rows:
            base = none[r["scenario"]]
            w.writerow({"scenario": r["scenario"], "wind": r["wind"], "wind_speed_kmh": r["wind_speed_kmh"],
                        "wind_dir_deg": r["wind_dir_deg"], "ignition_row": r["ignition"][0],
                        "ignition_col": r["ignition"][1], "method": r["method"], "seed": r["seed"],
                        "burned_cells": round(r["burned_cells"], 3), "burned_ha": round(r["burned_cells"] * cell_ha, 2),
                        "reduction_vs_none_pct": round(100 * (base - r["burned_cells"]) / base, 2) if base else 0.0,
                        "fitness": round(r["fitness"], 3), "travel_minutes": round(r["travel_minutes"], 1),
                        "penalty": round(r["penalty"], 3), "n_evals": r["n_evals"],
                        "runtime_s": round(r["runtime_s"], 2), "unit_cells": json.dumps(r["cells"])})
    rfields = ["scenario", "seed", "t_change", "old_wind_deg", "new_wind_deg", "n_free", "fixed_burned",
               "warm_burned", "cold_burned", "reduction_vs_fixed_pct", "warm_evals", "cold_evals", "warm_moved"]
    with (args.out / "replan.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=rfields, extrasaction="ignore")
        w.writeheader()
        for r in replans:
            w.writerow({k: (round(v, 3) if isinstance(v, float) else v) for k, v in r.items() if k in rfields})
    conv = {f"{r['scenario']}|{r['method']}|{r['seed']}": [round(h, 3) for h in r["history"]]
            for r in rows if r["method"] in ("pso", "gwo")}
    (args.out / "convergence.json").write_text(json.dumps(conv), encoding="utf-8")
    (args.out / "meta.json").write_text(json.dumps({
        "scenarios": len(main_sc), "wind_change_scenarios": len(change_sc), "runs_per_method": args.runs,
        "budget": budget, "fire_seeds": FIRE_SEEDS, "n_units": N_UNITS, "minutes_per_step": MINUTES_PER_STEP,
        "rows": len(rows), "replans": len(replans), "runtime_s": round(runtime, 1), "cell_ha": cell_ha,
    }, indent=1), encoding="utf-8")
    print(f"{len(rows)} runs and {len(replans)} re-plans in {runtime / 60:.1f} min -> {args.out}")


if __name__ == "__main__":
    main()
