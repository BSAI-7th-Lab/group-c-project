"""Pre-compute the demo scenarios so the API answers them at once (Jira GC-34).

    cd backend
    python -m experiments.precompute_scenarios            # writes data/scenarios/
    python -m experiments.precompute_scenarios --quick    # small budget, for a fast check

15 scenarios: 5 high-risk ignition points x 3 wind conditions (calm, moderate,
strong). For each one it runs all five methods (none, random, greedy, GWO, PSO)
with the real fire model and stores them in the same shape as the live API, so
POST /api/simulate and /api/optimize return the stored result when a request
matches a scenario. The ignition points and winds are placeholders on the demo
grid until GC-31 (scenarios from the real risk map and Open-Meteo winds).

Output: data/scenarios/scenarios.json (index) and scenario_<id>.json per scenario.
"""

from __future__ import annotations

import argparse
import json
import time

from api.main import PARK, SCENARIO_DIR, run_result
from demo.synthetic_park import ignition_points
from optimizer.runner import METHODS

WINDS = (("calm", 5.0), ("moderate", 15.0), ("strong", 30.0))   # km/h
WIND_DIR_DEG = 45.0          # blowing toward the north-east
N_UNITS = 4


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--quick", action="store_true", help="tiny optimiser budget, for testing")
    args = parser.parse_args()
    budget = {"n_particles": 8, "iterations": 3, "patience": None} if args.quick else \
             {"n_particles": 20, "iterations": 25, "patience": 10}

    SCENARIO_DIR.mkdir(parents=True, exist_ok=True)
    index = []
    for k, ignition in enumerate(ignition_points(PARK, n=5)):
        for label, speed in WINDS:
            sid = f"i{k + 1}_{label}"
            start = time.perf_counter()
            sc = {"burnable": PARK.burnable, "ignition": ignition, "wind_dir_deg": WIND_DIR_DEG,
                  "wind_speed_kmh": speed, "cell_m": PARK.cell_m, "steps": 30}
            runs = {m: run_result(sc, m, N_UNITS, budget) for m in METHODS}
            data = {"id": sid, "ignition": list(ignition), "wind": label, "wind_dir_deg": WIND_DIR_DEG,
                    "wind_speed_kmh": speed, "n_units": N_UNITS, "runs": runs}
            (SCENARIO_DIR / f"scenario_{sid}.json").write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
            summary = {m: runs[m]["mean_burned_cells"] for m in runs}
            index.append({**{k2: data[k2] for k2 in ("id", "ignition", "wind", "wind_dir_deg", "wind_speed_kmh", "n_units")},
                          "mean_burned_cells": summary, "file": f"scenario_{sid}.json"})
            print(f"{sid}: " + "  ".join(f"{m} {v:.0f}" for m, v in summary.items())
                  + f"   ({time.perf_counter() - start:.0f}s)")
    (SCENARIO_DIR / "scenarios.json").write_text(json.dumps({"scenarios": index}, indent=1), encoding="utf-8")
    print(f"wrote {len(index)} scenarios to {SCENARIO_DIR}")


if __name__ == "__main__":
    main()
