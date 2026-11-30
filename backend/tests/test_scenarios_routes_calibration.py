"""Tests for pre-computed scenarios (GC-34), /api/risk-map and /api/routes (GC-33)
and the real-fire calibration runner (GC-23, GC-24)."""

import json

import numpy as np
from fastapi.testclient import TestClient

import api.main as main
from experiments import calibrate_fire
from firemodel.ca import PUBLISHED, simulate
from optimizer.response import NO_SUPPRESSION

client = TestClient(main.app)


def test_risk_map_has_one_value_per_cell():
    r = client.get("/api/risk-map").json()
    assert len(r["risk"]) == r["rows"] * r["cols"]
    assert all(v is None or 0 <= v <= 1 for v in r["risk"])


def test_routes_for_reachable_cells_and_400_otherwise():
    reachable = np.argwhere(np.isfinite(main.PARK.travel_minutes) & main.PARK.burnable)[:2].tolist()
    body = client.post("/api/routes", json={"cells": reachable}).json()
    assert [r["unit"] for r in body["routes"]] == [1, 2]
    for route, cell in zip(body["routes"], reachable):
        assert route["path"][-1] == cell and route["minutes"] >= 0
    assert client.post("/api/routes", json={"cells": [[999, 0]]}).status_code == 400
    assert client.post("/api/routes", json={"cells": []}).status_code == 400


def test_precomputed_scenarios_are_served_and_reused(tmp_path, monkeypatch):
    ignition = tuple(int(v) for v in np.argwhere(main.PARK.burnable)[len(np.argwhere(main.PARK.burnable)) // 2])
    sc = {"burnable": main.PARK.burnable, "ignition": ignition, "wind_dir_deg": 45.0, "wind_speed_kmh": 15.0,
          "cell_m": main.PARK.cell_m, "steps": main.STEPS}
    quick = {"n_particles": 4, "iterations": 2, "patience": None}
    runs = {m: main.run_result(sc, m, 3, quick) for m in ("none", "pso")}
    data = {"id": "t1", "ignition": list(ignition), "wind_dir_deg": 45.0, "wind_speed_kmh": 15.0, "n_units": 3, "runs": runs}
    (tmp_path / "scenario_t1.json").write_text(json.dumps(data))
    (tmp_path / "scenarios.json").write_text(json.dumps({"scenarios": [{"id": "t1", "file": "scenario_t1.json"}]}))
    index, files, cache = main.load_scenarios(tmp_path)
    monkeypatch.setattr(main, "SCENARIO_INDEX", index)
    monkeypatch.setattr(main, "SCENARIO_FILES", files)
    monkeypatch.setattr(main, "PRECOMPUTED", cache)

    assert client.get("/api/scenarios").json()["scenarios"][0]["id"] == "t1"
    assert client.get("/api/scenarios/t1").json()["runs"]["pso"]["cells"] == runs["pso"]["cells"]
    assert client.get("/api/scenarios/nope").status_code == 404
    req = {"ignition": list(ignition), "wind_dir_deg": 45, "wind_speed_kmh": 15}
    assert client.post("/api/optimize", json={**req, "n_units": 3, "method": "pso"}).json() == runs["pso"]
    assert client.post("/api/simulate", json=req).json()["ignited"] == runs["none"]["ignited"]


def test_committed_scenarios_follow_the_contract():
    index, files, _ = main.load_scenarios(main.SCENARIO_DIR)
    assert len(index) == 15
    for meta in index:
        runs = files[meta["id"]]["runs"]
        assert set(runs) == {"none", "random", "greedy", "gwo", "pso"}
        for method, r in runs.items():
            assert r["burned_cells"] == len(r["ignited"])
            assert len(r["cells"]) == len(r["routes"]) == (0 if method == "none" else meta["n_units"])


def write_fire(tmp_path):
    """A park grid folder and a FIRMS-style CSV made from a simulated fire."""
    rows, cols, south, west, north, east = 40, 60, 33.7, 72.9, 33.8, 73.2
    folder = tmp_path / "grid"
    folder.mkdir()
    (folder / "meta.json").write_text(json.dumps({"cell_m": 100, "bounds": [south, west, north, east]}))
    np.save(folder / "burnable.npy", np.ones((rows, cols), dtype=bool))
    np.save(folder / "elevation.npy", np.zeros((rows, cols)))
    sc = {"burnable": np.ones((rows, cols), dtype=bool), "ignition": (20, 15), "wind_dir_deg": 90.0,
          "wind_speed_kmh": 15.0, "steps": 12, "cell_m": 100.0, "params": {**PUBLISHED, "p_h": 0.40}}
    ignite = simulate(sc, np.full((rows, cols), NO_SUPPRESSION), 5, record=True)
    lines = ["latitude,longitude,acq_date,acq_time"]
    burned = np.argwhere(ignite >= 0)
    for r, c in [(20, 15), *burned[1::3].tolist()]:       # the ignition cell plus every third burned cell
        minutes = 5 * int(ignite[r, c])
        lat = north - (r + 0.5) * (north - south) / rows
        lon = west + (c + 0.5) * (east - west) / cols
        lines.append(f"{lat:.5f},{lon:.5f},2024-05-10,{10 + minutes // 60:02d}{minutes % 60:02d}")
    lines.append("33.5,73.0,2024-05-10,1000")         # outside the grid: ignored
    lines.append("33.75,73.0,2023-01-01,1000")        # another day: ignored
    (tmp_path / "fires.csv").write_text("\n".join(lines))
    return folder, tmp_path / "fires.csv"


def test_calibrate_then_validate_on_firms_csv(tmp_path):
    grid, csv = write_fire(tmp_path)
    common = ["--grid", str(grid), "--firms", str(csv), "--start", "2024-05-10", "--end", "2024-05-10",
              "--wind-from-deg", "270", "--wind-kmh", "15", "--out", str(tmp_path / "out")]
    cal = calibrate_fire.main(["calibrate", *common, "--particles", "6", "--iterations", "4", "--name", "t"])
    assert cal["ignition"] == [20, 15] and cal["wind_toward_deg"] == 90.0
    assert cal["dice_calibrated"] >= cal["dice_published"]
    val = calibrate_fire.main(["validate", *common, "--params", str(tmp_path / "out" / "calibration_t.json"), "--name", "v"])
    assert set(val["dice"]) == {"published", "calibrated"} and val["keep"] in val["dice"]
    assert (tmp_path / "out" / "validation_v.json").exists()
