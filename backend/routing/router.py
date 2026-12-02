"""Crew routes for the dashboard and the experiments (GC-27, GC-28).

    router = Router.load(osm_json, grid_folder, stations_json)
    route = router.route(row, col)                       # ACO, static cost
    route = router.route(row, col, fire=ignite_step)     # ACO avoiding the fire (GC-28)

The returned dict extends the shape the dashboard already draws
(station, path, minutes) with the road geometry and the comparison:

    {"station": "S2", "station_name": "...", "method": "aco",
     "minutes": 23.4,                   # ACO route time incl. the walk from the road to the cell
     "dijkstra_minutes": 23.1, "gap_pct": 1.3,
     "coords": [[lat, lon], ...],       # along the roads/trails, then the walk to the cell centre
     "path": [[row, col], ...],         # the same route as grid cells
     "walk_m": 180,
     "fire_aware": true,                # planned with the fire cost (GC-28)
     "fire_detour": true,               # the static route came within 300 m of the fire, this one keeps further away
     "min_fire_distance_m": 240}        # closest approach to the fire on the way (last 300 m excluded)

With a fire, the static ACO route is checked first; only if it passes within 300 m of
the fire is the route planned again with the fire cost (GC-28). The detour is kept if it
keeps further from the fire and costs at most 1.5 x the static route time + 10 min;
otherwise the static route is used (fire_detour false).
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

from .aco import aco_route
from .fire_aware import NEAR_M, FireAwareCost
from .road_graph import RoadGraph, haversine_m, tobler_kmh

OFF_TRAIL_FACTOR = 0.6
MAX_DETOUR, DETOUR_SLACK_MIN = 1.5, 10.0     # a fire detour may cost at most 1.5 x the route + 10 min


def _finite(x, digits: int = 1):
    """Round a number for JSON; inf / nan become None (browsers reject Infinity in JSON)."""
    if x is None or not math.isfinite(x):
        return None
    return round(float(x), digits) if digits else int(round(float(x)))


class Router:
    def __init__(self, graph: RoadGraph, aco_kwargs: dict | None = None):
        self.g = graph
        self.aco_kwargs = {"n_ants": 20, "iterations": 100, "alpha": 1.0, "beta": 2.0, "rho": 0.1,
                           **(aco_kwargs or {})}
        self._trees = {sid: graph.dijkstra(node) for sid, node in graph.station_node.items()}
        self._cache = {}
        self._static = {}
        self.last_path: list[int] = []          # graph nodes of the last route (for analysis scripts)

    @classmethod
    def load(cls, osm_json, grid_folder, stations_json, **kw) -> "Router":
        return cls(RoadGraph.from_files(Path(osm_json), Path(grid_folder), Path(stations_json)), **kw)

    def _static_aco(self, source: int, target: int, seed: int):
        """ACO route on the static cost, shared by every run that sends a unit to the same place."""
        key = (source, target, seed)
        if key not in self._static:
            self._static[key] = aco_route(self.g, source, target, seed=seed, **self.aco_kwargs)
        return self._static[key]

    def _walk_leg(self, node: int, row: int, col: int):
        lat0, lon0 = self.g.pos[node]
        lat1, lon1 = self.g.grid.latlon_of(row, col)
        d = haversine_m(lat0, lon0, lat1, lon1)
        grade = (self.g.grid.elev(lat1, lon1) - self.g.grid.elev(lat0, lon0)) / max(d, 1.0)
        minutes = d / 1000 / (tobler_kmh(max(-1, min(1, grade))) * OFF_TRAIL_FACTOR) * 60
        return d, minutes, [(lat0, lon0), (lat1, lon1)]

    def route(self, row: int, col: int, fire: np.ndarray | None = None, minutes_per_step: float = 5.0,
              method: str = "aco", seed: int = 0) -> dict:
        key = (row, col, method, None if fire is None else hash(np.asarray(fire).tobytes()))
        if key in self._cache:
            out, self.last_path = self._cache[key]
            return dict(out)
        lat, lon = self.g.grid.latlon_of(row, col)
        target = self.g.nearest_node(lat, lon)
        walk_m, walk_min, walk_coords = self._walk_leg(target, row, col)
        # the station that can get there first (Dijkstra trees from every station)
        sid = min(self._trees, key=lambda s: self._trees[s][0].get(target, math.inf))
        source = self.g.station_node[sid]
        dist, parent = self._trees[sid]
        dij_path, n = [], target
        while n is not None:
            dij_path.append(n)
            n = parent.get(n)
        dij_path.reverse()
        dij_min = dist.get(target, math.inf)

        fire_cost, detoured = None, False
        if method == "aco":
            static = self._static_aco(source, target, seed)
            path, convergence = (static.path or dij_path), static.convergence
            if fire is not None:
                # GC-28: if the static route passes within 300 m of this run's fire (or through it), plan
                # again with the fire cost and keep the detour if it really keeps further from the fire and
                # costs at most MAX_DETOUR x the static time + DETOUR_SLACK_MIN minutes
                fire_cost = FireAwareCost(fire, self.g.grid, minutes_per_step, target_cell=(row, col))
                static_dist = fire_cost.min_distance(self.g, path)
                if static_dist < NEAR_M:
                    aware = aco_route(self.g, source, target, edge_cost=fire_cost, seed=seed, **self.aco_kwargs)
                    static_min = self.g.path_cost(path) if len(path) > 1 else 0.0
                    if (aware.path and self.g.path_cost(aware.path) <= MAX_DETOUR * static_min + DETOUR_SLACK_MIN
                            and fire_cost.min_distance(self.g, aware.path) > static_dist):
                        path, convergence, detoured = aware.path, aware.convergence, True
        else:
            path, convergence = dij_path, None
        real = self.g.path_cost(path) if len(path) > 1 else 0.0
        coords = self.g.path_coords(path) + walk_coords[1:]
        cells = []
        for la, lo in coords:
            rc = list(self.g.grid.cell_of(la, lo))
            if not cells or cells[-1] != rc:
                cells.append(rc)
        if cells[-1] != [row, col]:
            cells.append([row, col])
        station = next((s for s in self.g.stations if s["id"] == sid), {"name": sid})
        out = {
            "station": sid, "station_name": station.get("name", sid), "method": method,
            "minutes": round(real + walk_min, 1),
            "dijkstra_minutes": round(dij_min + walk_min, 1),
            "gap_pct": round(100 * (real - dij_min) / dij_min, 2) if dij_min > 0 else 0.0,
            "coords": [[round(a, 6), round(b, 6)] for a, b in coords],
            "path": cells, "walk_m": round(walk_m),
            "fire_aware": fire_cost is not None,
            "fire_detour": detoured,
            "min_fire_distance_m": None if fire_cost is None else _finite(fire_cost.min_distance(self.g, path), 0),
        }
        if convergence is not None:
            out["aco_convergence"] = [_finite(c, 2) for c in convergence]
        self._cache[key] = (out, path)
        self.last_path = path
        return dict(out)


def routes_geojson(routes: list[dict]) -> dict:
    """GeoJSON FeatureCollection of routes (lon, lat order as GeoJSON requires)."""
    feats = []
    for r in routes:
        props = {k: v for k, v in r.items() if k not in ("coords", "path", "aco_convergence")}
        feats.append({"type": "Feature", "properties": props,
                      "geometry": {"type": "LineString", "coordinates": [[lo, la] for la, lo in r["coords"]]}})
    return {"type": "FeatureCollection", "features": feats}


def save_geojson(routes: list[dict], path: Path) -> None:
    Path(path).write_text(json.dumps(routes_geojson(routes)), encoding="utf-8")


def demo_router(grid_dir) -> Router:
    """Factory for `python -m demo.build_demo --router routing.router:demo_router` (GC-46).

    Looks for the OSM download and stations next to the grid folder:
    <grid_dir>/../osm_overpass.json and <grid_dir>/../stations.json.
    """
    grid_dir = Path(grid_dir)
    return Router.load(grid_dir.parent / "osm_overpass.json", grid_dir, grid_dir.parent / "stations.json")
