"""Property tests across the modules (Jira GC-30).

The module tests (test_fire_model.py, test_response.py, test_pso_fitness.py)
check each rule on one hand-made grid. These tests check the same rules on
many random landscapes, with the real cellular-automaton fire model, so a rule
that only holds on a tidy grid shows up here:

* Fire model: non-burnable and suppressed cells never burn, and the same seed
  always gives the same fire.
* Decode/repair always returns valid, reachable cells, and a repaired unit
  goes to the nearest valid cell.
* Fitness is identical for the same plan and seeds, with the real fire model.
* ACO route is a connected path (waits for routing/, GC-27).

Every random case comes from a fixed seed, so a failure can be reproduced.
"""

import importlib.util

import numpy as np
import pytest
from scipy import ndimage

from firemodel.ca import NOT_BURNED, simulate
from optimizer.fitness import Fitness
from optimizer.response import NO_SUPPRESSION, GridContext, decode, suppression_schedule

N_CASES = 25
ROWS, COLS = 40, 50


def random_landscape(rng):
    """Random burnable mask, hilly elevation, wind and an ignition on a burnable cell."""
    burnable = rng.random((ROWS, COLS)) < 0.8
    burnable |= ndimage.binary_dilation(burnable, iterations=1) & (rng.random((ROWS, COLS)) < 0.5)
    elevation = ndimage.gaussian_filter(rng.random((ROWS, COLS)) * 400.0, sigma=4)
    candidates = np.argwhere(burnable)
    ignition = tuple(int(v) for v in candidates[rng.integers(len(candidates))])
    scenario = {
        "burnable": burnable,
        "elevation": elevation,
        "cell_m": 100.0,
        "ignition": ignition,
        "wind_dir_deg": float(rng.uniform(0, 360)),
        "wind_speed_kmh": float(rng.uniform(0, 40)),
        "steps": int(rng.integers(10, 30)),
        "p_veg": rng.uniform(-0.3, 0.4, (ROWS, COLS)),
    }
    if rng.random() < 0.5:
        scenario["wind_change"] = {"step": int(rng.integers(1, 10)), "wind_dir_deg": float(rng.uniform(0, 360))}
    return scenario


def random_suppression(rng, steps):
    """About a third of the cells protected, each from a random step."""
    sched = np.full((ROWS, COLS), NO_SUPPRESSION, dtype=np.int64)
    protected = rng.random((ROWS, COLS)) < 0.35
    sched[protected] = rng.integers(0, steps + 1, protected.sum())
    return sched


def random_context(rng):
    """Random burnable mask and travel-time map with unreachable patches."""
    burnable = rng.random((ROWS, COLS)) < 0.7
    travel = rng.uniform(5.0, 90.0, (ROWS, COLS))
    travel[rng.random((ROWS, COLS)) < 0.2] = np.inf
    travel[:, : rng.integers(0, 8)] = np.inf                 # a strip with no road access
    if not (burnable & np.isfinite(travel)).any():
        burnable[ROWS // 2, COLS // 2] = True
        travel[ROWS // 2, COLS // 2] = 30.0
    return GridContext(burnable, travel, minutes_per_step=float(rng.choice([2.5, 5.0, 10.0])))


# --- Fire model -------------------------------------------------------------------------------


@pytest.mark.parametrize("case", range(N_CASES))
def test_non_burnable_cells_never_burn_on_random_landscapes(case):
    rng = np.random.default_rng(1000 + case)
    sc = random_landscape(rng)
    no_units = np.full((ROWS, COLS), NO_SUPPRESSION, dtype=np.int64)
    for seed in range(3):
        burned = simulate(sc, no_units, seed)
        assert not burned[~sc["burnable"]].any()


@pytest.mark.parametrize("case", range(N_CASES))
def test_suppressed_cells_never_catch_fire_from_their_step(case):
    """A cell protected from step s may only have caught fire before s.

    record=True gives the step t at which each cell caught fire. A cell catches
    fire during step t-1, and from step s on it is protected, so t <= s must
    hold. The ignition cell (t = 0) is already burning and is not affected.
    """
    rng = np.random.default_rng(2000 + case)
    sc = random_landscape(rng)
    sched = random_suppression(rng, sc["steps"])
    for seed in range(3):
        ignite = simulate(sc, sched, seed, record=True)
        caught = ignite > 0
        assert np.all(ignite[caught] <= sched[caught])
        protected_from_start = sched == 0
        protected_from_start[sc["ignition"]] = False
        assert not caught[protected_from_start].any()


@pytest.mark.parametrize("case", range(N_CASES))
def test_same_seed_gives_the_same_fire_on_random_landscapes(case):
    rng = np.random.default_rng(3000 + case)
    sc = random_landscape(rng)
    sched = random_suppression(rng, sc["steps"])
    first = simulate(sc, sched, 7, record=True)
    simulate(sc, sched, 8, record=True)                      # another run in between must not matter
    again = simulate(sc, sched, 7, record=True)
    assert np.array_equal(first, again)


def test_simulate_does_not_change_its_inputs():
    rng = np.random.default_rng(4000)
    sc = random_landscape(rng)
    sched = random_suppression(rng, sc["steps"])
    burnable, elevation, sched_copy = sc["burnable"].copy(), sc["elevation"].copy(), sched.copy()
    simulate(sc, sched, 0)
    assert np.array_equal(sc["burnable"], burnable)
    assert np.array_equal(sc["elevation"], elevation)
    assert np.array_equal(sched, sched_copy)


def test_ignition_on_a_non_burnable_cell_burns_nothing():
    sc = random_landscape(np.random.default_rng(4100))
    sc["burnable"][sc["ignition"]] = False
    no_units = np.full((ROWS, COLS), NO_SUPPRESSION, dtype=np.int64)
    for seed in range(3):
        assert not simulate(sc, no_units, seed).any()


@pytest.mark.parametrize("case", range(10))
def test_units_placed_by_the_optimizer_stop_the_fire_in_their_blocks(case):
    """decode -> suppression_schedule -> real fire model, end to end."""
    rng = np.random.default_rng(5000 + case)
    sc = random_landscape(rng)
    ctx = GridContext(sc["burnable"], rng.uniform(5.0, 40.0, (ROWS, COLS)), minutes_per_step=5.0)
    lower, upper = ctx.bounds(4)
    plan = decode(rng.uniform(lower, upper), ctx)
    sched = suppression_schedule(plan, ctx)
    ignite = simulate(sc, sched, seed=case, record=True)
    for (r, c), arrival in zip(plan.cells, plan.arrival_steps):
        block = (slice(max(r - 1, 0), r + 2), slice(max(c - 1, 0), c + 2))
        caught = ignite[block] > 0
        assert np.all(ignite[block][caught] <= arrival)


# --- Decode and repair ------------------------------------------------------------------------


@pytest.mark.parametrize("case", range(N_CASES))
def test_decode_always_returns_valid_reachable_cells(case):
    rng = np.random.default_rng(6000 + case)
    ctx = random_context(rng)
    lower, upper = ctx.bounds(5)
    for _ in range(40):
        plan = decode(rng.uniform(lower - 10, upper + 10), ctx)
        r, c = plan.cells[:, 0], plan.cells[:, 1]
        assert np.all((0 <= r) & (r < ROWS) & (0 <= c) & (c < COLS))
        assert ctx.burnable[r, c].all()
        assert np.isfinite(ctx.travel_time[r, c]).all()
        assert np.isfinite(plan.total_travel_minutes)


@pytest.mark.parametrize("case", range(N_CASES))
def test_repaired_unit_goes_to_a_nearest_valid_cell(case):
    rng = np.random.default_rng(7000 + case)
    ctx = random_context(rng)
    valid_cells = np.argwhere(ctx.valid)
    invalid_cells = np.argwhere(~ctx.valid)
    for r, c in invalid_cells[rng.permutation(len(invalid_cells))[:30]]:
        plan = decode(np.array([r, c], dtype=float), ctx)
        assert plan.n_repaired == 1
        nearest = np.min(np.hypot(*(valid_cells - [r, c]).T))
        assert np.hypot(*(plan.cells[0] - [r, c])) == pytest.approx(nearest)


@pytest.mark.parametrize("case", range(10))
def test_decoding_a_decoded_plan_changes_nothing(case):
    rng = np.random.default_rng(8000 + case)
    ctx = random_context(rng)
    lower, upper = ctx.bounds(4)
    plan = decode(rng.uniform(lower, upper), ctx)
    again = decode(plan.cells.astype(float).ravel(), ctx)
    assert np.array_equal(again.cells, plan.cells)
    assert again.n_repaired == 0


@pytest.mark.parametrize("case", range(10))
def test_arrival_step_follows_the_travel_time(case):
    rng = np.random.default_rng(9000 + case)
    ctx = random_context(rng)
    lower, upper = ctx.bounds(5)
    plan = decode(rng.uniform(lower, upper), ctx)
    travel = ctx.travel_time[plan.cells[:, 0], plan.cells[:, 1]]
    assert np.array_equal(plan.arrival_steps, np.ceil(travel / ctx.minutes_per_step).astype(int))
    assert plan.total_travel_minutes == pytest.approx(travel.sum())


# --- Fitness with the real fire model ---------------------------------------------------------


@pytest.fixture
def real_fitness():
    rng = np.random.default_rng(10_000)
    sc = random_landscape(rng)
    sc.update(steps=20, wind_speed_kmh=20.0)
    ctx = GridContext(sc["burnable"], rng.uniform(5.0, 40.0, (ROWS, COLS)), minutes_per_step=5.0)
    return Fitness(ctx, simulate, sc, seeds=(11, 22, 33))


def test_fitness_is_identical_for_the_same_plan_and_seeds(real_fitness):
    rng = np.random.default_rng(11_000)
    lower, upper = real_fitness.ctx.bounds(4)
    plans = [rng.uniform(lower, upper) for _ in range(5)]
    first = [real_fitness(x) for x in plans]
    second = [real_fitness(x) for x in reversed(plans)][::-1]    # other order, other plans in between
    assert first == second
    fresh = Fitness(real_fitness.ctx, simulate, real_fitness.scenario, seeds=real_fitness.seeds)
    assert [fresh(x) for x in plans] == first                    # a new Fitness object agrees


def test_fitness_is_the_sum_of_its_parts(real_fitness):
    lower, upper = real_fitness.ctx.bounds(3)
    plan = decode(np.random.default_rng(12_000).uniform(lower, upper), real_fitness.ctx)
    parts = real_fitness.evaluate_plan(plan)
    expected = parts["burned"] + real_fitness.travel_weight * parts["travel"] + parts["penalty"]
    assert parts["fitness"] == pytest.approx(expected)
    assert parts["burned"] <= real_fitness.no_response()      # units can only remove fuel from the fire


# --- ACO crew routes (GC-27) ------------------------------------------------------------------


def is_connected_path(path, passable):
    """True if every step of the path moves to one of the 8 neighbours over passable cells."""
    path = np.asarray(path)
    if len(path) == 0 or not passable[tuple(path.T)].all():
        return False
    steps = np.abs(np.diff(path, axis=0))
    return bool(np.all(steps.max(axis=1) == 1)) if len(path) > 1 else True


def test_path_checker():
    passable = np.ones((5, 5), dtype=bool)
    passable[2, 2] = False
    assert is_connected_path([(0, 0), (1, 1), (2, 1), (3, 2)], passable)
    assert not is_connected_path([(0, 0), (2, 0)], passable)              # jumps a cell
    assert not is_connected_path([(1, 1), (2, 2), (3, 3)], passable)      # crosses a blocked cell
    assert not is_connected_path([(0, 0), (0, 0)], passable)              # does not move


@pytest.mark.skipif(importlib.util.find_spec("routing") is None,
                    reason="ACO routing (routing/, GC-27) is not in the repo yet")
def test_aco_route_is_a_connected_path():
    pytest.skip("Fill in once the ACO interface is agreed with Abdullah: "
                "assert is_connected_path(route, passable) from the station to the unit's cell")
