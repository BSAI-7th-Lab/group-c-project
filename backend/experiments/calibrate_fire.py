"""Calibrate the fire model on a recorded FIRMS fire, then validate it on another (Jira GC-23, GC-24).

    cd backend
    # GC-23: calibrate on one fire
    python -m experiments.calibrate_fire calibrate --grid data/grid --firms fires.csv \\
        --start 2024-05-10 --end 2024-05-11 --wind-from-deg 250 --wind-kmh 18 --name may2024
    # GC-24: compare published vs calibrated parameters on a different fire
    python -m experiments.calibrate_fire validate --grid data/grid --firms fires.csv \\
        --start 2023-04-20 --end 2023-04-21 --wind-from-deg 230 --wind-kmh 12 \\
        --params experiments/results/calibration_may2024.json --name apr2023

--firms is a FIRMS archive CSV (columns latitude, longitude, acq_date, acq_time).
Only detections between --start and --end (inclusive) are used: the earliest one
is the ignition, all of them (grown to the 375 m pixel size) are the observed fire.
--wind-from-deg is the direction the wind comes FROM, as Open-Meteo reports it.
Results are written to experiments/results/ as JSON.
"""

from __future__ import annotations

import argparse
import csv
from datetime import date, datetime
import json
import math
from pathlib import Path

from firemodel.ca import PUBLISHED
from firemodel.calibration import calibrate, compare, detection_mask
from park_grid import fire_scenario, load_grid

RESULTS = Path(__file__).resolve().parent / "results"
VIIRS_PIXEL_M = 375.0


def load_fire(grid, csv_path: str | Path, start: date, end: date) -> dict:
    """Ignition cell, observed burned mask and time span of one fire from a FIRMS CSV."""
    points = []
    with open(csv_path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            when = datetime.strptime(f"{row['acq_date']} {int(row['acq_time']):04d}", "%Y-%m-%d %H%M")
            if not (start <= when.date() <= end):
                continue
            try:
                points.append((when, grid.cell_of(float(row["latitude"]), float(row["longitude"]))))
            except ValueError:
                continue                     # detection outside the park grid
    if not points:
        raise ValueError(f"no FIRMS detections inside the grid between {start} and {end}")
    points.sort()
    buffer_cells = max(1, round(VIIRS_PIXEL_M / 2 / grid.cell_m))
    observed = detection_mask([cell for _, cell in points], grid.shape, buffer_cells)
    span = (points[-1][0] - points[0][0]).total_seconds() / 60
    return {"ignition": points[0][1], "observed": observed, "span_minutes": span, "n_detections": len(points)}


def build(args) -> tuple[dict, dict]:
    grid = load_grid(args.grid)
    fire = load_fire(grid, args.firms, date.fromisoformat(args.start), date.fromisoformat(args.end))
    steps = args.steps or max(6, math.ceil(fire["span_minutes"] / args.minutes_per_step))
    wind_toward = (args.wind_from_deg + 180.0) % 360.0
    scenario = fire_scenario(grid, fire["ignition"], wind_dir_deg=wind_toward, wind_speed_kmh=args.wind_kmh, steps=steps)
    return scenario, fire


def main(argv=None) -> dict:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", choices=("calibrate", "validate"))
    parser.add_argument("--grid", required=True)
    parser.add_argument("--firms", required=True)
    parser.add_argument("--start", required=True, help="first day of the fire, YYYY-MM-DD")
    parser.add_argument("--end", required=True, help="last day of the fire, YYYY-MM-DD")
    parser.add_argument("--wind-from-deg", type=float, required=True)
    parser.add_argument("--wind-kmh", type=float, required=True)
    parser.add_argument("--minutes-per-step", type=float, default=5.0)
    parser.add_argument("--steps", type=int, help="time steps (default: the detections' time span)")
    parser.add_argument("--params", help="calibration result JSON (validate mode)")
    parser.add_argument("--particles", type=int, default=15)
    parser.add_argument("--iterations", type=int, default=20)
    parser.add_argument("--name", default="fire")
    parser.add_argument("--out", type=Path, default=RESULTS)
    args = parser.parse_args(argv)

    scenario, fire = build(args)
    info = {"fire": args.name, "start": args.start, "end": args.end, "n_detections": fire["n_detections"],
            "ignition": list(fire["ignition"]), "steps": scenario["steps"], "observed_cells": int(fire["observed"].sum()),
            "wind_toward_deg": scenario["wind_dir_deg"], "wind_kmh": args.wind_kmh}
    if args.mode == "calibrate":
        res = calibrate(scenario, fire["observed"], n_particles=args.particles, iterations=args.iterations)
        result = {**info, **res}
        print(f"Dice published {res['dice_published']:.3f} -> calibrated {res['dice_calibrated']:.3f}; params {res['params']}")
    else:
        if not args.params:
            parser.error("validate needs --params (a calibration result JSON)")
        calibrated = json.loads(Path(args.params).read_text(encoding="utf-8"))["params"]
        scores = compare({"published": PUBLISHED, "calibrated": calibrated}, scenario, fire["observed"])
        best = max(scores, key=scores.get)
        result = {**info, "dice": scores, "keep": best, "params": calibrated if best == "calibrated" else PUBLISHED}
        print(f"Dice published {scores['published']:.3f}, calibrated {scores['calibrated']:.3f}: keep the {best} parameters")

    args.out.mkdir(parents=True, exist_ok=True)
    path = args.out / f"{'calibration' if args.mode == 'calibrate' else 'validation'}_{args.name}.json"
    path.write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(f"wrote {path}")
    return result


if __name__ == "__main__":
    main()
