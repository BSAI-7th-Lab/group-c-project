"""The real 100 m park grid as a dashboard park (Jira GC-44).

    park = load_grid_park("data/grid")       # the folder written by the GIS step (GC-10/GC-11/GC-22)

Returns the same DemoPark object as demo/synthetic_park.py, so build_demo.py,
the mock API and the optimizer use the real grid without other changes.

The folder is the one backend/park_grid.py reads (meta.json + one .npy per
layer, row 0 = north). Layers used here:

    burnable.npy         bool                       (GC-10)
    travel_time.npy      minutes from the nearest station, inf = unreachable (GC-11)
    nearest_station.npy  index into ../stations.json, -1 = unreachable     (GC-11)
    travel_pred.npy      flat index of the previous cell on the fastest path (GC-11)
    risk.npy             0..1 learned fire risk, NaN on non-burnable cells   (GC-21/GC-22)
    elevation.npy, worldcover.npy  passed on to the fire model (slope, vegetation)

stations.json (next to the folder, or inside it) lists the fire stations:
[{"id": "S1", "name": ..., "row": ..., "col": ...}, ...].
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from .synthetic_park import DemoPark, Station

REQUIRED = ("meta.json", "burnable.npy", "travel_time.npy", "risk.npy")


def _stations_file(folder: Path) -> Path:
    for p in (folder / "stations.json", folder.parent / "stations.json"):
        if p.exists():
            return p
    raise FileNotFoundError(f"stations.json not found in {folder} or {folder.parent}")


def load_grid_park(folder: str | Path) -> DemoPark:
    folder = Path(folder)
    missing = [name for name in REQUIRED if not (folder / name).exists()]
    if missing:
        raise FileNotFoundError(f"{folder} is missing {', '.join(missing)} (run the GIS step first)")
    meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    south, west, north, east = (float(v) for v in meta["bounds"])
    burnable = np.load(folder / "burnable.npy").astype(bool)
    travel = np.load(folder / "travel_time.npy").astype(float)
    risk = np.load(folder / "risk.npy").astype(float)
    if not (burnable.shape == travel.shape == risk.shape):
        raise ValueError("burnable, travel_time and risk must have the same shape")
    rows, cols = burnable.shape
    risk = np.where(burnable, risk, np.nan)

    stations = [Station(id=s["id"], name=s["name"], row=int(s["row"]), col=int(s["col"]))
                for s in json.loads(_stations_file(folder).read_text(encoding="utf-8"))]
    station_cells = {s.row * cols + s.col for s in stations}

    if (folder / "travel_pred.npy").exists():
        parent = np.load(folder / "travel_pred.npy").astype(np.int64).reshape(rows, cols)
        parent[parent < 0] = -1                              # scipy marks sources and unreachable cells -9999
        for idx in station_cells:
            parent.flat[idx] = -1
    else:
        parent = np.full((rows, cols), -1, dtype=np.int64)
    if (folder / "nearest_station.npy").exists():
        source = np.load(folder / "nearest_station.npy").astype(np.int64)
        source[source < 0] = 0
    else:
        source = np.zeros((rows, cols), dtype=np.int64)
    roads = np.load(folder / "road_speed_kmh.npy") > 0 if (folder / "road_speed_kmh.npy").exists() \
        else np.zeros((rows, cols), dtype=bool)

    park = DemoPark(rows, cols, float(meta["cell_m"]), (south, west, north, east), burnable, risk, travel,
                    stations, roads, parent, source)
    park.layers = {name: np.load(folder / f"{name}.npy") for name in ("elevation", "worldcover", "in_park")
                   if (folder / f"{name}.npy").exists()}
    park.source = meta.get("sources", {})
    return park


def ca_scenario(park: DemoPark, ignition, wind_dir_deg: float, wind_speed_kmh: float, steps: int,
                wind_change: dict | None = None) -> dict:
    """Scenario for the cellular-automaton fire model (firemodel/ca.py) on a loaded grid.

    Same keys as park_grid.fire_scenario(): slope from the DEM, vegetation from WorldCover.
    """
    sc = {"burnable": park.burnable, "ignition": tuple(int(v) for v in ignition), "wind_dir_deg": float(wind_dir_deg),
          "wind_speed_kmh": float(wind_speed_kmh), "cell_m": park.cell_m, "steps": int(steps)}
    layers = getattr(park, "layers", {})
    if "elevation" in layers:
        sc["elevation"] = layers["elevation"].astype(float)
    if "worldcover" in layers:
        p_veg = np.zeros(park.burnable.shape)
        for code, value in {10: 0.4, 20: 0.0, 30: -0.3, 40: -0.3}.items():   # as park_grid.P_VEG_BY_WORLDCOVER
            p_veg[layers["worldcover"] == code] = value
        sc["p_veg"] = p_veg
    if wind_change:
        sc["wind_change"] = dict(wind_change)
    return sc
