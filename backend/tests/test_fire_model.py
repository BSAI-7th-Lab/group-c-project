"""Tests for the cellular-automaton fire model (GC-13, GC-14)."""

import time

import numpy as np
import pytest

from firemodel.ca import NOT_BURNED, PUBLISHED, simulate, synthetic_hill
from optimizer.response import NO_SUPPRESSION


def no_units(shape):
    return np.full(shape, NO_SUPPRESSION, dtype=np.int64)


def flat(rows=61, cols=61, **extra):
    sc = {"burnable": np.ones((rows, cols), dtype=bool), "ignition": (rows // 2, cols // 2),
          "wind_dir_deg": 0.0, "wind_speed_kmh": 0.0, "steps": 20, "cell_m": 100.0}
    sc.update(extra)
    return sc


def mean_burned(sc, mask, seeds=range(10)):
    """Mean number of burned cells inside `mask` over several seeds."""
    shape = sc["burnable"].shape
    return np.mean([(simulate(sc, no_units(shape), s) & mask).sum() for s in seeds])


def test_same_seed_same_fire_and_different_seed_different_fire():
    sc = flat()
    a = simulate(sc, no_units((61, 61)), 3)
    b = simulate(sc, no_units((61, 61)), 3)
    c = simulate(sc, no_units((61, 61)), 4)
    assert np.array_equal(a, b)
    assert not np.array_equal(a, c)


def test_non_burnable_cells_never_burn():
    sc = flat()
    sc["burnable"][:, 35:38] = False                     # a rock band east of the ignition
    for seed in range(5):
        burned = simulate(sc, no_units((61, 61)), seed)
        assert not burned[:, 35:38].any()


def test_fire_cannot_jump_a_non_burnable_band():
    sc = flat(wind_dir_deg=90.0, wind_speed_kmh=30.0, steps=40)
    sc["burnable"][:, 35:37] = False                     # two cells wide: no neighbour reaches across
    for seed in range(5):
        assert not simulate(sc, no_units((61, 61)), seed)[:, 37:].any()


def test_suppressed_cells_never_burn_from_their_step():
    sc = flat(steps=25)
    suppress = no_units((61, 61))
    suppress[25:36, 25:36] = 0                           # block around the ignition, protected from the start
    suppress[30, 30] = NO_SUPPRESSION                    # except the ignition cell itself
    for seed in range(5):
        burned = simulate(sc, suppress, seed)
        assert burned.sum() == 1                         # only the ignition cell
    late = no_units((61, 61))
    late[:, 45:] = 5                                     # eastern strip protected from step 5
    for seed in range(5):
        assert simulate(sc, no_units((61, 61)), seed)[:, 45:].any()    # without the unit it burns
        assert not simulate(sc, late, seed)[:, 45:].any()


def test_ignition_cell_burns_at_step_zero_and_steps_are_consistent():
    sc = flat()
    ignite = simulate(sc, no_units((61, 61)), 1, record=True)
    burned = simulate(sc, no_units((61, 61)), 1)
    assert ignite[30, 30] == 0
    assert np.array_equal(ignite != NOT_BURNED, burned)
    assert ignite.max() <= sc["steps"]


def test_fire_spreads_faster_downwind():
    sc = flat(wind_dir_deg=90.0, wind_speed_kmh=25.0)    # wind blowing toward the east
    cols = np.arange(61)
    east = np.broadcast_to(cols > 30, (61, 61))
    west = np.broadcast_to(cols < 30, (61, 61))
    assert mean_burned(sc, east) > 2 * mean_burned(sc, west)


def test_fire_spreads_faster_uphill():
    sc = flat()
    sc["elevation"] = np.tile(np.arange(61) * 30.0, (61, 1))    # ground rises toward the east (about 17 degrees)
    cols = np.arange(61)
    uphill = np.broadcast_to(cols > 30, (61, 61))
    downhill = np.broadcast_to(cols < 30, (61, 61))
    assert mean_burned(sc, uphill) > 1.5 * mean_burned(sc, downhill)


def test_synthetic_hill_runs_with_wind():
    sc = {**synthetic_hill(), "ignition": (45, 30), "wind_dir_deg": 0.0, "wind_speed_kmh": 15.0, "steps": 25}
    burned = simulate(sc, no_units((60, 60)), 0)
    assert burned.sum() > 20


def test_wind_change_turns_the_fire():
    base = flat(wind_dir_deg=90.0, wind_speed_kmh=30.0, steps=30)
    turned = {**base, "wind_change": {"step": 0, "wind_dir_deg": 270.0}}
    cols = np.arange(61)
    west = np.broadcast_to(cols < 30, (61, 61))
    assert mean_burned(turned, west) > 2 * mean_burned(base, west)


def test_window_does_not_change_the_reach():
    """Nothing burns further than `steps` cells from the ignition (Chebyshev distance)."""
    sc = flat(rows=101, cols=101, wind_dir_deg=45.0, wind_speed_kmh=40.0, steps=15,
              params={**PUBLISHED, "p_h": 0.95})
    rr, cc = np.mgrid[0:101, 0:101]
    reach = np.maximum(abs(rr - 50), abs(cc - 50))
    for seed in range(5):
        burned = simulate(sc, no_units((101, 101)), seed)
        assert reach[burned].max() <= 15
    assert reach[burned].max() == 15                     # with p_h near 1 it does reach the edge


def test_ignition_outside_the_grid_is_rejected():
    with pytest.raises(ValueError):
        simulate(flat(ignition=(70, 0)), no_units((61, 61)), 0)


def test_one_simulation_takes_milliseconds():
    sc = {"burnable": np.ones((100, 280), dtype=bool), "elevation": np.zeros((100, 280)),
          "ignition": (50, 140), "wind_dir_deg": 90.0, "wind_speed_kmh": 20.0, "steps": 30}
    times = []
    for seed in range(20):
        start = time.perf_counter()
        simulate(sc, no_units((100, 280)), seed)
        times.append(time.perf_counter() - start)
    assert np.median(times) < 0.05                       # well under 50 ms (a few ms on a laptop)
