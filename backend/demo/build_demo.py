"""Build the dashboard's demo data (supports GC-36 / GC-37).

    cd backend
    python -m demo.build_demo                 # writes ../frontend/data/demo/
    python -m demo.build_demo --quick         # small budget, for a fast check

For every demo scenario (high-risk ignition point x wind direction) it runs the
real optimizer code, via runner.run(): no response, random, greedy, GWO and PSO.
Each method gets the same evaluation budget and the same common fire seeds.
Then it records one fire per method for the animation and the crew route of
every unit.

Output
    grid.json              the grid, risk layer, travel times, stations
    scenarios.json         index of scenarios
    scenario_<id>.json     the five runs of one scenario
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import time

import numpy as np

from optimizer.export import fire_payload, grid_payload, run_payload
from optimizer.response import GridContext, decode, empty_schedule, suppression_schedule
from optimizer.runner import METHODS, run

from .standin_fire import simulate, wind_strength_from_speed
from .synthetic_park import build_park, ignition_points

MINUTES_PER_STEP = 5.0
STEPS = 30
P_BASE = 0.24
WIND_SPEED_KMH = 20.0
WIND_DIRS = (0.0, 90.0, 180.0, 270.0)
SEEDS = (11, 22)
ANIMATION_SEED = 11
N_UNITS = 4
MIN_BURNED = 40          # skip scenarios where the fire dies out by itself

DEFAULT_OUT = Path(__file__).resolve().parents[2] / "frontend" / "data" / "demo"


def write_json(path: Path, data) -> None:
    path.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")


def build(out_dir: Path, quick: bool = False, n_ignitions: int = 5) -> list[dict]:
    out_dir.mkdir(parents=True, exist_ok=True)
    park = build_park()
    ctx = GridContext(park.burnable, park.travel_minutes, minutes_per_step=MINUTES_PER_STEP)
    opt_kw = {"n_particles": 10, "iterations": 4, "patience": None} if quick else \
             {"n_particles": 20, "iterations": 25, "patience": 10}

    stations = [{"id": s.id, "name": s.name, "row": s.row, "col": s.col} for s in park.stations]
    write_json(out_dir / "grid.json", {
        "demo": True,
        **grid_payload(park.burnable, park.risk, park.travel_minutes, park.bounds, park.cell_m,
                       MINUTES_PER_STEP, stations),
    })

    index = []
    for k, ignition in enumerate(ignition_points(park, n=n_ignitions)):
        for wind in WIND_DIRS:
            scenario = {
                "burnable": park.burnable, "risk": park.risk, "ignition": ignition,
                "wind_dir_deg": wind, "wind_strength": wind_strength_from_speed(WIND_SPEED_KMH),
                "p_base": P_BASE, "steps": STEPS,
            }
            sid = f"i{k + 1}_w{int(wind):03d}"
            start = time.perf_counter()
            runs = {}
            for method in METHODS:          # pso, gwo, greedy, random, none
                row = run(method, scenario, ctx, simulate, n_units=N_UNITS, seed=k,
                          fitness_kwargs={"seeds": SEEDS},
                          optimiser_kwargs=opt_kw if method in ("pso", "gwo") else None)
                if method == "none":
                    schedule, cells = empty_schedule(ctx), []
                else:
                    plan = decode(np.asarray(row["cells"], dtype=float).ravel(), ctx)
                    schedule, cells = suppression_schedule(plan, ctx), plan.cells.tolist()
                ignite = simulate(scenario, schedule, ANIMATION_SEED, record=True)
                arrival = [park.travel_minutes[r, c] for r, c in cells]
                routes = [{"unit": u + 1, **park.route(r, c)} for u, (r, c) in enumerate(cells)]
                runs[method] = run_payload(row, fire_payload(ignite, STEPS, MINUTES_PER_STEP), arrival, routes)

            none_burned = runs["none"]["mean_burned_cells"]
            if none_burned < MIN_BURNED:
                print(f"skip {sid}: fire dies out by itself ({none_burned:.0f} cells)")
                continue
            write_json(out_dir / f"scenario_{sid}.json", {
                "id": sid, "ignition": list(ignition), "wind_dir_deg": wind,
                "wind_speed_kmh": WIND_SPEED_KMH, "n_units": N_UNITS, "runs": runs,
            })
            summary = {m: runs[m]["mean_burned_cells"] for m in runs}
            index.append({"id": sid, "ignition": list(ignition), "wind_dir_deg": wind,
                          "wind_speed_kmh": WIND_SPEED_KMH, "n_units": N_UNITS,
                          "mean_burned_cells": summary, "file": f"scenario_{sid}.json"})
            print(f"{sid}: " + "  ".join(f"{m} {v:.0f}" for m, v in summary.items())
                  + f"   ({time.perf_counter() - start:.0f}s)")

    write_json(out_dir / "scenarios.json", {"demo": True, "scenarios": index})
    return index


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--quick", action="store_true", help="tiny optimiser budget, for testing")
    args = parser.parse_args()
    index = build(args.out, quick=args.quick)
    print(f"wrote {len(index)} scenarios to {args.out}")


if __name__ == "__main__":
    main()
