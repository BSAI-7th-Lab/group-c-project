"""JSON shapes the dashboard reads (contract with the API, GC-33).

The demo builder writes these to files. The FastAPI endpoints should return the
same shapes, so the dashboard works the same with either source.

Grids are sent as flat row-major lists (index = row * cols + col).

grid      GET  /api/grid
    {rows, cols, cell_m, bounds: [[south, west], [north, east]], minutes_per_step,
     stations: [{id, name, row, col}], burnable: [0|1], risk: [0..1 | null],
     travel_minutes: [float | null]}

fire      POST /api/simulate   {ignition: [r, c], wind_dir_deg, wind_speed_kmh}
    {steps, minutes_per_step, burned_cells, ignited: [[cell_index, step], ...]}
    only cells that caught fire are listed, in order of ignition

run       POST /api/optimize   {ignition, wind_dir_deg, wind_speed_kmh, n_units, method}
    fire fields plus {method, cells: [[r, c]], arrival_minutes: [float], fitness,
     travel_minutes, n_evals, runtime_s, history: [float], routes: [route]}

route     (inside run.routes; from ACO, GC-27)
    {unit, station, path: [[r, c], ...], minutes}
"""

from __future__ import annotations

import math
from typing import Iterable

import numpy as np


def flat(a: np.ndarray, decimals: int | None = None) -> list:
    """Row-major list; NaN and inf become null; optional rounding."""
    out = []
    for v in np.asarray(a).ravel().tolist():
        if isinstance(v, float):
            if not math.isfinite(v):
                v = None
            elif decimals is not None:
                v = round(v, decimals)
        elif isinstance(v, bool):
            v = int(v)
        out.append(v)
    return out


def grid_payload(burnable, risk, travel_minutes, bounds, cell_m, minutes_per_step, stations: Iterable[dict]) -> dict:
    burnable = np.asarray(burnable, dtype=bool)
    south, west, north, east = bounds
    return {
        "rows": int(burnable.shape[0]),
        "cols": int(burnable.shape[1]),
        "cell_m": float(cell_m),
        "bounds": [[south, west], [north, east]],
        "minutes_per_step": float(minutes_per_step),
        "stations": list(stations),
        "burnable": flat(burnable.astype(np.int8)),
        "risk": flat(risk, 3),
        "travel_minutes": flat(travel_minutes, 1),
    }


def fire_payload(ignite_step: np.ndarray, steps: int, minutes_per_step: float) -> dict:
    """ignite_step: int grid, step at which each cell caught fire, -1 if it never did."""
    flat_steps = np.asarray(ignite_step).ravel()
    idx = np.flatnonzero(flat_steps >= 0)
    idx = idx[np.argsort(flat_steps[idx], kind="stable")]
    return {
        "steps": int(steps),
        "minutes_per_step": float(minutes_per_step),
        "burned_cells": int(idx.size),
        "ignited": [[int(i), int(flat_steps[i])] for i in idx],
    }


def run_payload(row: dict, fire: dict, arrival_minutes: Iterable[float], routes: list[dict]) -> dict:
    """Merge a runner.run() row with the animation fire and the crew routes."""
    out = dict(fire)
    out.update({
        "method": row["method"],
        "cells": [[int(r), int(c)] for r, c in row["cells"]],
        "arrival_minutes": [round(float(m), 1) for m in arrival_minutes],
        "mean_burned_cells": round(float(row["burned_cells"]), 2),
        "fitness": round(float(row["fitness"]), 3),
        "travel_minutes": round(float(row["travel_minutes"]), 1),
        "n_evals": int(row["n_evals"]),
        "runtime_s": round(float(row["runtime_s"]), 3),
        "history": [round(float(h), 3) for h in row["history"]],
        "routes": routes,
    })
    return out
