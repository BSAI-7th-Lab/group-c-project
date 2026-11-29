"""Stand-in fire spread model for the demo dashboard.

NOT the project's fire model (that is Zain's cellular automaton, GC-13/GC-14).
It has the same call signature as the real one, so the optimizer can use it:

    simulate(scenario, suppress_from, seed)               -> bool mask of burned cells
    simulate(scenario, suppress_from, seed, record=True)  -> int grid of ignition steps

Each step, every burning cell may ignite its 8 neighbours. The chance is
higher downwind and on high-risk cells. A cell burns for one step and then
burns out. A cell cannot ignite from its suppression step onwards.

Scenario keys: burnable, ignition, wind_dir_deg, wind_strength, p_base, steps,
optional risk (0..1 grid) and optional wind_change (see wind_direction_at).
"""

from __future__ import annotations

import numpy as np

from optimizer.response import wind_direction_at, wind_vector

NEIGHBOURS = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]
NOT_BURNED = -1


def wind_strength_from_speed(speed_kmh: float) -> float:
    """Map wind speed to the model's 0..1 downwind boost (saturates at 30 km/h)."""
    return float(np.clip(speed_kmh / 30.0, 0.0, 1.0))


def _shift(a: np.ndarray, dr: int, dc: int) -> np.ndarray:
    """out[r, c] = a[r - dr, c - dc], zero outside the grid (no wrap-around)."""
    out = np.zeros_like(a)
    rows, cols = a.shape
    out[max(dr, 0):rows + min(dr, 0), max(dc, 0):cols + min(dc, 0)] = \
        a[max(-dr, 0):rows - max(dr, 0), max(-dc, 0):cols - max(dc, 0)]
    return out


def simulate(scenario: dict, suppress_from: np.ndarray, seed: int, record: bool = False) -> np.ndarray:
    burnable = np.asarray(scenario["burnable"], dtype=bool)
    risk = scenario.get("risk")
    p_cell = np.full(burnable.shape, float(scenario["p_base"]))
    if risk is not None:
        p_cell = p_cell * (0.5 + np.nan_to_num(np.asarray(risk, dtype=float), nan=0.0))
    strength = float(scenario["wind_strength"])

    rng = np.random.default_rng(seed)
    burning = np.zeros(burnable.shape, dtype=bool)
    burned = np.zeros(burnable.shape, dtype=bool)
    ignite = np.full(burnable.shape, NOT_BURNED, dtype=np.int32)
    r0, c0 = scenario["ignition"]
    if burnable[r0, c0]:
        burning[r0, c0] = True
        ignite[r0, c0] = 0

    for t in range(int(scenario["steps"])):
        wr, wc = wind_vector(wind_direction_at(scenario, t))
        new = np.zeros_like(burning)
        for dr, dc in NEIGHBOURS:
            align = (dr * wr + dc * wc) / np.hypot(dr, dc)   # +1 when spreading straight downwind
            p = np.clip(p_cell * (1.0 + strength * align), 0.0, 1.0)
            new |= _shift(burning, dr, dc) & (rng.random(burnable.shape) < p)
        can_ignite = burnable & ~burning & ~burned & (suppress_from > t)
        burned |= burning
        burning = new & can_ignite
        ignite[burning] = t + 1
        if not burning.any():
            break

    return ignite if record else (burned | burning)
