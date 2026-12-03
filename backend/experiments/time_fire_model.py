"""Time one fire simulation (Jira GC-14).

    cd backend
    python -m experiments.time_fire_model                    # synthetic park-sized grid (100 m)
    python -m experiments.time_fire_model --grid data/grid   # the real grid from GC-10

Prints the median time of one simulation and what that means for the
experiments: 15 scenarios x 10 runs, with PSO and GWO each using
30 particles x 61 swarm updates x 3 seeds of simulations per run.
"""

from __future__ import annotations

import argparse
import statistics
import time

import numpy as np

from demo.synthetic_park import build_park
from firemodel.ca import simulate
from optimizer.response import NO_SUPPRESSION
from park_grid import fire_scenario, load_grid

SIMS_PER_OPTIMISER_RUN = 30 * 61 * 3
OPTIMISER_RUNS = 15 * 10 * 2                 # 15 scenarios x 10 runs x (PSO + GWO)


def synthetic_scenario(steps: int) -> dict:
    park = build_park(cell_m=100.0)
    rr, cc = np.mgrid[0:park.rows, 0:park.cols]
    elevation = 600 + 500 * np.exp(-((rr - 0.4 * park.rows) / (0.2 * park.rows)) ** 2)   # one west-east ridge
    r, c = divmod(int(np.nanargmax(park.risk)), park.cols)        # start at the highest-risk cell
    return {"burnable": park.burnable, "elevation": elevation, "cell_m": 100.0, "ignition": (r, c),
            "wind_dir_deg": 90.0, "wind_speed_kmh": 20.0, "steps": steps}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--grid", help="folder exported by the GIS step (meta.json + .npy layers)")
    parser.add_argument("--ignition", type=int, nargs=2, metavar=("ROW", "COL"))
    parser.add_argument("--steps", type=int, default=30)
    parser.add_argument("--runs", type=int, default=50)
    args = parser.parse_args()

    if args.grid:
        grid = load_grid(args.grid)
        if not args.ignition:
            parser.error("--ignition ROW COL is required with --grid")
        scenario = fire_scenario(grid, args.ignition, wind_dir_deg=90, wind_speed_kmh=20, steps=args.steps)
        source = f"real grid {args.grid}"
    else:
        scenario = synthetic_scenario(args.steps)
        source = "synthetic park-sized grid"
    no_units = np.full(scenario["burnable"].shape, NO_SUPPRESSION, dtype=np.int64)

    times, burned = [], []
    for seed in range(args.runs):
        start = time.perf_counter()
        burned.append(int(simulate(scenario, no_units, seed).sum()))
        times.append(time.perf_counter() - start)

    median_ms = 1000 * statistics.median(times)
    total_h = median_ms / 1000 * SIMS_PER_OPTIMISER_RUN * OPTIMISER_RUNS / 3600
    rows, cols = scenario["burnable"].shape
    print(f"{source}: {rows} x {cols} cells, ignition {tuple(scenario['ignition'])}, {args.steps} steps")
    print(f"one simulation: median {median_ms:.2f} ms over {args.runs} runs "
          f"(min {1000 * min(times):.2f}, max {1000 * max(times):.2f}); mean burned {statistics.mean(burned):.0f} cells")
    print(f"PSO + GWO for 15 scenarios x 10 runs: about {total_h:.1f} hours of simulation on this computer")


if __name__ == "__main__":
    main()
