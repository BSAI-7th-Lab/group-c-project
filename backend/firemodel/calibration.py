"""Calibrate the fire model against a recorded fire with PSO (Jira GC-23, GC-24).

One PSO particle is a parameter set (p_h, a, c1, c2). Its fitness is

    F_cal = 1 - Dice(B, H),   Dice = 2 |B and H| / (|B| + |H|)

B   cells burned in at least half of the simulations (one per random seed)
H   cells covered by FIRMS detections of that fire, buffered to the
    375 m VIIRS footprint (about 2 cells on the 100 m grid)

Lower is better. The PSO is the project's own (optimizer/pso.py).

Why "burned in at least half of the runs" and not the Dice of each run: the
model is random, and a single run's Dice rewards parameters that burn too much
(a large fire overlaps more of any real fire). Comparing the typical footprint
with the recorded one picks the true parameters in our synthetic tests.
"""

from __future__ import annotations

import numpy as np
from scipy import ndimage

from optimizer.pso import pso
from optimizer.response import NO_SUPPRESSION

from .ca import PUBLISHED, simulate

NAMES = ("p_h", "a", "c1", "c2")
# Search box: roughly half to one and a half times the published values.
LOWER = np.array([0.30, 0.04, 0.02, 0.06])
UPPER = np.array([0.90, 0.12, 0.07, 0.20])


def dice(a: np.ndarray, b: np.ndarray) -> float:
    a, b = np.asarray(a, dtype=bool), np.asarray(b, dtype=bool)
    total = a.sum() + b.sum()
    if total == 0:
        return 1.0
    return float(2.0 * np.logical_and(a, b).sum() / total)


def detection_mask(cells, shape: tuple[int, int], buffer_cells: int = 2) -> np.ndarray:
    """Mask of detection cells, each grown into a disk of radius buffer_cells."""
    mask = np.zeros(shape, dtype=bool)
    for r, c in cells:
        mask[r, c] = True
    if buffer_cells > 0:
        rr, cc = np.mgrid[-buffer_cells:buffer_cells + 1, -buffer_cells:buffer_cells + 1]
        mask = ndimage.binary_dilation(mask, structure=rr ** 2 + cc ** 2 <= buffer_cells ** 2)
    return mask


def ensemble_dice(params: dict, scenario: dict, observed: np.ndarray, seeds) -> float:
    """Dice between the cells burned in at least half of the runs and the observed fire."""
    run = {**scenario, "params": params}
    no_units = np.full(np.shape(scenario["burnable"]), NO_SUPPRESSION, dtype=np.int64)
    burn_share = np.mean([simulate(run, no_units, s) for s in seeds], axis=0)
    return dice(burn_share >= 0.5, observed)


def calibrate(scenario: dict, observed: np.ndarray, seeds=(1, 2, 3, 4, 5), n_particles: int = 15,
              iterations: int = 20, seed: int = 0) -> dict:
    """Find (p_h, a, c1, c2) whose simulated fire best overlaps the observed one.

    One particle starts at the published values, so the result is never worse
    than them (the same seeds give the same score).
    """
    def error(x: np.ndarray) -> float:
        return 1.0 - ensemble_dice(dict(zip(NAMES, x)), scenario, observed, seeds)

    rng = np.random.default_rng(seed)
    start = LOWER + rng.random((n_particles, len(NAMES))) * (UPPER - LOWER)
    start[0] = [PUBLISHED[name] for name in NAMES]
    result = pso(error, LOWER, UPPER, iterations=iterations, seed=seed, init_positions=start)
    best = {name: float(v) for name, v in zip(NAMES, result.best_x)}
    return {
        "params": best,
        "dice_published": ensemble_dice(PUBLISHED, scenario, observed, seeds),
        "dice_calibrated": 1.0 - result.best_f,
        "history": result.history,
        "n_evals": result.n_evals,
    }


def compare(param_sets: dict[str, dict], scenario: dict, observed: np.ndarray, seeds=(1, 2, 3, 4, 5)) -> dict[str, float]:
    """Dice of each named parameter set on one fire (GC-24: validation fire)."""
    return {name: ensemble_dice(params, scenario, observed, seeds) for name, params in param_sets.items()}
