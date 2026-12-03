"""GC-10: clip and resample every layer to the 100 m park grid; export NumPy arrays.

    python build_grid.py            # raw/ -> out/grid/

Layers written to out/grid/ (all shaped ROWS x COLS, row 0 = north), in the
folder format read by backend/park_grid.py (load_grid):

    meta.json        bounds [south, west, north, east], cell size, CRS
    elevation.npy    metres, mean of the 30 m Copernicus DEM pixels in the cell
    slope.npy        degrees
    aspect.npy       degrees clockwise from north, direction the slope faces (-1 = flat)
    worldcover.npy   majority ESA WorldCover class of the 10 m pixels in the cell
    fuel.npy         0..1 fuel score, mean over the 10 m pixels (trees 1, shrubs .85, grass .7, crops .4)
    burnable.npy     True for tree, shrub, grass and crop cells (WorldCover 10, 20, 30, 40)
    in_park.npy      True where the cell centre lies inside the national park (OSM relation 5755518)
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from shapely.geometry import shape
from shapely import contains_xy

import grid_def as G
from cog_window import read_window

HERE = Path(__file__).resolve().parent
RAW, OUT = HERE / "raw", HERE / "out" / "grid"

BURNABLE_CLASSES = (10, 20, 30, 40)
FUEL_SCORE = {10: 1.0, 20: 0.85, 30: 0.7, 40: 0.4}
WORLDCOVER_NAMES = {10: "tree cover", 20: "shrubland", 30: "grassland", 40: "cropland", 50: "built-up",
                    60: "bare / sparse", 70: "snow and ice", 80: "water", 90: "wetland", 95: "mangroves", 100: "moss"}


def pixel_cells(shape, transform):
    """Grid row/col of every pixel centre of a raster window (flat arrays, -1 outside)."""
    lon0, sx, lat0, sy = transform
    rows, cols = shape
    lat = lat0 - (np.arange(rows) + 0.5) * sy
    lon = lon0 + (np.arange(cols) + 0.5) * sx
    r = np.floor((G.NORTH - lat) / G.DLAT).astype(int)
    c = np.floor((lon - G.WEST) / G.DLON).astype(int)
    rr = np.repeat(r, cols)
    cc = np.tile(c, rows)
    bad = (rr < 0) | (rr >= G.ROWS) | (cc < 0) | (cc >= G.COLS)
    return np.where(bad, -1, rr * G.COLS + cc)


def mean_resample(windows, nodata=None) -> np.ndarray:
    total = np.zeros(G.ROWS * G.COLS)
    count = np.zeros(G.ROWS * G.COLS)
    for arr, transform in windows:
        idx = pixel_cells(arr.shape, transform)
        vals = arr.ravel().astype(float)
        ok = idx >= 0
        if nodata is not None:
            ok &= vals != nodata
        ok &= np.isfinite(vals)
        total += np.bincount(idx[ok], weights=vals[ok], minlength=total.size)
        count += np.bincount(idx[ok], minlength=count.size)
    if (count == 0).any():
        raise ValueError(f"{int((count == 0).sum())} grid cells got no pixels: the raster does not cover the grid")
    return (total / count).reshape(G.ROWS, G.COLS)


def class_resample(arr, transform):
    """Majority class and mean fuel score per cell from a categorical raster."""
    idx = pixel_cells(arr.shape, transform)
    vals = arr.ravel()
    ok = idx >= 0
    idx, vals = idx[ok], vals[ok]
    classes = np.unique(vals)
    counts = np.zeros((classes.size, G.ROWS * G.COLS))
    for k, cl in enumerate(classes):
        counts[k] = np.bincount(idx[vals == cl], minlength=G.ROWS * G.COLS)
    n = counts.sum(axis=0)
    if (n == 0).any():
        raise ValueError("the land-cover window does not cover the grid")
    majority = classes[counts.argmax(axis=0)].reshape(G.ROWS, G.COLS)
    score = np.array([FUEL_SCORE.get(int(cl), 0.0) for cl in classes])
    fuel = (score[:, None] * counts).sum(axis=0) / n
    return majority.astype(np.uint8), fuel.reshape(G.ROWS, G.COLS)


def slope_aspect(elevation: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    dy = G.DLAT * G.M_PER_DEG_LAT
    dx = G.DLON * G.M_PER_DEG_LON
    dz_drow, dz_dcol = np.gradient(elevation, dy, dx)       # rows go south, cols go east
    dz_dnorth, dz_deast = -dz_drow, dz_dcol
    slope = np.degrees(np.arctan(np.hypot(dz_dnorth, dz_deast)))
    # the slope faces downhill: direction of -gradient, as a compass bearing
    aspect = (np.degrees(np.arctan2(-dz_deast, -dz_dnorth)) + 360.0) % 360.0
    aspect[slope < 1.0] = -1.0
    return slope, aspect


def park_mask(geojson_path: Path) -> np.ndarray:
    gj = json.loads(geojson_path.read_text(encoding="utf-8"))
    geom = shape(gj["features"][0]["geometry"] if "features" in gj else gj["geometry"])
    lat, lon = G.cell_centres()
    return contains_xy(geom, lon, lat)


def build(raw: Path = RAW, out: Path = OUT) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    dem_windows = [read_window(p) for p in sorted(raw.glob("cog_dem_*")) if (p / "meta.json").exists()]
    if not dem_windows:
        raise FileNotFoundError("no DEM in raw/: run download_data.py first")
    elevation = mean_resample(dem_windows, nodata=-32767.0)
    wc, wc_tr = read_window(raw / "cog_worldcover")
    worldcover, fuel = class_resample(wc, wc_tr)
    slope, aspect = slope_aspect(elevation)
    burnable = np.isin(worldcover, BURNABLE_CLASSES)
    in_park = park_mask(raw / "park_boundary_osm.geojson")

    layers = {"elevation": elevation.astype(np.float32), "slope": slope.astype(np.float32),
              "aspect": aspect.astype(np.float32), "worldcover": worldcover, "fuel": fuel.astype(np.float32),
              "burnable": burnable, "in_park": in_park}
    for name, arr in layers.items():
        np.save(out / f"{name}.npy", arr)
    meta = G.meta()
    meta["sources"] = {
        "elevation": "Copernicus GLO-30 DEM (ESA / AWS open data), mean of 30 m pixels",
        "worldcover": "ESA WorldCover 2021 v200, 10 m, majority class",
        "in_park": "OpenStreetMap relation 5755518 (ODbL)",
    }
    (out / "meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")

    summary = {
        "shape": [G.ROWS, G.COLS],
        "elevation_m": [round(float(elevation.min())), round(float(elevation.max()))],
        "park_cells": int(in_park.sum()), "park_ha": int(in_park.sum()),        # 1 cell = 1 ha
        "burnable_cells": int(burnable.sum()), "burnable_in_park": int((burnable & in_park).sum()),
        "landcover_in_park": {WORLDCOVER_NAMES.get(int(k), str(k)): int(v)
                              for k, v in zip(*np.unique(worldcover[in_park], return_counts=True))},
        "max_slope_deg": round(float(slope.max()), 1),
    }
    (out.parent / "grid_summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    return summary


if __name__ == "__main__":
    print(json.dumps(build(), indent=1))
