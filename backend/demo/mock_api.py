"""A throw-away mock of the dashboard API, using only the standard library.

    cd backend
    python -m demo.mock_api            # serves http://localhost:8001/api
    # then open the dashboard with ?api=http://localhost:8001/api

It exists to test the dashboard's live-API mode without the FastAPI app
(Zain, GC-12 / GC-33), and as a reference for the JSON shapes in
optimizer/export.py. It uses the synthetic demo grid and the stand-in fire
model, with a small optimiser budget so requests return in a few seconds.

It has the same endpoints as api/main.py, so the Postman collection (postman/)
passes against both: health, grid, risk-map, scenarios, scenarios/<id>,
simulate, optimize and routes. Like the FastAPI app, a request that matches a
pre-computed scenario (here the dashboard's demo data) is answered from its file.
"""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path

import numpy as np

from optimizer.export import fire_payload, flat, grid_payload, run_payload
from optimizer.response import GridContext, decode, empty_schedule, suppression_schedule
from optimizer.runner import METHODS, run

from .build_demo import MINUTES_PER_STEP, P_BASE, SEEDS, STEPS
from .standin_fire import simulate, wind_strength_from_speed
from .synthetic_park import build_park

PARK = build_park()
CTX = GridContext(PARK.burnable, PARK.travel_minutes, minutes_per_step=MINUTES_PER_STEP)
STATIONS = [{"id": s.id, "name": s.name, "row": s.row, "col": s.col} for s in PARK.stations]
BUDGET = {"n_particles": 12, "iterations": 12, "patience": 6}
DEMO_DIR = Path(__file__).resolve().parents[2] / "frontend" / "data" / "demo"


def cache_key(ignition, wind_dir_deg, wind_speed_kmh, n_units, method) -> tuple:
    """Same key as api/main.py: a request with these values has a pre-computed answer."""
    units = 0 if method == "none" else int(n_units)
    return (int(ignition[0]), int(ignition[1]), round(float(wind_dir_deg) % 360, 1),
            round(float(wind_speed_kmh), 1), units, method)


def load_scenarios(folder: Path):
    index_file = folder / "scenarios.json"
    if not index_file.exists():
        return [], {}, {}
    index = json.loads(index_file.read_text(encoding="utf-8"))["scenarios"]
    files, runs = {}, {}
    for meta in index:
        data = json.loads((folder / meta["file"]).read_text(encoding="utf-8"))
        files[meta["id"]] = data
        for method, result in data["runs"].items():
            runs[cache_key(data["ignition"], data["wind_dir_deg"], data["wind_speed_kmh"], data["n_units"], method)] = result
    return index, files, runs


SCENARIO_INDEX, SCENARIO_FILES, PRECOMPUTED = load_scenarios(DEMO_DIR)


def scenario_from(req: dict) -> dict:
    r, c = (int(v) for v in req["ignition"])
    if not (0 <= r < PARK.rows and 0 <= c < PARK.cols):
        raise ValueError("ignition outside the grid")
    return {"burnable": PARK.burnable, "risk": PARK.risk, "ignition": (r, c),
            "wind_dir_deg": float(req.get("wind_dir_deg", 0.0)),
            "wind_strength": wind_strength_from_speed(float(req.get("wind_speed_kmh", 20.0))),
            "p_base": P_BASE, "steps": STEPS}


def handle_simulate(req: dict) -> dict:
    sc = scenario_from(req)
    hit = PRECOMPUTED.get(cache_key(sc["ignition"], req.get("wind_dir_deg", 0.0), req.get("wind_speed_kmh", 20.0), 0, "none"))
    if hit:
        return hit
    out = fire_payload(simulate(sc, empty_schedule(CTX), SEEDS[0], record=True), STEPS, MINUTES_PER_STEP)
    out["mean_burned_cells"] = float(np.mean([simulate(sc, empty_schedule(CTX), s).sum() for s in SEEDS]))
    return out


def handle_optimize(req: dict) -> dict:
    method = req.get("method", "pso")
    if method not in METHODS or method == "none":
        raise ValueError(f"method must be one of {[m for m in METHODS if m != 'none']}")
    sc = scenario_from(req)
    n_units = int(req.get("n_units", 4))
    hit = PRECOMPUTED.get(cache_key(sc["ignition"], req.get("wind_dir_deg", 0.0), req.get("wind_speed_kmh", 20.0), n_units, method))
    if hit:
        return hit
    row = run(method, sc, CTX, simulate, n_units=n_units, seed=0, fitness_kwargs={"seeds": SEEDS},
              optimiser_kwargs=BUDGET if method in ("pso", "gwo") else None)
    plan = decode(np.asarray(row["cells"], dtype=float).ravel(), CTX)
    fire = fire_payload(simulate(sc, suppression_schedule(plan, CTX), SEEDS[0], record=True), STEPS, MINUTES_PER_STEP)
    cells = plan.cells.tolist()
    routes = [{"unit": u + 1, **PARK.route(r, c)} for u, (r, c) in enumerate(cells)]
    return run_payload(row, fire, [PARK.travel_minutes[r, c] for r, c in cells], routes)


def handle_routes(req: dict) -> dict:
    cells = req.get("cells")
    if not isinstance(cells, list) or not 1 <= len(cells) <= 10:
        raise ValueError("cells must be a list of 1 to 10 [row, col] pairs")
    out = []
    for u, cell in enumerate(cells):
        r, c = (int(v) for v in cell)
        if not (0 <= r < PARK.rows and 0 <= c < PARK.cols):
            raise ValueError(f"cell {[r, c]} is outside the {PARK.rows} x {PARK.cols} grid")
        if not np.isfinite(PARK.travel_minutes[r, c]):
            raise ValueError(f"cell {[r, c]} cannot be reached by a crew")
        out.append({"unit": u + 1, **PARK.route(r, c)})
    return {"routes": out}


class Handler(BaseHTTPRequestHandler):
    def _send(self, status: int, body: dict) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()
        self.wfile.write(data)

    def do_OPTIONS(self):  # CORS preflight for POST with JSON
        self._send(204, {})

    def do_GET(self):
        if self.path == "/api/health":
            return self._send(200, {"status": "ok"})
        if self.path == "/api/grid":
            return self._send(200, grid_payload(PARK.burnable, PARK.risk, PARK.travel_minutes, PARK.bounds,
                                                PARK.cell_m, MINUTES_PER_STEP, STATIONS))
        if self.path == "/api/risk-map":
            south, west, north, east = PARK.bounds
            return self._send(200, {"rows": PARK.rows, "cols": PARK.cols, "bounds": [[south, west], [north, east]],
                                    "risk": flat(PARK.risk, 3)})
        if self.path == "/api/scenarios":
            return self._send(200, {"scenarios": SCENARIO_INDEX})
        if self.path.startswith("/api/scenarios/"):
            data = SCENARIO_FILES.get(self.path.rsplit("/", 1)[1])
            return self._send(200, data) if data else self._send(404, {"error": "unknown scenario"})
        self._send(404, {"error": "not found"})

    def do_POST(self):
        routes = {"/api/simulate": handle_simulate, "/api/optimize": handle_optimize, "/api/routes": handle_routes}
        if self.path not in routes:
            return self._send(404, {"error": "not found"})
        try:
            length = int(self.headers.get("Content-Length", 0))
            req = json.loads(self.rfile.read(length) or b"{}")
            self._send(200, routes[self.path](req))
        except (ValueError, KeyError, TypeError) as err:
            self._send(400, {"error": str(err)})


def main(port: int = 8001) -> None:
    print(f"mock API on http://localhost:{port}/api  (Ctrl+C to stop)")
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
