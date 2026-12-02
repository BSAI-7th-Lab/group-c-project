"""GC-28: time-dependent fire-proximity cost for the ACO routes.

    cost = FireAwareCost(fire_ignite_step, grid, minutes_per_step=5)
    result = aco_route(graph, s, t, edge_cost=cost)

The fire model gives, for every cell, the step at which it catches fire
(-1 = never). A crew that starts along an edge at minute t is charged:

  * the edge's normal travel time, plus
  * 120 min for every 100 m piece of the edge that is burning (or will be
    within the 10-minute safety margin) when the crew gets there: in practice
    the edge is never used, and
  * up to 20 min for pieces closer than 300 m to the fire front at that time,
    falling linearly to 0 at 300 m.

The last 300 m before the unit's own cell are never penalised: the optimiser
puts units next to the fire on purpose, so that final approach cannot be
avoided. The penalty only steers the route; the travel time reported for a
route is always its real time.
"""

from __future__ import annotations

import math

import numpy as np
from scipy import ndimage

from .road_graph import Grid, haversine_m

BURN_PENALTY, NEAR_PENALTY, NEAR_M, SAFETY_MIN = 120.0, 20.0, 300.0, 10.0


class FireAwareCost:
    def __init__(self, ignite_step: np.ndarray, grid: Grid, minutes_per_step: float = 5.0, cell_m: float = 100.0,
                 target_cell: tuple[int, int] | None = None):
        self.ignite = np.asarray(ignite_step)
        self.target_cell = target_cell
        self.cell_m = cell_m
        self.grid = grid
        self.mps = float(minutes_per_step)
        self.steps = int(self.ignite.max()) if (self.ignite >= 0).any() else 0
        fire_min = np.where(self.ignite >= 0, self.ignite * self.mps, np.inf)
        self.fire_minutes = fire_min
        # distance (m) to the fire area at each step, s = 0 .. steps
        self.dist_by_step = []
        for s in range(self.steps + 1):
            burning = (self.ignite >= 0) & (self.ignite <= s)
            self.dist_by_step.append(ndimage.distance_transform_edt(~burning) * cell_m if burning.any()
                                     else np.full(self.ignite.shape, np.inf))
        self._cache = {}
        self._penalty = {}

    def _samples(self, edge):
        """Grid cells every ~100 m along an edge (rows, cols arrays) and whether the fire ever comes near."""
        key = id(edge)
        hit = self._cache.get(key)
        if hit is None:
            rows, cols = _edge_cells(edge, self.grid)
            if self.target_cell is not None and len(rows):  # free final approach to the unit's cell
                tr, tc = self.target_cell
                far = np.hypot(rows - tr, cols - tc) * self.cell_m > NEAR_M
                rows, cols = rows[far], cols[far]
            # an edge that never comes within NEAR_M of the final fire never gets a penalty
            near = bool(len(rows)) and bool((self.dist_by_step[-1][rows, cols] < NEAR_M).any())
            hit = self._cache[key] = (rows, cols, near)
        return hit

    def distance_at(self, row: int, col: int, t_minutes: float) -> float:
        s = min(int(t_minutes // self.mps), self.steps)
        return float(self.dist_by_step[s][row, col])

    def __call__(self, u, edge, t_minutes: float) -> float:
        rows, cols, near = self._samples(edge)
        if not near:
            return edge.minutes
        # the fire map changes once per model step, so the penalty is cached per edge and step
        key = (id(edge), int(t_minutes // self.mps))
        hit = self._penalty.get(key)
        if hit is None:
            hit = self._penalty[key] = self._edge_penalty(edge, rows, cols, key[1] * self.mps)
        return edge.minutes + hit

    def _edge_penalty(self, edge, rows, cols, t_minutes: float) -> float:
        n = len(rows)
        t = t_minutes + edge.minutes * np.arange(n) / max(n - 1, 1)
        burning = self.fire_minutes[rows, cols] <= t + SAFETY_MIN
        steps = np.minimum((t // self.mps).astype(int), self.steps)
        d = np.array([self.dist_by_step[s][r, c] for s, r, c in zip(steps, rows, cols)])
        close = ~burning & (d < NEAR_M)
        return float(BURN_PENALTY * burning.sum() + (NEAR_PENALTY * (1 - d[close] / NEAR_M)).sum())

    def min_distance(self, graph, path: list[int]) -> float:
        """Closest the crew gets to the fire along a route (metres), at the times it passes."""
        t, best = 0.0, math.inf
        for u, v in zip(path, path[1:]):
            e = graph.edge(u, v)
            rows, cols, _ = self._samples(e)
            n = len(rows)
            for k in range(n):
                tk = t + e.minutes * k / max(n - 1, 1)
                if self.fire_minutes[rows[k], cols[k]] <= tk:
                    return 0.0
                best = min(best, self.distance_at(rows[k], cols[k], tk))
            t += e.minutes
        return best


_EDGE_CELLS: dict = {}


def _edge_cells(edge, grid: Grid):
    """Cells every ~100 m along an edge; the same for every fire, so computed once per edge."""
    key = (id(edge), id(grid))
    hit = _EDGE_CELLS.get(key)
    if hit is None:
        pts = []
        for (la, oa), (lb, ob) in zip(edge.coords, edge.coords[1:]):
            n = max(int(haversine_m(la, oa, lb, ob) // 100), 1)
            pts += [(la + (lb - la) * k / n, oa + (ob - oa) * k / n) for k in range(n)]
        pts.append(edge.coords[-1])
        cells = np.array([grid.cell_of(la, lo) for la, lo in pts])
        hit = _EDGE_CELLS[key] = (cells[:, 0], cells[:, 1])
    return hit
