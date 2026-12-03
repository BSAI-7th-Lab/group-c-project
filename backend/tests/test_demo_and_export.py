import json
import math

import numpy as np
import pytest

from demo.build_demo import build
from demo.mock_api import PRECOMPUTED, SCENARIO_INDEX, cache_key, handle_optimize, handle_routes, handle_simulate
from demo.standin_fire import _shift, simulate, wind_strength_from_speed
from demo.synthetic_park import build_park, ignition_points
from optimizer.export import fire_payload, flat, grid_payload, run_payload
from optimizer.response import NO_SUPPRESSION


@pytest.fixture(scope="module")
def park():
    return build_park()


def _scenario(park, ignition, wind=90.0):
    return {"burnable": park.burnable, "risk": park.risk, "ignition": ignition, "wind_dir_deg": wind,
            "wind_strength": wind_strength_from_speed(20), "p_base": 0.24, "steps": 30}


def test_shift_moves_without_wrapping():
    a = np.zeros((3, 3), dtype=bool)
    a[0, 0] = True
    assert _shift(a, 1, 1)[1, 1] and _shift(a, 1, 1).sum() == 1
    assert _shift(a, -1, 0).sum() == 0          # moved off the grid, not wrapped to the bottom


def test_recorded_ignitions_match_the_burned_mask(park):
    sc = _scenario(park, ignition_points(park)[0])
    none = np.full(park.burnable.shape, NO_SUPPRESSION)
    mask = simulate(sc, none, 11)
    ignite = simulate(sc, none, 11, record=True)
    assert np.array_equal(mask, ignite >= 0)
    assert ignite[sc["ignition"]] == 0
    assert not (mask & ~park.burnable).any()


def test_suppressed_cells_never_ignite(park):
    sc = _scenario(park, ignition_points(park)[0])
    sup = np.zeros(park.burnable.shape, dtype=np.int64)          # everything suppressed from step 0
    ignite = simulate(sc, sup, 11, record=True)
    assert (ignite >= 0).sum() == 1                              # only the ignition cell


def test_synthetic_park_is_consistent(park):
    assert park.burnable.shape == (park.rows, park.cols)
    assert np.isfinite(park.travel_minutes).all()
    assert np.isnan(park.risk[~park.burnable]).all()
    assert (park.risk[park.burnable] >= 0).all() and (park.risk[park.burnable] <= 1).all()
    for s in park.stations:
        assert park.travel_minutes[s.row, s.col] == 0


def test_route_runs_from_a_station_to_the_cell(park):
    r, c = ignition_points(park)[2]
    route = park.route(r, c)
    first, last = route["path"][0], route["path"][-1]
    assert last == [r, c]
    assert any([s.row, s.col] == first for s in park.stations)
    assert route["minutes"] == round(float(park.travel_minutes[r, c]), 1)
    steps = np.abs(np.diff(np.array(route["path"]), axis=0))
    assert steps.max() <= 1                                      # 8-connected path


def test_ignition_points_are_spread_out(park):
    pts = ignition_points(park, n=5, min_sep=15)
    assert len(pts) == 5
    assert all(park.burnable[p] for p in pts)
    assert min(math.dist(a, b) for i, a in enumerate(pts) for b in pts[i + 1:]) >= 15


def test_flat_turns_nan_and_inf_into_null():
    assert flat(np.array([[1.23456, np.nan], [np.inf, 2.0]]), 2) == [1.23, None, None, 2.0]
    assert flat(np.array([True, False])) == [1, 0]


def test_fire_payload_lists_ignitions_in_time_order():
    ignite = np.array([[-1, 2], [0, 1]])
    out = fire_payload(ignite, steps=5, minutes_per_step=5.0)
    assert out["ignited"] == [[2, 0], [3, 1], [1, 2]]
    assert out["burned_cells"] == 3


def test_grid_payload_shapes(park):
    g = grid_payload(park.burnable, park.risk, park.travel_minutes, park.bounds, park.cell_m, 5.0, [])
    n = park.rows * park.cols
    assert len(g["burnable"]) == len(g["risk"]) == len(g["travel_minutes"]) == n
    assert g["bounds"][0][0] < g["bounds"][1][0]
    json.dumps(g)                                               # must be valid JSON (no NaN)


def test_build_writes_the_files_the_dashboard_reads(tmp_path):
    index = build(tmp_path, quick=True, n_ignitions=1)
    assert (tmp_path / "grid.json").exists()
    listed = json.loads((tmp_path / "scenarios.json").read_text())["scenarios"]
    assert [s["id"] for s in listed] == [s["id"] for s in index]
    sc = json.loads((tmp_path / listed[0]["file"]).read_text())
    assert set(sc["runs"]) == {"none", "random", "greedy", "gwo", "pso"}
    pso = sc["runs"]["pso"]
    for key in ("cells", "arrival_minutes", "routes", "history", "ignited", "steps", "mean_burned_cells"):
        assert key in pso
    assert len(pso["cells"]) == len(pso["routes"]) == sc["n_units"]
    assert sc["runs"]["none"]["cells"] == []


def test_mock_api_handlers():
    sim = handle_simulate({"ignition": [30, 60], "wind_dir_deg": 90, "wind_speed_kmh": 20})
    assert sim["burned_cells"] == len(sim["ignited"])
    opt = handle_optimize({"ignition": [30, 60], "wind_dir_deg": 90, "n_units": 2, "method": "greedy"})
    assert len(opt["cells"]) == 2 and len(opt["routes"]) == 2
    with pytest.raises(ValueError):
        handle_optimize({"ignition": [30, 60], "method": "none"})
    with pytest.raises(ValueError):
        handle_simulate({"ignition": [999, 0]})


def test_run_payload_keeps_runner_fields():
    row = {"method": "pso", "cells": [[1, 2]], "burned_cells": 10.5, "fitness": 11.0, "travel_minutes": 20.0,
           "n_evals": 30, "runtime_s": 0.5, "history": [12.0, 11.0]}
    out = run_payload(row, {"steps": 3, "ignited": []}, [20.0], [{"unit": 1}])
    assert out["method"] == "pso" and out["cells"] == [[1, 2]] and out["routes"] == [{"unit": 1}]
    assert out["mean_burned_cells"] == 10.5 and out["steps"] == 3


def test_mock_api_answers_precomputed_scenarios_from_file():
    if not SCENARIO_INDEX:
        pytest.skip("no demo data built")
    meta = SCENARIO_INDEX[0]
    req = {"ignition": meta["ignition"], "wind_dir_deg": meta["wind_dir_deg"],
           "wind_speed_kmh": meta["wind_speed_kmh"], "n_units": meta["n_units"], "method": "pso"}
    stored = PRECOMPUTED[cache_key(meta["ignition"], meta["wind_dir_deg"], meta["wind_speed_kmh"], meta["n_units"], "pso")]
    assert handle_optimize(req) is stored


def test_mock_api_routes():
    out = handle_routes({"cells": [[30, 60], [22, 62]]})
    assert [r["unit"] for r in out["routes"]] == [1, 2]
    assert out["routes"][0]["path"][-1] == [30, 60]
    with pytest.raises(ValueError):
        handle_routes({"cells": [[999, 0]]})
    with pytest.raises(ValueError):
        handle_routes({"cells": []})
