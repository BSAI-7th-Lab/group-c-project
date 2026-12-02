"""GC-44 / GC-46: the dashboard builds on a real GIS grid folder, with real scenarios and external routes."""

import json
import sys
import types

import numpy as np
import pytest
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import dijkstra

from demo.build_demo import build, demo_scenarios, json_safe, write_json
from demo.grid_park import ca_scenario, load_grid_park

ROWS, COLS = 30, 40


def _write_grid(folder):
    """A small grid in the GIS step's folder format, with a fastest-path tree from two stations."""
    folder.mkdir()
    rr, cc = np.mgrid[0:ROWS, 0:COLS]
    burnable = (rr < 24) & ~((rr == 10) & (cc > 5) & (cc < 30))          # a rock band and the city strip
    stations = [{"id": "S1", "name": "Station West", "row": 27, "col": 5},
                {"id": "S2", "name": "Station East", "row": 27, "col": 34}]
    idx = np.arange(ROWS * COLS).reshape(ROWS, COLS)
    src, dst = [], []
    for dr, dc in ((0, 1), (1, 0), (0, -1), (-1, 0)):
        a = idx[max(0, -dr):ROWS - max(0, dr), max(0, -dc):COLS - max(0, dc)].ravel()
        b = idx[max(0, dr):ROWS + min(0, dr), max(0, dc):COLS + min(0, dc)].ravel()
        src.append(a)
        dst.append(b)
    graph = coo_matrix((np.ones(sum(len(s) for s in src)), (np.concatenate(src), np.concatenate(dst))),
                       shape=(ROWS * COLS,) * 2).tocsr()
    sources = [s["row"] * COLS + s["col"] for s in stations]
    dist, pred, nearest = dijkstra(graph, indices=sources, min_only=True, return_predecessors=True)
    lookup = {cell: k for k, cell in enumerate(sources)}
    risk = np.where(burnable, (rr + cc) / (ROWS + COLS), np.nan)
    layers = {
        "burnable": burnable, "travel_time": (dist * 2.0).reshape(ROWS, COLS).astype(np.float32),
        "travel_pred": pred.astype(np.int32), "risk": risk.astype(np.float32),
        "nearest_station": np.array([lookup[int(s)] for s in nearest]).reshape(ROWS, COLS).astype(np.int16),
        "elevation": (600 + 20.0 * (ROWS - rr)).astype(np.float32),
        "worldcover": np.where(burnable, 10, 50).astype(np.uint8),
        "in_park": rr < 22,
    }
    for name, arr in layers.items():
        np.save(folder / f"{name}.npy", arr)
    (folder / "meta.json").write_text(json.dumps({"cell_m": 100, "bounds": [33.70, 72.90, 33.727, 72.943],
                                                  "crs": "EPSG:4326", "sources": {"elevation": "test"}}))
    (folder.parent / "stations.json").write_text(json.dumps(stations))
    return folder


@pytest.fixture()
def grid_dir(tmp_path):
    return _write_grid(tmp_path / "grid")


def test_load_grid_park(grid_dir):
    park = load_grid_park(grid_dir)
    assert (park.rows, park.cols, park.cell_m) == (ROWS, COLS, 100.0)
    assert park.bounds == (33.70, 72.90, 33.727, 72.943)
    assert [s.name for s in park.stations] == ["Station West", "Station East"]
    assert np.isnan(park.risk[~park.burnable]).all() and not np.isnan(park.risk[park.burnable]).any()
    assert park.layers["elevation"].shape == (ROWS, COLS)


def test_route_follows_the_travel_tree_from_the_nearest_station(grid_dir):
    park = load_grid_park(grid_dir)
    route = park.route(5, 36)
    assert route["station"] == "S2"
    assert route["path"][0] == [27, 34] and route["path"][-1] == [5, 36]
    steps = np.abs(np.diff(np.array(route["path"]), axis=0)).sum(axis=1)
    assert (steps == 1).all()                                   # connected, one cell at a time
    assert route["minutes"] == pytest.approx(park.travel_minutes[5, 36])


def test_missing_layers_are_reported(tmp_path):
    (tmp_path / "grid").mkdir()
    with pytest.raises(FileNotFoundError, match="risk.npy"):
        (tmp_path / "grid" / "meta.json").write_text("{}")
        np.save(tmp_path / "grid" / "burnable.npy", np.ones((2, 2), bool))
        np.save(tmp_path / "grid" / "travel_time.npy", np.ones((2, 2)))
        load_grid_park(tmp_path / "grid")


def test_ca_scenario_carries_slope_vegetation_and_wind_change(grid_dir):
    park = load_grid_park(grid_dir)
    sc = ca_scenario(park, (5, 6), 45, 12.5, 20, {"step": 10, "wind_dir_deg": 135})
    assert sc["ignition"] == (5, 6) and sc["steps"] == 20 and sc["cell_m"] == 100.0
    assert sc["elevation"].shape == (ROWS, COLS)
    assert sc["p_veg"][park.burnable].max() == pytest.approx(0.4)   # WorldCover tree cover
    assert sc["wind_change"] == {"step": 10, "wind_dir_deg": 135}


def test_scenarios_file_is_used_as_given(tmp_path, grid_dir):
    f = tmp_path / "scenarios.json"
    f.write_text(json.dumps({"scenarios": [
        {"id": "i1_calm", "wind": "calm", "ignition": [5, 6], "wind_dir_deg": 30, "wind_speed_kmh": 4.2, "steps": 12},
        {"id": "i1_change", "wind": "change", "ignition": [5, 6], "wind_dir_deg": 30, "wind_speed_kmh": 9.0,
         "steps": 12, "wind_change": {"step": 4, "wind_dir_deg": 120}}]}))
    sc = demo_scenarios(load_grid_park(grid_dir), f, 5)
    assert [s["id"] for s in sc] == ["i1_calm", "i1_change"]
    assert sc[1]["wind_change"] == {"step": 4, "wind_dir_deg": 120} and sc[0]["wind_change"] is None


def test_build_on_a_grid_folder_with_an_external_router(tmp_path, grid_dir, monkeypatch):
    calls = []

    class FakeRouter:
        def route(self, row, col, fire=None, minutes_per_step=5.0):
            calls.append((row, col, fire is not None))
            return {"station": "S1", "station_name": "Station West", "method": "aco", "minutes": 12.0,
                    "dijkstra_minutes": 11.5, "gap_pct": 4.35, "coords": [[33.70, 72.91], [33.71, 72.92]],
                    "path": [[27, 5], [row, col]], "fire_aware": True, "min_fire_distance_m": 250}

    module = types.ModuleType("fake_router_mod")
    module.make = lambda grid: FakeRouter()
    monkeypatch.setitem(sys.modules, "fake_router_mod", module)
    f = tmp_path / "scenarios.json"
    f.write_text(json.dumps({"scenarios": [
        {"id": "i1_moderate", "wind": "moderate", "ignition": [5, 20], "wind_dir_deg": 90, "wind_speed_kmh": 15,
         "steps": 10}]}))
    out = tmp_path / "out"
    index = build(out, quick=True, grid_dir=grid_dir, scenarios_file=f, fire="standin",
                  router_spec="fake_router_mod:make")
    assert [s["id"] for s in index] == ["i1_moderate"] and index[0]["wind"] == "moderate"
    grid = json.loads((out / "grid.json").read_text())
    assert grid["demo"] is False and grid["routes"] == "aco" and grid["rows"] == ROWS
    assert [s["name"] for s in grid["stations"]] == ["Station West", "Station East"]
    data = json.loads((out / "scenario_i1_moderate.json").read_text())
    pso = data["runs"]["pso"]
    assert len(pso["routes"]) == 4 and pso["routes"][0]["method"] == "aco" and pso["routes"][0]["coords"]
    assert all(fire for _, _, fire in calls)                 # every route was planned around its run's fire
    assert data["runs"]["none"]["routes"] == []


def test_written_json_is_strict(tmp_path):
    data = {"a": float("inf"), "b": [1.0, float("nan"), np.float32(2.5)], "c": {"d": -float("inf")}, "e": "x"}
    assert json_safe(data) == {"a": None, "b": [1.0, None, 2.5], "c": {"d": None}, "e": "x"}
    write_json(tmp_path / "x.json", data)
    assert "Infinity" not in (tmp_path / "x.json").read_text() and "NaN" not in (tmp_path / "x.json").read_text()
