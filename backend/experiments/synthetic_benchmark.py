"""Benchmark on the synthetic demo park (Jira GC-41, until the real grid lands).

Runs the real code end to end: the CA fire model (firemodel/ca.py), PSO, GWO
and the three baselines through optimizer.runner.run(), on the demo park from
demo/synthetic_park.py (200 m cells, flat ground). The real 100 m Margalla grid
(GC-10/GC-11) and the learned risk map (GC-21) replace the park once they exist;
nothing else changes.

    cd backend
    python -m experiments.synthetic_benchmark            # writes experiments/results/

Design (the evaluation plan, with fewer runs to keep it short):
    5 high-risk ignition points x 3 winds (calm 5, moderate 20, strong 35 km/h,
    blowing north into the hills) = 15 scenarios; every method 5 times per
    scenario (seeds 0-4); K = 4 units; 3 common fire seeds per plan.
    Re-planning: wind turns from north to east at step 6, 5 scenarios x 3 seeds.
    Calibration: a "recorded" fire made with known parameters on a hill, then
    PSO recovers them; published vs calibrated Dice on that fire and on a
    second (validation) fire.
"""

from __future__ import annotations

import json
from multiprocessing import Pool
from pathlib import Path
import time

import numpy as np

from demo.synthetic_park import build_park, ignition_points
from firemodel.calibration import calibrate, compare
from firemodel.ca import PUBLISHED, simulate, synthetic_hill
from optimizer.replan import run_wind_change
from optimizer.response import NO_SUPPRESSION, GridContext
from optimizer.runner import METHODS, run

OUT = Path(__file__).resolve().parent / "results"
WINDS = {"calm": 5.0, "moderate": 20.0, "strong": 35.0}
WIND_DIR = 0.0
RUN_SEEDS = range(5)
FIRE_SEEDS = (11, 22, 33)
N_UNITS = 4
STEPS = 30
BUDGET = {"n_particles": 20, "iterations": 25, "patience": 10}

PARK = build_park()
CTX = GridContext(PARK.burnable, PARK.travel_minutes, minutes_per_step=5.0)
IGNITIONS = ignition_points(PARK, n=5)


def scenario(ignition, speed, wind_dir=WIND_DIR):
    return {"burnable": PARK.burnable, "ignition": tuple(ignition), "wind_dir_deg": wind_dir,
            "wind_speed_kmh": speed, "cell_m": PARK.cell_m, "steps": STEPS}


def one_scenario(job):
    k, wind = job
    sc = scenario(IGNITIONS[k], WINDS[wind])
    rows = []
    for method in METHODS:
        for seed in (RUN_SEEDS if method in ("pso", "gwo", "random") else [0]):
            r = run(method, sc, CTX, simulate, n_units=N_UNITS, seed=seed,
                    fitness_kwargs={"seeds": FIRE_SEEDS},
                    optimiser_kwargs=BUDGET if method in ("pso", "gwo") else None)
            r.update(scenario=f"i{k + 1}_{wind}", ignition=list(IGNITIONS[k]), wind=wind)
            rows.append(r)
    return rows


def one_replan(job):
    k, seed = job
    sc = scenario(IGNITIONS[k], WINDS["moderate"])
    row = run_wind_change(sc, CTX, simulate, t_change=6, new_wind_dir_deg=90.0, n_units=N_UNITS, seed=seed,
                          fitness_kwargs={"seeds": FIRE_SEEDS}, pso_kwargs=BUDGET,
                          replan_kwargs={"n_particles": 20, "iterations": 15, "patience": 8})
    row.update(scenario=f"i{k + 1}_moderate")
    return row


def calibration_study():
    true = {"p_h": 0.45, "a": 0.06, "c1": 0.035, "c2": 0.10}
    no_units = lambda shape: np.full(shape, NO_SUPPRESSION, dtype=np.int64)
    fires = []
    for ign in ((40, 25), (20, 35)):
        sc = {**synthetic_hill(60, 60), "ignition": ign, "wind_dir_deg": 45.0, "wind_speed_kmh": 20.0, "steps": 25}
        share = np.mean([simulate({**sc, "params": true}, no_units((60, 60)), s) for s in range(100, 120)], axis=0)
        fires.append((sc, share >= 0.5))
    (cal_sc, cal_obs), (val_sc, val_obs) = fires
    res = calibrate(cal_sc, cal_obs, n_particles=15, iterations=20, seed=0)
    val = compare({"published": PUBLISHED, "calibrated": res["params"]}, val_sc, val_obs)
    return {"true": true, "published": PUBLISHED, "calibrated": res["params"],
            "dice_cal_published": res["dice_published"], "dice_cal_calibrated": res["dice_calibrated"],
            "dice_val_published": val["published"], "dice_val_calibrated": val["calibrated"],
            "history": res["history"], "n_evals": res["n_evals"],
            "observed_cells": [int(cal_obs.sum()), int(val_obs.sum())]}


def main():
    OUT.mkdir(exist_ok=True)
    start = time.perf_counter()
    with Pool() as pool:
        bench = pool.map_async(one_scenario, [(k, w) for k in range(5) for w in WINDS])
        replans = pool.map_async(one_replan, [(k, s) for k in range(5) for s in range(3)])
        calib = pool.apply_async(calibration_study)
        rows = [r for part in bench.get() for r in part]
        replan_rows = replans.get()
        calib_res = calib.get()
    meta = {"park": {"rows": PARK.rows, "cols": PARK.cols, "cell_m": PARK.cell_m, "burnable_cells": int(PARK.burnable.sum())},
            "ignitions": [list(i) for i in IGNITIONS], "winds_kmh": WINDS, "wind_dir_deg": WIND_DIR,
            "budget": BUDGET, "fire_seeds": FIRE_SEEDS, "n_units": N_UNITS, "steps": STEPS,
            "runtime_s": time.perf_counter() - start}
    (OUT / "benchmark.json").write_text(json.dumps({"meta": meta, "runs": rows}))
    (OUT / "replan.json").write_text(json.dumps(replan_rows))
    (OUT / "calibration.json").write_text(json.dumps(calib_res))
    print(f"{len(rows)} runs, {len(replan_rows)} re-plans in {meta['runtime_s']:.0f} s")


if __name__ == "__main__":
    main()
