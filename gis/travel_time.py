"""GC-11 (part 1): crew travel-time map from the nearest fire station.

    python travel_time.py         # needs out/grid/ (build_grid.py) and raw/osm_overpass.json

Every cell gets the shortest time (minutes) for a crew to get there from the
nearest fire station: by vehicle along OSM roads and jeep tracks, then on foot
along trails or straight through the forest. Walking speed follows Tobler's
hiking function (6 km/h * exp(-3.5 |slope + 0.05|), x0.6 off-trail), so
climbing the steep southern face of the Margalla ridge is slow. Water cells
cannot be crossed.

Writes out/grid/travel_time.npy (minutes, inf = unreachable),
out/grid/nearest_station.npy (index into stations.json, -1 = unreachable),
out/grid/road_speed_kmh.npy, out/grid/trail.npy and out/stations.json.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import dijkstra

import grid_def as G
import osm

HERE = Path(__file__).resolve().parent
RAW, GRID = HERE / "raw", HERE / "out" / "grid"

WATER = 80
OFF_TRAIL_FACTOR = 0.6
URBAN_WALK_KMH = 4.0
NEIGHBOURS = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]


def tobler_kmh(grade: np.ndarray) -> np.ndarray:
    return 6.0 * np.exp(-3.5 * np.abs(grade + 0.05))


def build_graph(elevation, worldcover, road_speed, trail):
    """Directed 8-neighbour graph; edge weight = minutes to go from cell i to cell j."""
    rows, cols = elevation.shape
    idx = np.arange(rows * cols).reshape(rows, cols)
    src, dst, w = [], [], []
    for dr, dc in NEIGHBOURS:
        r0, r1 = max(0, -dr), rows - max(0, dr)
        c0, c1 = max(0, -dc), cols - max(0, dc)
        a = (slice(r0, r1), slice(c0, c1))
        b = (slice(r0 + dr, r1 + dr), slice(c0 + dc, c1 + dc))
        dist_m = math.hypot(dr * G.DLAT * G.M_PER_DEG_LAT, dc * G.DLON * G.M_PER_DEG_LON)
        grade = (elevation[b] - elevation[a]) / dist_m
        walk = tobler_kmh(grade)
        walk = np.where(trail[a] & trail[b], walk, walk * OFF_TRAIL_FACTOR)
        urban = (worldcover[a] == 50) & (worldcover[b] == 50)
        walk = np.where(urban, np.maximum(walk, URBAN_WALK_KMH), walk)
        # by vehicle only when both cells are on a road: half the distance at each cell's road speed
        drive_ok = (road_speed[a] > 0) & (road_speed[b] > 0) & ~trail[a] & ~trail[b]
        with np.errstate(divide="ignore"):
            drive_min = (dist_m / 2 / 1000) * (60 / road_speed[a] + 60 / road_speed[b])
        walk_min = dist_m / 1000 / walk * 60
        minutes = np.where(drive_ok, np.minimum(drive_min, walk_min), walk_min)
        blocked = (worldcover[a] == WATER) | (worldcover[b] == WATER)
        keep = ~blocked
        src.append(idx[a][keep])
        dst.append(idx[b][keep])
        w.append(minutes[keep])
    src, dst, w = np.concatenate(src), np.concatenate(dst), np.concatenate(w)
    return coo_matrix((w, (src, dst)), shape=(rows * cols, rows * cols)).tocsr()


def station_cells(stations, road_speed):
    """Snap each station to the nearest road cell (within 500 m), else its own cell."""
    road_r, road_c = np.nonzero(road_speed > 0)
    out = []
    for s in stations:
        r, c = G.cell_of(s["lat"], s["lon"])
        r, c = int(r), int(c)
        if r < 0:
            continue
        if road_r.size:
            d = np.hypot(road_r - r, road_c - c)
            k = int(d.argmin())
            if d[k] <= 5:
                r, c = int(road_r[k]), int(road_c[k])
        out.append({**s, "row": r, "col": c})
    return out


def build(raw: Path = RAW, grid: Path = GRID) -> dict:
    elevation = np.load(grid / "elevation.npy").astype(float)
    worldcover = np.load(grid / "worldcover.npy")
    data = osm.load(raw)
    road_speed, trail = osm.rasterize_roads(data["roads"])
    stations = station_cells(data["stations"], road_speed)
    if not stations:
        raise RuntimeError("no fire or rescue station inside the grid in the OSM data")
    for k, s in enumerate(stations):
        s["id"] = f"S{k + 1}"
    graph = build_graph(elevation, worldcover, road_speed, trail)
    sources = [s["row"] * G.COLS + s["col"] for s in stations]
    dist, pred, src = dijkstra(graph, directed=True, indices=sources, return_predecessors=True, min_only=True)
    travel = dist.reshape(G.ROWS, G.COLS)
    nearest = np.full(G.ROWS * G.COLS, -1)
    reach = np.isfinite(dist)
    lookup = {cell: k for k, cell in enumerate(sources)}
    nearest[reach] = [lookup[int(s)] for s in src[reach]]
    np.save(grid / "travel_time.npy", travel.astype(np.float32))
    np.save(grid / "nearest_station.npy", nearest.reshape(G.ROWS, G.COLS).astype(np.int16))
    np.save(grid / "travel_pred.npy", pred.reshape(G.ROWS, G.COLS).astype(np.int32))   # flat index of the previous cell
    np.save(grid / "road_speed_kmh.npy", road_speed.astype(np.float32))
    np.save(grid / "trail.npy", trail)
    keep = ("id", "name", "kind", "osm_id", "lat", "lon", "row", "col")
    (grid.parent / "stations.json").write_text(json.dumps([{k: s[k] for k in keep} for s in stations], indent=1),
                                               encoding="utf-8")
    park = np.load(grid / "in_park.npy")
    burn = np.load(grid / "burnable.npy")
    t = travel[park & burn]
    return {"stations": len(stations), "road_cells": int((road_speed > 0).sum()), "trail_cells": int(trail.sum()),
            "park_burnable_reachable": float(np.isfinite(t).mean()),
            "park_minutes_median": round(float(np.median(t[np.isfinite(t)])), 1),
            "park_minutes_p90": round(float(np.percentile(t[np.isfinite(t)], 90)), 1)}


if __name__ == "__main__":
    print(json.dumps(build(), indent=1))
