"""GC-18: road and trail graph with travel-time and slope edge costs.

    from routing.road_graph import RoadGraph
    g = RoadGraph.from_files(osm_json, grid_folder, stations_json)
    path, minutes = g.dijkstra(g.station_node["S1"], g.nearest_node(lat, lon))

Built from the OpenStreetMap download (Khubaib, GC-9): every highway way
becomes a chain of edges between consecutive OSM nodes; chains of nodes with
only two neighbours are then merged, so the graph keeps only junctions and
dead ends (each merged edge keeps its full geometry and summed cost).

Edge cost (minutes), direction dependent:
  * roads and jeep tracks: length / class speed * (1 + 2 * |grade|)
  * footpaths and trails: length / Tobler hiking speed, 6 * exp(-3.5 |grade + 0.05|) km/h
Grade comes from the 100 m DEM grid (elevation.npy) at both ends of each piece.

Fire stations are snapped to their nearest graph node. Dijkstra (heap based,
written here) is the reference that the ACO routes are compared with (GC-27).
"""

from __future__ import annotations

from dataclasses import dataclass, field
import heapq
import json
import math
from pathlib import Path

import numpy as np

SPEED_KMH = {
    "motorway": 80, "motorway_link": 50, "trunk": 60, "trunk_link": 40, "primary": 50, "primary_link": 35,
    "secondary": 40, "secondary_link": 30, "tertiary": 35, "tertiary_link": 25, "unclassified": 25,
    "residential": 25, "living_street": 15, "service": 15, "road": 20, "track": 12,
    "path": None, "footway": None, "bridleway": None, "steps": None, "pedestrian": None, "cycleway": None,
}
M_PER_DEG_LAT = 110_950.0


def tobler_kmh(grade: float) -> float:
    return 6.0 * math.exp(-3.5 * abs(grade + 0.05))


def haversine_m(lat1, lon1, lat2, lon2) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6_371_000 * math.asin(math.sqrt(a))


@dataclass
class Grid:
    """Just enough of the 100 m grid to look up elevation and convert cells <-> lat/lon."""
    south: float
    west: float
    north: float
    east: float
    elevation: np.ndarray

    @classmethod
    def load(cls, folder: Path) -> "Grid":
        meta = json.loads((Path(folder) / "meta.json").read_text(encoding="utf-8"))
        s, w, n, e = meta["bounds"]
        return cls(s, w, n, e, np.load(Path(folder) / "elevation.npy").astype(float))

    @property
    def shape(self):
        return self.elevation.shape

    def cell_of(self, lat: float, lon: float) -> tuple[int, int]:
        rows, cols = self.shape
        r = int((self.north - lat) / (self.north - self.south) * rows)
        c = int((lon - self.west) / (self.east - self.west) * cols)
        return min(max(r, 0), rows - 1), min(max(c, 0), cols - 1)

    def latlon_of(self, row: int, col: int) -> tuple[float, float]:
        rows, cols = self.shape
        return (self.north - (row + 0.5) * (self.north - self.south) / rows,
                self.west + (col + 0.5) * (self.east - self.west) / cols)

    def elev(self, lat: float, lon: float) -> float:
        return float(self.elevation[self.cell_of(lat, lon)])


@dataclass
class Edge:
    to: int
    minutes: float
    length_m: float
    coords: list                      # [(lat, lon), ...] from this node to `to`
    foot: bool


@dataclass
class RoadGraph:
    pos: dict = field(default_factory=dict)          # node -> (lat, lon)
    adj: dict = field(default_factory=dict)          # node -> list[Edge]
    station_node: dict = field(default_factory=dict) # station id -> node
    stations: list = field(default_factory=list)
    grid: Grid | None = None

    # ------------------------------------------------------------ build
    @classmethod
    def from_files(cls, osm_json: Path, grid_folder: Path, stations_json: Path | None = None) -> "RoadGraph":
        els = json.loads(Path(osm_json).read_text(encoding="utf-8"))["elements"]
        grid = Grid.load(grid_folder)
        g = cls(grid=grid)
        raw_adj: dict[int, list] = {}
        ids: dict[tuple[float, float], int] = {}

        def node_id(p):
            # the Overpass answer ("out tags geom") has coordinates, not node ids: ways that share a
            # node share its exact coordinates, so the rounded coordinates identify the node
            key = (round(p["lat"], 7), round(p["lon"], 7))
            return ids.setdefault(key, len(ids))

        for e in els:
            hw = e.get("tags", {}).get("highway")
            if e["type"] != "way" or hw not in SPEED_KMH or len(e.get("geometry") or []) < 2:
                continue
            geom = [p for p in e["geometry"] if p]
            nodes = [node_id(p) for p in geom]
            for (a, pa), (b, pb) in zip(zip(nodes, geom), zip(nodes[1:], geom[1:])):
                if a == b:
                    continue
                g.pos[a] = (pa["lat"], pa["lon"])
                g.pos[b] = (pb["lat"], pb["lon"])
                for u, v in ((a, b), (b, a)):
                    raw_adj.setdefault(u, []).append((v, hw))
        g._build_edges(raw_adj)
        g._contract()
        g._keep_largest_component()
        if stations_json is not None:
            g.stations = json.loads(Path(stations_json).read_text(encoding="utf-8"))
            for s in g.stations:
                g.station_node[s["id"]] = g.nearest_node(s["lat"], s["lon"])
        return g

    def _piece_cost(self, a, b, hw) -> tuple[float, float, bool]:
        (la, oa), (lb, ob) = self.pos[a], self.pos[b]
        length = haversine_m(la, oa, lb, ob)
        grade = 0.0 if length < 1 else (self.grid.elev(lb, ob) - self.grid.elev(la, oa)) / max(length, 1.0)
        grade = max(-1.0, min(1.0, grade))
        speed = SPEED_KMH[hw]
        if speed is None:
            return length / 1000 / tobler_kmh(grade) * 60, length, True
        return length / 1000 / speed * 60 * (1 + 2 * abs(grade)), length, False

    def _build_edges(self, raw_adj) -> None:
        for u, nbrs in raw_adj.items():
            best = {}
            for v, hw in nbrs:
                minutes, length, foot = self._piece_cost(u, v, hw)
                if v not in best or minutes < best[v].minutes:
                    best[v] = Edge(v, minutes, length, [self.pos[u], self.pos[v]], foot)
            self.adj[u] = list(best.values())

    def _contract(self) -> None:
        """Merge chains of degree-2 nodes into single edges (keeping geometry and cost)."""
        def neighbours(n):
            return {e.to for e in self.adj.get(n, [])}

        keep = {n for n in self.adj if len(neighbours(n)) != 2}
        if not keep:                                    # a single loop: keep one node
            keep = {next(iter(self.adj))}
        new_adj = {}
        for u in keep:
            out = {}
            for first in self.adj[u]:
                prev, cur = u, first.to
                minutes, length, coords, foot = first.minutes, first.length_m, list(first.coords), first.foot
                seen = {u}
                while cur not in keep and cur not in seen:
                    seen.add(cur)
                    nxt = [e for e in self.adj[cur] if e.to != prev]
                    if not nxt:
                        break
                    e = nxt[0]
                    minutes += e.minutes
                    length += e.length_m
                    coords += e.coords[1:]
                    foot = foot and e.foot
                    prev, cur = cur, e.to
                if cur not in keep or cur == u:
                    continue
                if cur not in out or minutes < out[cur].minutes:
                    out[cur] = Edge(cur, minutes, length, coords, foot)
            new_adj[u] = list(out.values())
        self.adj = new_adj
        self.pos = {n: self.pos[n] for n in self.adj}

    def _keep_largest_component(self) -> None:
        seen, best = set(), set()
        for start in self.adj:
            if start in seen:
                continue
            comp, stack = set(), [start]
            while stack:
                n = stack.pop()
                if n in comp:
                    continue
                comp.add(n)
                stack.extend(e.to for e in self.adj[n] if e.to not in comp)
            seen |= comp
            if len(comp) > len(best):
                best = comp
        self.adj = {n: [e for e in self.adj[n] if e.to in best] for n in best}
        self.pos = {n: self.pos[n] for n in best}

    # ------------------------------------------------------------ queries
    def nearest_node(self, lat: float, lon: float) -> int:
        if not hasattr(self, "_node_ids"):
            self._node_ids = np.array(list(self.pos))
            xy = np.array([self.pos[n] for n in self._node_ids])
            self._node_xy = np.column_stack([xy[:, 0] * M_PER_DEG_LAT, xy[:, 1] * M_PER_DEG_LAT * math.cos(math.radians(33.76))])
        p = np.array([lat * M_PER_DEG_LAT, lon * M_PER_DEG_LAT * math.cos(math.radians(33.76))])
        return int(self._node_ids[int(np.argmin(((self._node_xy - p) ** 2).sum(axis=1)))])

    def edge(self, u: int, v: int) -> Edge:
        for e in self.adj[u]:
            if e.to == v:
                return e
        raise KeyError((u, v))

    def path_cost(self, path: list[int]) -> float:
        return sum(self.edge(u, v).minutes for u, v in zip(path, path[1:]))

    def path_coords(self, path: list[int]) -> list[tuple[float, float]]:
        if len(path) == 1:
            return [self.pos[path[0]]]
        coords = []
        for u, v in zip(path, path[1:]):
            c = self.edge(u, v).coords
            coords += c if not coords else c[1:]
        return coords

    def dijkstra(self, source: int, target: int | None = None):
        """Shortest travel time. With a target: (path, minutes); without: (dist, parent) dicts."""
        dist, parent = {source: 0.0}, {source: None}
        heap, done = [(0.0, source)], set()
        while heap:
            d, u = heapq.heappop(heap)
            if u in done:
                continue
            done.add(u)
            if u == target:
                break
            for e in self.adj[u]:
                nd = d + e.minutes
                if nd < dist.get(e.to, math.inf):
                    dist[e.to], parent[e.to] = nd, u
                    heapq.heappush(heap, (nd, e.to))
        if target is None:
            return dist, parent
        if target not in dist:
            return None, math.inf
        path, n = [], target
        while n is not None:
            path.append(n)
            n = parent[n]
        return path[::-1], dist[target]

    def summary(self) -> dict:
        n_edges = sum(len(v) for v in self.adj.values())
        km = sum(e.length_m for v in self.adj.values() for e in v) / 2000
        foot_km = sum(e.length_m for v in self.adj.values() for e in v if e.foot) / 2000
        return {"nodes": len(self.adj), "directed_edges": n_edges, "network_km": round(km, 1),
                "trail_km": round(foot_km, 1), "stations": len(self.stations)}
