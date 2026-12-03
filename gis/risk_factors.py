"""GC-11 (part 2): the six fire-risk factor layers, each normalised to 0..1.

    python risk_factors.py        # needs out/grid/ from build_grid.py and travel_time.py

f1 fire_history     density of past VIIRS fire detections (Gaussian kernel, sigma 375 m = one VIIRS pixel)
f2 fuel             WorldCover fuel score (trees 1, shrubs .85, grass .7, crops .4, else 0)
f3 slope            slope / 45 deg, capped at 1 (fire runs faster uphill)
f4 aspect           (1 + cos(aspect - 202.5 deg)) / 2: south-south-west faces get the most sun and dry first;
                    flat cells 0.5
f5 near_roads       exp(-d / 1 km), d = distance to the nearest road, track or trail (people start fires)
f6 near_settlements exp(-d / 1.5 km), d = distance to the nearest built-up cell or OSM settlement

Writes out/grid/f_<name>.npy (fire history from 2012-2021, the map the
dashboard shows) and out/factors_summary.json. risk_pso.py rebuilds the fire
history for its own training window, so the training never sees later fires.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from scipy import ndimage

import firms
import grid_def as G
import osm

HERE = Path(__file__).resolve().parent
RAW, GRID = HERE / "raw", HERE / "out" / "grid"
FACTORS = ("fire_history", "fuel", "slope", "aspect", "near_roads", "near_settlements")
HISTORY_YEARS = (2012, 2021)


def fire_history(detections, first_year: int, last_year: int) -> np.ndarray:
    counts = firms.count_grid(detections, first_year, last_year)
    sigma_cells = 375.0 / G.CELL_M
    dens = ndimage.gaussian_filter(counts, sigma=sigma_cells, mode="constant")
    return dens / dens.max() if dens.max() > 0 else dens


def distance_m(mask: np.ndarray) -> np.ndarray:
    """Distance in metres from every cell to the nearest True cell."""
    if not mask.any():
        return np.full(mask.shape, np.inf)
    return ndimage.distance_transform_edt(~mask, sampling=(G.DLAT * G.M_PER_DEG_LAT, G.DLON * G.M_PER_DEG_LON))


def static_factors(grid: Path = GRID, raw: Path = RAW) -> dict[str, np.ndarray]:
    fuel = np.load(grid / "fuel.npy").astype(float)
    slope = np.load(grid / "slope.npy").astype(float)
    aspect = np.load(grid / "aspect.npy").astype(float)
    worldcover = np.load(grid / "worldcover.npy")
    road_speed = np.load(grid / "road_speed_kmh.npy")

    f_aspect = np.where(aspect < 0, 0.5, (1 + np.cos(np.radians(aspect - 202.5))) / 2)
    places = osm.load(raw)["places"]
    settle = worldcover == 50
    if places:
        lat = [p["lat"] for p in places if p["place"] in ("village", "hamlet", "town", "suburb", "neighbourhood", "city")]
        lon = [p["lon"] for p in places if p["place"] in ("village", "hamlet", "town", "suburb", "neighbourhood", "city")]
        r, c = G.cell_of(lat, lon)
        ok = r >= 0
        settle = settle.copy()
        settle[r[ok], c[ok]] = True
    return {
        "fuel": np.clip(fuel, 0, 1),
        "slope": np.clip(slope / 45.0, 0, 1),
        "aspect": f_aspect,
        "near_roads": np.exp(-distance_m(road_speed > 0) / 1000.0),
        "near_settlements": np.exp(-distance_m(settle) / 1500.0),
    }


def all_factors(detections, history_years, grid: Path = GRID, raw: Path = RAW) -> dict[str, np.ndarray]:
    f = {"fire_history": fire_history(detections, *history_years)}
    f.update(static_factors(grid, raw))
    return {k: f[k] for k in FACTORS}


def build(grid: Path = GRID, raw: Path = RAW) -> dict:
    det = firms.load_detections(raw)
    f = all_factors(det, HISTORY_YEARS, grid, raw)
    for k, v in f.items():
        np.save(grid / f"f_{k}.npy", v.astype(np.float32))
    park = np.load(grid / "in_park.npy")
    summary = {"viirs_detections_in_grid": int(firms.count_grid(det, 2012, 2100).sum()),
               "factors_mean_in_park": {k: round(float(v[park].mean()), 3) for k, v in f.items()}}
    (grid.parent / "factors_summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    return summary


if __name__ == "__main__":
    print(json.dumps(build(), indent=1))
