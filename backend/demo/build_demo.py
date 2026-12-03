"""Build the dashboard's demo data (supports GC-36 / GC-37 / GC-44 / GC-46).

    cd backend
    python -m demo.build_demo                 # synthetic grid, writes ../frontend/data/demo/
    python -m demo.build_demo --quick         # small budget, for a fast check

    # The real park (GC-44): the GIS grid folder, its scenarios (GC-31) and the
    # cellular-automaton fire model; crew routes from the ACO planner (GC-46)
    python -m demo.build_demo --grid data/grid --scenarios data/scenarios_real.json \
        --fire ca --router routing.router:demo_router --out ../frontend/data/park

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
import math
from pathlib import Path
import time

import numpy as np

from optimizer.export import fire_payload, grid_payload, run_payload
from optimizer.response import GridContext, decode, empty_schedule, suppression_schedule
from optimizer.runner import METHODS, run

from .grid_park import ca_scenario, load_grid_park
from .standin_fire import simulate as standin_simulate, wind_strength_from_speed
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


def json_safe(value):
    """Replace inf / NaN (anywhere in nested data) with None: browsers reject Infinity in JSON."""
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {k: json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(v) for v in value]
    if isinstance(value, np.generic):
        return json_safe(value.item())
    return value


def write_json(path: Path, data) -> None:
    path.write_text(json.dumps(json_safe(data), separators=(",", ":"), allow_nan=False), encoding="utf-8")


def load_router(spec: str | None, grid_dir: Path | None):
    """'module:factory' -> factory(grid_dir), an object with route(row, col, fire=None) -> dict."""
    if not spec:
        return None
    import importlib
    module, _, attr = spec.partition(":")
    return getattr(importlib.import_module(module), attr or "demo_router")(grid_dir)


def demo_scenarios(park, scenarios_file: Path | None, n_ignitions: int) -> list[dict]:
    """The scenario list: from a GC-31 scenarios file, else high-risk points x four wind directions."""
    if scenarios_file:
        data = json.loads(Path(scenarios_file).read_text(encoding="utf-8"))
        return [{"id": sc["id"], "ignition": tuple(sc["ignition"]), "wind_dir_deg": float(sc["wind_dir_deg"]),
                 "wind_speed_kmh": float(sc["wind_speed_kmh"]), "steps": int(sc.get("steps", STEPS)),
                 "wind": sc.get("wind"), "wind_change": sc.get("wind_change")}
                for sc in data["scenarios"]]
    return [{"id": f"i{k + 1}_w{int(wind):03d}", "ignition": ignition, "wind_dir_deg": wind,
             "wind_speed_kmh": WIND_SPEED_KMH, "steps": STEPS, "wind": None, "wind_change": None}
            for k, ignition in enumerate(ignition_points(park, n=n_ignitions)) for wind in WIND_DIRS]


def build(out_dir: Path, quick: bool = False, n_ignitions: int = 5, grid_dir: Path | None = None,
          scenarios_file: Path | None = None, fire: str = "standin", router_spec: str | None = None) -> list[dict]:
    out_dir.mkdir(parents=True, exist_ok=True)
    park = load_grid_park(grid_dir) if grid_dir else build_park()
    if fire == "ca":
        from firemodel.ca import simulate as fire_model      # Zain's model (GC-13), on his branch until PR #2 merges
    else:
        fire_model = standin_simulate
    router = load_router(router_spec, grid_dir)
    ctx = GridContext(park.burnable, park.travel_minutes, minutes_per_step=MINUTES_PER_STEP)
    opt_kw = {"n_particles": 10, "iterations": 4, "patience": None} if quick else \
             {"n_particles": 20, "iterations": 25, "patience": 10}

    stations = [{"id": s.id, "name": s.name, "row": s.row, "col": s.col} for s in park.stations]
    write_json(out_dir / "grid.json", {
        "demo": grid_dir is None,
        **({"sources": park.source, "fire_model": fire, "routes": "aco" if router else "grid shortest path"}
           if grid_dir else {}),
        **grid_payload(park.burnable, park.risk, park.travel_minutes, park.bounds, park.cell_m,
                       MINUTES_PER_STEP, stations),
    })

    index = []
    for k, sc_meta in enumerate(demo_scenarios(park, scenarios_file, n_ignitions)):
        ignition, wind, speed, steps = sc_meta["ignition"], sc_meta["wind_dir_deg"], sc_meta["wind_speed_kmh"], sc_meta["steps"]
        if fire == "ca":
            scenario = ca_scenario(park, ignition, wind, speed, steps, sc_meta["wind_change"])
        else:
            scenario = {
                "burnable": park.burnable, "risk": park.risk, "ignition": ignition,
                "wind_dir_deg": wind, "wind_strength": wind_strength_from_speed(speed),
                "p_base": P_BASE, "steps": steps,
            }
            if sc_meta["wind_change"]:
                scenario["wind_change"] = dict(sc_meta["wind_change"])
        sid = sc_meta["id"]
        start = time.perf_counter()
        runs = {}
        for method in METHODS:          # pso, gwo, greedy, random, none
            row = run(method, scenario, ctx, fire_model, n_units=N_UNITS, seed=k,
                      fitness_kwargs={"seeds": SEEDS},
                      optimiser_kwargs=opt_kw if method in ("pso", "gwo") else None)
            if method == "none":
                schedule, cells = empty_schedule(ctx), []
            else:
                plan = decode(np.asarray(row["cells"], dtype=float).ravel(), ctx)
                schedule, cells = suppression_schedule(plan, ctx), plan.cells.tolist()
            ignite = fire_model(scenario, schedule, ANIMATION_SEED, record=True)
            arrival = [park.travel_minutes[r, c] for r, c in cells]
            if router is not None:          # ACO crew routes that keep away from this run's fire (GC-27/GC-28)
                routes = [{"unit": u + 1, **router.route(r, c, fire=ignite, minutes_per_step=MINUTES_PER_STEP)}
                          for u, (r, c) in enumerate(cells)]
            else:
                routes = [{"unit": u + 1, **park.route(r, c)} for u, (r, c) in enumerate(cells)]
            runs[method] = run_payload(row, fire_payload(ignite, steps, MINUTES_PER_STEP), arrival, routes)

        none_burned = runs["none"]["mean_burned_cells"]
        if none_burned < MIN_BURNED and not scenarios_file:
            print(f"skip {sid}: fire dies out by itself ({none_burned:.0f} cells)")
            continue
        extra = {"wind": sc_meta["wind"]} if sc_meta["wind"] else {}
        if sc_meta["wind_change"]:
            extra["wind_change"] = sc_meta["wind_change"]
        write_json(out_dir / f"scenario_{sid}.json", {
            "id": sid, "ignition": list(ignition), "wind_dir_deg": wind,
            "wind_speed_kmh": speed, "n_units": N_UNITS, **extra, "runs": runs,
        })
        summary = {m: runs[m]["mean_burned_cells"] for m in runs}
        index.append({"id": sid, "ignition": list(ignition), "wind_dir_deg": wind,
                      "wind_speed_kmh": speed, "n_units": N_UNITS, **extra,
                      "mean_burned_cells": summary, "file": f"scenario_{sid}.json"})
        print(f"{sid}: " + "  ".join(f"{m} {v:.0f}" for m, v in summary.items())
              + f"   ({time.perf_counter() - start:.0f}s)")

    write_json(out_dir / "scenarios.json", {"demo": grid_dir is None, "scenarios": index})
    return index


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--quick", action="store_true", help="tiny optimiser budget, for testing")
    parser.add_argument("--grid", type=Path, help="real park grid folder (GC-10/GC-11/GC-22)")
    parser.add_argument("--scenarios", type=Path, help="scenario list from GC-31 (scenarios.json)")
    parser.add_argument("--fire", choices=("standin", "ca"), default=None,
                        help="fire model: the demo stand-in or the cellular automaton (default: ca with --grid)")
    parser.add_argument("--router", help="crew routes, module:factory, e.g. routing.router:demo_router (GC-46)")
    args = parser.parse_args()
    fire = args.fire or ("ca" if args.grid else "standin")
    index = build(args.out, quick=args.quick, grid_dir=args.grid, scenarios_file=args.scenarios,
                  fire=fire, router_spec=args.router)
    print(f"wrote {len(index)} scenarios to {args.out}")


if __name__ == "__main__":
    main()
