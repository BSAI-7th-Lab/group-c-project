"""Cellular-automaton fire-spread model (Jira GC-13, GC-14).

Alexandridis et al. (2008):

    P_burn = p_h * (1 + p_veg) * (1 + p_den) * p_w * p_s
    p_w    = exp(c1 * V) * exp(c2 * V * (cos(theta) - 1))
    p_s    = exp(a * theta_s)

p_h      chance that a burning cell ignites a neighbour on flat ground, no wind
p_veg    vegetation-type correction of the neighbour (0 = default)
p_den    vegetation-density correction of the neighbour (0 = default)
V        wind speed in m/s
theta    angle between the wind direction and the direction of spread
theta_s  slope angle in degrees from the burning cell to the neighbour,
         atan((E_neighbour - E_burning) / distance); positive means uphill

Cell states: NON_BURNABLE, FUEL (not burned yet), BURNING, BURNED (burned out)
and SUPPRESSED (protected by a unit). Each step, every burning cell tries once
to ignite each of its 8 neighbours, then burns out (as in the paper). A FUEL
cell becomes SUPPRESSED at its suppression step (suppress_from, see
optimizer/response.py) and can no longer ignite. Cells that are already
burning when a unit arrives burn out as usual.

Fire moves at most one cell per step, so after `steps` steps nothing further
than `steps` cells from the ignition point can burn. The model therefore only
simulates that window around the ignition point (GC-14). This gives the same
fire as the whole grid, just faster.

Call signature (shared with the optimizer and the API):

    simulate(scenario, suppress_from, seed)              -> bool mask of burned cells
    simulate(scenario, suppress_from, seed, record=True) -> int grid: step at which
                                                            each cell caught fire, -1 if never

Scenario keys
    burnable        bool grid (required)
    ignition        (row, col)
    steps           number of time steps
    wind_dir_deg    direction the wind blows TOWARD (0 = north, 90 = east)
    wind_speed_kmh  wind speed (default 0)
    wind_change     optional, see optimizer.response.wind_direction_at
    elevation       optional grid in metres (flat ground if missing)
    cell_m          cell size in metres (default 100)
    p_veg, p_den    optional, a number or a grid (default 0)
    params          optional dict overriding PUBLISHED (p_h, a, c1, c2)
"""

from __future__ import annotations

import math

import numpy as np

from optimizer.response import wind_direction_at, wind_vector

# Values published by Alexandridis et al. (2008) for wind speed in m/s.
PUBLISHED = {"p_h": 0.58, "a": 0.078, "c1": 0.045, "c2": 0.131}

NON_BURNABLE, FUEL, BURNING, BURNED, SUPPRESSED = 0, 1, 2, 3, 4
NOT_BURNED = -1
NEIGHBOURS = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]


def _shift(a: np.ndarray, dr: int, dc: int) -> np.ndarray:
    """out[r, c] = a[r - dr, c - dc]; zero where that cell is outside the grid."""
    out = np.zeros_like(a)
    rows, cols = a.shape
    out[max(dr, 0):rows + min(dr, 0), max(dc, 0):cols + min(dc, 0)] = \
        a[max(-dr, 0):rows - max(dr, 0), max(-dc, 0):cols - max(dc, 0)]
    return out


def _window(shape: tuple[int, int], ignition: tuple[int, int], steps: int) -> tuple[slice, slice]:
    """Cells the fire can reach in `steps` steps (plus one cell of margin)."""
    r, c = ignition
    k = steps + 1
    return slice(max(r - k, 0), min(r + k + 1, shape[0])), slice(max(c - k, 0), min(c + k + 1, shape[1]))


def _layer(scenario: dict, key: str, win: tuple[slice, slice], shape: tuple[int, int]) -> np.ndarray:
    """A scenario layer cut to the window; a single number fills the window."""
    value = np.asarray(scenario.get(key, 0.0), dtype=float)
    if value.ndim == 0:
        return np.full(shape, float(value))
    return value[win]


def spread_probabilities(scenario: dict, win: tuple[slice, slice]) -> list[np.ndarray]:
    """For each neighbour direction, p_h (1+p_veg)(1+p_den) p_s of every target cell.

    The wind factor p_w is applied per step, because the wind can change.
    """
    params = {**PUBLISHED, **scenario.get("params", {})}
    burnable = np.asarray(scenario["burnable"], dtype=bool)[win]
    base = params["p_h"] * (1.0 + _layer(scenario, "p_veg", win, burnable.shape)) \
        * (1.0 + _layer(scenario, "p_den", win, burnable.shape))
    elevation = _layer(scenario, "elevation", win, burnable.shape)
    cell_m = float(scenario.get("cell_m", 100.0))

    probs = []
    for dr, dc in NEIGHBOURS:
        source_elevation = _shift(elevation, dr, dc)        # the burning cell for a spread of (dr, dc)
        rise = elevation - source_elevation
        theta_s = np.degrees(np.arctan(rise / (cell_m * math.hypot(dr, dc))))
        probs.append(base * np.exp(params["a"] * theta_s))
    return probs


def wind_factor(direction_deg: float, speed_ms: float, dr: int, dc: int, params: dict) -> float:
    """p_w for spreading in grid direction (dr, dc)."""
    wr, wc = wind_vector(direction_deg)
    cos_theta = (dr * wr + dc * wc) / math.hypot(dr, dc)
    return math.exp(params["c1"] * speed_ms) * math.exp(params["c2"] * speed_ms * (cos_theta - 1.0))


def simulate(scenario: dict, suppress_from: np.ndarray, seed: int, record: bool = False) -> np.ndarray:
    burnable = np.asarray(scenario["burnable"], dtype=bool)
    steps = int(scenario["steps"])
    r0, c0 = (int(v) for v in scenario["ignition"])
    if not (0 <= r0 < burnable.shape[0] and 0 <= c0 < burnable.shape[1]):
        raise ValueError("ignition outside the grid")

    win = _window(burnable.shape, (r0, c0), steps)
    params = {**PUBLISHED, **scenario.get("params", {})}
    speed_ms = float(scenario.get("wind_speed_kmh", 0.0)) / 3.6
    probs = spread_probabilities(scenario, win)
    suppress = np.asarray(suppress_from)[win]

    state = np.where(burnable[win], FUEL, NON_BURNABLE).astype(np.int8)
    ignite = np.full(state.shape, NOT_BURNED, dtype=np.int32)
    ir, ic = r0 - win[0].start, c0 - win[1].start
    if state[ir, ic] == FUEL:
        state[ir, ic] = BURNING
        ignite[ir, ic] = 0

    rng = np.random.default_rng(seed)
    for t in range(steps):
        state[(state == FUEL) & (suppress <= t)] = SUPPRESSED      # units that have arrived protect their block
        burning = state == BURNING
        if not burning.any():
            break
        direction = wind_direction_at(scenario, t)
        caught = np.zeros(state.shape, dtype=bool)
        for (dr, dc), p in zip(NEIGHBOURS, probs):
            p_step = np.clip(p * wind_factor(direction, speed_ms, dr, dc, params), 0.0, 1.0)
            caught |= _shift(burning, dr, dc) & (rng.random(state.shape) < p_step)
        caught &= state == FUEL
        state[burning] = BURNED
        state[caught] = BURNING
        ignite[caught] = t + 1

    if record:
        out = np.full(burnable.shape, NOT_BURNED, dtype=np.int32)
        out[win] = ignite
        return out
    out = np.zeros(burnable.shape, dtype=bool)
    out[win] = (state == BURNING) | (state == BURNED)
    return out


def synthetic_hill(rows: int = 60, cols: int = 60, height_m: float = 300.0, cell_m: float = 100.0) -> dict:
    """A test landscape: all fuel, one smooth hill in the middle (GC-13).

    Returns scenario keys (burnable, elevation, cell_m); add ignition, wind and steps.
    """
    rr, cc = np.mgrid[0:rows, 0:cols]
    spread = 0.25 * min(rows, cols)
    elevation = height_m * np.exp(-((rr - rows / 2) ** 2 + (cc - cols / 2) ** 2) / (2 * spread ** 2))
    return {"burnable": np.ones((rows, cols), dtype=bool), "elevation": elevation, "cell_m": cell_m}
