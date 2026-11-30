"""Tests for the FastAPI backend (GC-12, GC-33). Same checks as the Postman collection."""

from fastapi.testclient import TestClient

from api.main import app

client = TestClient(app)
FIRE = {"ignition": [30, 60], "wind_dir_deg": 90, "wind_speed_kmh": 20}


def test_health():
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}


def test_grid_layers_match_rows_times_cols():
    g = client.get("/api/grid").json()
    n = g["rows"] * g["cols"]
    assert len(g["burnable"]) == len(g["risk"]) == len(g["travel_minutes"]) == n
    assert len(g["stations"]) > 0


def test_scenarios_is_a_list():
    assert isinstance(client.get("/api/scenarios").json()["scenarios"], list)


def test_simulate_returns_the_fire_in_ignition_order():
    cols = client.get("/api/grid").json()["cols"]
    f = client.post("/api/simulate", json=FIRE).json()
    assert f["burned_cells"] == len(f["ignited"])
    assert f["ignited"][0] == [30 * cols + 60, 0]
    steps = [s for _, s in f["ignited"]]
    assert steps == sorted(steps)


def test_optimize_with_pso_and_gwo():
    none_burned = client.post("/api/simulate", json=FIRE).json()["mean_burned_cells"]
    for method in ("pso", "gwo"):
        r = client.post("/api/optimize", json={**FIRE, "n_units": 4, "method": method})
        assert r.status_code == 200
        body = r.json()
        assert len(body["cells"]) == len(body["arrival_minutes"]) == len(body["routes"]) == 4
        assert all(b <= a for a, b in zip(body["history"], body["history"][1:]))
        assert body["mean_burned_cells"] <= none_burned


def test_unknown_method_is_a_400_that_says_why():
    r = client.post("/api/optimize", json={**FIRE, "method": "abc"})
    assert r.status_code == 400 and "method" in r.json()["error"]


def test_ignition_outside_the_grid_is_a_400():
    r = client.post("/api/simulate", json={"ignition": [999, 0], "wind_dir_deg": 0})
    assert r.status_code == 400 and "ignition" in r.json()["error"]


def test_wrong_types_are_a_400_without_echoing_the_input():
    r = client.post("/api/simulate", json={"ignition": "secret-text", "wind_speed_kmh": -5})
    assert r.status_code == 400
    assert "secret-text" not in r.text
