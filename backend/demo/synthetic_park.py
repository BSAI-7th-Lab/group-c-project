"""A synthetic grid over the Margalla Hills bounding box, for the demo dashboard.

The shape, roads, risk values and fire stations are made up. They only give
the dashboard something realistic-looking to draw until the real layers exist
(GIS grid GC-10, travel time GC-11, risk map GC-21). Station names are
"Station A/B/C (demo)" on purpose, so nobody mistakes them for real ones.

Grid convention (same as the optimizer): row 0 is the northern edge, row
increases southward, column increases eastward.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import heapq
import math

import numpy as np
from scipy import ndimage

# Approximate bounding box of Margalla Hills National Park and the city edge below it.
SOUTH, WEST, NORTH, EAST = 33.715, 72.93, 33.805, 73.23
METRES_PER_DEG_LAT = 111_320.0

ROAD_MIN, URBAN_MIN, FOREST_MIN, OUTSIDE_MIN = 0.8, 0.4, 5.0, 8.0   # minutes per cell crossed


@dataclass
class Station:
    id: str
    name: str
    row: int
    col: int


@dataclass
class DemoPark:
    rows: int
    cols: int
    cell_m: float
    bounds: tuple[float, float, float, float]      # south, west, north, east
    burnable: np.ndarray
    risk: np.ndarray                               # 0..1 on burnable cells, NaN elsewhere
    travel_minutes: np.ndarray                     # from the nearest station
    stations: list[Station]
    roads: np.ndarray
    _parent: np.ndarray = field(repr=False)        # flat index of the previous cell on the fastest path
    _source: np.ndarray = field(repr=False)        # index into stations of the nearest station

    def route(self, row: int, col: int) -> dict:
        """Fastest path from the nearest station to (row, col) on the travel-cost grid.

        Placeholder for the ACO route (GC-27): same output shape.
        """
        idx = row * self.cols + col
        path = []
        while idx >= 0:
            path.append([int(idx // self.cols), int(idx % self.cols)])
            idx = int(self._parent.flat[idx])
        path.reverse()
        station = self.stations[int(self._source[row, col])]
        return {"station": station.id, "path": path, "minutes": round(float(self.travel_minutes[row, col]), 1)}


def _grid_shape(cell_m: float) -> tuple[int, int]:
    mid_lat = math.radians((SOUTH + NORTH) / 2)
    rows = round((NORTH - SOUTH) * METRES_PER_DEG_LAT / cell_m)
    cols = round((EAST - WEST) * METRES_PER_DEG_LAT * math.cos(mid_lat) / cell_m)
    return rows, cols


def _draw_line(mask: np.ndarray, points: list[tuple[float, float]]) -> None:
    """Rasterise a polyline given in (row, col) fractions of the grid."""
    rows, cols = mask.shape
    for (r0, c0), (r1, c1) in zip(points, points[1:]):
        n = int(max(abs(r1 - r0) * rows, abs(c1 - c0) * cols) * 2) + 1
        for t in np.linspace(0.0, 1.0, n):
            r = int(round((r0 + (r1 - r0) * t) * (rows - 1)))
            c = int(round((c0 + (c1 - c0) * t) * (cols - 1)))
            mask[r, c] = True


def _dijkstra(cost: np.ndarray, sources: list[tuple[int, int]]):
    rows, cols = cost.shape
    dist = np.full(cost.shape, np.inf)
    parent = np.full(cost.shape, -1, dtype=np.int64)
    source = np.full(cost.shape, -1, dtype=np.int64)
    heap = []
    for k, (r, c) in enumerate(sources):
        dist[r, c] = 0.0
        source[r, c] = k
        heapq.heappush(heap, (0.0, r, c))
    steps = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]
    while heap:
        d, r, c = heapq.heappop(heap)
        if d > dist[r, c]:
            continue
        for dr, dc in steps:
            nr, nc = r + dr, c + dc
            if 0 <= nr < rows and 0 <= nc < cols:
                nd = d + 0.5 * (cost[r, c] + cost[nr, nc]) * math.hypot(dr, dc)
                if nd < dist[nr, nc]:
                    dist[nr, nc] = nd
                    parent[nr, nc] = r * cols + c
                    source[nr, nc] = source[r, c]
                    heapq.heappush(heap, (nd, nr, nc))
    return dist, parent, source


def build_park(cell_m: float = 200.0, seed: int = 7) -> DemoPark:
    rows, cols = _grid_shape(cell_m)
    rng = np.random.default_rng(seed)
    rr, cc = np.mgrid[0:rows, 0:cols]
    x = cc / (cols - 1)                                     # 0 = west, 1 = east

    # Park: a ridge band running west-east, wider in the middle, tapering at both ends.
    centre = rows * (0.42 + 0.06 * np.sin(2 * math.pi * 1.2 * x))
    half = rows * (0.30 + 0.05 * np.cos(3.0 * x)) * np.clip(np.minimum(x, 1 - x) / 0.06, 0.15, 1.0)
    park = np.abs(rr - centre) <= half
    south_of_park = rr > centre + half                      # the city side
    rocks = ndimage.gaussian_filter(rng.random((rows, cols)), 2.0) > 0.565
    burnable = park & ~rocks

    # Roads: city grid below the park, one road climbing through the park, a ridge track.
    roads = np.zeros((rows, cols), dtype=bool)
    _draw_line(roads, [(0.93, 0.0), (0.93, 1.0)])                            # main road along the city edge
    _draw_line(roads, [(0.93, 0.50), (0.70, 0.52), (0.45, 0.58), (0.25, 0.66)])  # road up into the hills
    _draw_line(roads, [(0.40, 0.15), (0.38, 0.35), (0.45, 0.58), (0.42, 0.85)])  # ridge track
    burnable &= ~roads

    cost = np.where(roads, ROAD_MIN, np.where(south_of_park, URBAN_MIN, np.where(park, FOREST_MIN, OUTSIDE_MIN)))
    cost = cost * (1.0 + 0.4 * (park & ~roads) * (1.0 - rr / rows))   # steeper, slower further north

    stations = []
    for k, frac in enumerate((0.2, 0.5, 0.8)):
        col = int(frac * (cols - 1))
        row = int(min(rows - 1, np.ceil(centre[0, col] + half[0, col]) + 1))
        stations.append(Station(id=f"S{k + 1}", name=f"Station {'ABC'[k]} (demo)", row=row, col=col))
    travel, parent, source = _dijkstra(cost, [(s.row, s.col) for s in stations])

    # Risk: smooth random field, higher near the southern edge (people) and near roads.
    noise = ndimage.gaussian_filter(rng.random((rows, cols)), 4.0)
    noise = (noise - noise.min()) / (np.ptp(noise) + 1e-12)
    edge = np.clip(1.0 - np.abs(rr - (centre + half)) / (2 * half + 1e-9), 0.0, 1.0)
    near_road = np.exp(-ndimage.distance_transform_edt(~roads) / 6.0)
    raw = 0.5 * noise + 0.3 * edge + 0.2 * near_road
    risk = np.full((rows, cols), np.nan)
    vals = raw[burnable]
    risk[burnable] = (vals - vals.min()) / (np.ptp(vals) + 1e-12)

    return DemoPark(rows, cols, cell_m, (SOUTH, WEST, NORTH, EAST), burnable, risk, travel,
                    stations, roads, parent, source)


def ignition_points(park: DemoPark, n: int = 5, min_sep: int = 15) -> list[tuple[int, int]]:
    """The n highest-risk cells at least min_sep cells apart (as GC-31 will do on the real map)."""
    order = np.argsort(np.nan_to_num(park.risk, nan=-1.0), axis=None)[::-1]
    picks: list[tuple[int, int]] = []
    for idx in order:
        r, c = divmod(int(idx), park.cols)
        if not park.burnable[r, c]:
            break
        if all(math.hypot(r - pr, c - pc) >= min_sep for pr, pc in picks):
            picks.append((r, c))
            if len(picks) == n:
                break
    return picks
