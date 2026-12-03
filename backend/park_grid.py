"""Shared loader for the 100 m park grid (Jira GC-12, GC-14).

The GIS step (Khubaib, GC-10/GC-11) exports one folder:

    meta.json      {"cell_m": 100, "bounds": [south, west, north, east], "crs": "EPSG:..."}
    <name>.npy     one array per layer, all with the same shape (row 0 = north edge)

Layer names the code looks for:

    elevation      metres (from the DEM; the fire model needs it for slope)
    burnable       bool, or non_burnable (bool, True = rock, water, built-up)
    worldcover     ESA WorldCover class codes, turned into p_veg below
    travel_time    minutes from the nearest fire station (inf = unreachable)
    risk           0..1 fire-risk index (GC-21)

Any other .npy file in the folder is loaded too, under its file name.

    grid = load_grid("data/grid")
    scenario = fire_scenario(grid, ignition=(40, 120), wind_dir_deg=90, wind_speed_kmh=20, steps=30)
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path

import numpy as np

# Vegetation-type correction p_veg per ESA WorldCover class, after the classes in
# Alexandridis et al. (2008): forest like their pines (0.4), shrubs like their
# thickets (0), grass and crops like their agricultural land (-0.3).
# Classes not listed (built-up, bare, snow, water, wetland, mangroves, moss) do not burn.
P_VEG_BY_WORLDCOVER = {10: 0.4, 20: 0.0, 30: -0.3, 40: -0.3}


@dataclass
class ParkGrid:
    cell_m: float
    bounds: tuple[float, float, float, float]     # south, west, north, east
    crs: str
    layers: dict[str, np.ndarray]

    @property
    def shape(self) -> tuple[int, int]:
        return next(iter(self.layers.values())).shape

    def burnable(self) -> np.ndarray:
        if "burnable" in self.layers:
            return self.layers["burnable"].astype(bool)
        if "non_burnable" in self.layers:
            return ~self.layers["non_burnable"].astype(bool)
        if "worldcover" in self.layers:
            return np.isin(self.layers["worldcover"], list(P_VEG_BY_WORLDCOVER))
        raise KeyError("the grid needs a burnable, non_burnable or worldcover layer")

    def p_veg(self) -> np.ndarray | float:
        if "worldcover" not in self.layers:
            return 0.0
        codes = self.layers["worldcover"]
        out = np.zeros(codes.shape)
        for code, value in P_VEG_BY_WORLDCOVER.items():
            out[codes == code] = value
        return out

    def cell_of(self, lat: float, lon: float) -> tuple[int, int]:
        """Grid cell (row, col) of a point, e.g. a FIRMS fire detection."""
        south, west, north, east = self.bounds
        rows, cols = self.shape
        row = int((north - lat) / (north - south) * rows)
        col = int((lon - west) / (east - west) * cols)
        if not (0 <= row < rows and 0 <= col < cols):
            raise ValueError(f"point {lat}, {lon} is outside the grid")
        return row, col


def load_grid(folder: str | Path) -> ParkGrid:
    folder = Path(folder)
    meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    layers = {path.stem: np.load(path) for path in sorted(folder.glob("*.npy"))}
    if not layers:
        raise ValueError(f"no .npy layers in {folder}")
    shapes = {name: a.shape for name, a in layers.items()}
    if len(set(shapes.values())) != 1:
        raise ValueError(f"layers have different shapes: {shapes}")
    bounds = tuple(float(v) for v in meta["bounds"])
    if len(bounds) != 4:
        raise ValueError("meta.json bounds must be [south, west, north, east]")
    return ParkGrid(cell_m=float(meta["cell_m"]), bounds=bounds, crs=str(meta.get("crs", "")), layers=layers)


def fire_scenario(grid: ParkGrid, ignition, wind_dir_deg: float, wind_speed_kmh: float, steps: int) -> dict:
    """Scenario dict for firemodel.ca.simulate from a loaded grid."""
    scenario = {
        "burnable": grid.burnable(),
        "p_veg": grid.p_veg(),
        "cell_m": grid.cell_m,
        "ignition": tuple(ignition),
        "wind_dir_deg": float(wind_dir_deg),
        "wind_speed_kmh": float(wind_speed_kmh),
        "steps": int(steps),
    }
    if "elevation" in grid.layers:
        scenario["elevation"] = grid.layers["elevation"].astype(float)
    return scenario
