"""FastAPI backend for the dashboard (Jira GC-12, GC-33).

    cd backend
    uvicorn api.main:app --port 8001
    # http://localhost:8001/docs  (interactive API docs)

The responses follow the JSON shapes in optimizer/export.py, so the dashboard
and the Postman collection (postman/) work against this server unchanged.

For now the API runs on the synthetic demo grid (demo/synthetic_park.py) with
the real cellular-automaton fire model (firemodel/ca.py). The demo grid is
flat, so slope plays no part yet. The real 100 m park grid (GC-10/GC-11), the
learned risk map (GC-21) and the ACO routes (GC-27) replace it when they are ready;
the crew routes are the demo grid's shortest paths until then.

Pre-computed scenarios (GC-34) live in data/scenarios/, written by
`python -m experiments.precompute_scenarios`. A request that matches one of them
is answered from the file at once, so nothing waits during the live demo.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from demo.synthetic_park import build_park
from firemodel.ca import simulate
from optimizer.export import fire_payload, flat, grid_payload, run_payload
from optimizer.response import GridContext, decode, empty_schedule, suppression_schedule
from optimizer.runner import METHODS, run

MINUTES_PER_STEP = 5.0
STEPS = 30
SEEDS = (11, 22)                                     # common fire seeds for every request
BUDGET = {"n_particles": 12, "iterations": 12, "patience": 6}   # keeps /optimize to a few seconds

PARK = build_park()
CTX = GridContext(PARK.burnable, PARK.travel_minutes, minutes_per_step=MINUTES_PER_STEP)
STATIONS = [{"id": s.id, "name": s.name, "row": s.row, "col": s.col} for s in PARK.stations]

app = FastAPI(title="Margalla Wildfire API", version="0.1.0")
# The dashboard is served from another port, so the browser needs CORS. No cookies are used.
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET", "POST"], allow_headers=["Content-Type"])


class FireRequest(BaseModel):
    ignition: tuple[int, int]
    wind_dir_deg: float = Field(0.0, allow_inf_nan=False)
    wind_speed_kmh: float = Field(20.0, ge=0, le=150, allow_inf_nan=False)


class OptimizeRequest(FireRequest):
    n_units: int = Field(4, ge=1, le=10)
    method: str = "pso"


class RoutesRequest(BaseModel):
    cells: list[tuple[int, int]] = Field(min_length=1, max_length=10)


@app.exception_handler(RequestValidationError)
async def bad_request(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Invalid input is a 400 with a short reason (the request body is not echoed back)."""
    reasons = ["/".join(str(p) for p in e["loc"][1:]) + ": " + e["msg"] for e in exc.errors()]
    return JSONResponse(status_code=400, content={"error": "; ".join(reasons)})


@app.exception_handler(HTTPException)
async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"error": exc.detail})


def scenario_from(req: FireRequest) -> dict:
    r, c = req.ignition
    if not (0 <= r < PARK.rows and 0 <= c < PARK.cols):
        raise HTTPException(400, f"ignition must be inside the {PARK.rows} x {PARK.cols} grid")
    return {"burnable": PARK.burnable, "ignition": (r, c), "wind_dir_deg": req.wind_dir_deg,
            "wind_speed_kmh": req.wind_speed_kmh, "cell_m": PARK.cell_m, "steps": STEPS}


def route_for(cells) -> list[dict]:
    return [{"unit": u + 1, **PARK.route(int(r), int(c))} for u, (r, c) in enumerate(cells)]


def run_result(sc: dict, method: str, n_units: int, budget: dict = BUDGET) -> dict:
    """One method on one scenario, in the dashboard's run shape (optimizer/export.py)."""
    row = run(method, sc, CTX, simulate, n_units=n_units, seed=0, fitness_kwargs={"seeds": SEEDS},
              optimiser_kwargs=budget if method in ("pso", "gwo") else None)
    if method == "none":
        schedule, cells = empty_schedule(CTX), []
    else:
        plan = decode(np.asarray(row["cells"], dtype=float).ravel(), CTX)
        schedule, cells = suppression_schedule(plan, CTX), plan.cells.tolist()
    fire = fire_payload(simulate(sc, schedule, SEEDS[0], record=True), STEPS, MINUTES_PER_STEP)
    return run_payload(row, fire, [PARK.travel_minutes[r, c] for r, c in cells], route_for(cells))


def cache_key(ignition, wind_dir_deg: float, wind_speed_kmh: float, n_units: int, method: str) -> tuple:
    units = 0 if method == "none" else int(n_units)
    return (int(ignition[0]), int(ignition[1]), round(float(wind_dir_deg) % 360, 1),
            round(float(wind_speed_kmh), 1), units, method)


def load_scenarios(folder: Path) -> tuple[list[dict], dict, dict]:
    """Index, files by id and runs by cache key of the pre-computed scenarios (empty if none)."""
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


SCENARIO_DIR = Path(__file__).resolve().parents[1] / "data" / "scenarios"
SCENARIO_INDEX, SCENARIO_FILES, PRECOMPUTED = load_scenarios(SCENARIO_DIR)


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/api/grid")
def grid() -> dict:
    return grid_payload(PARK.burnable, PARK.risk, PARK.travel_minutes, PARK.bounds, PARK.cell_m,
                        MINUTES_PER_STEP, STATIONS)


@app.get("/api/risk-map")
def risk_map() -> dict:
    return {"rows": PARK.rows, "cols": PARK.cols, "bounds": grid()["bounds"], "risk": flat(PARK.risk, 3)}


@app.get("/api/scenarios")
def scenarios() -> dict:
    return {"scenarios": SCENARIO_INDEX}


@app.get("/api/scenarios/{scenario_id}")
def scenario(scenario_id: str) -> dict:
    if scenario_id not in SCENARIO_FILES:
        raise HTTPException(404, "unknown scenario")
    return SCENARIO_FILES[scenario_id]


@app.post("/api/simulate")
def simulate_fire(req: FireRequest) -> dict:
    sc = scenario_from(req)
    hit = PRECOMPUTED.get(cache_key(req.ignition, req.wind_dir_deg, req.wind_speed_kmh, 0, "none"))
    if hit:
        return hit
    no_units = empty_schedule(CTX)
    out = fire_payload(simulate(sc, no_units, SEEDS[0], record=True), STEPS, MINUTES_PER_STEP)
    out["mean_burned_cells"] = float(np.mean([simulate(sc, no_units, s).sum() for s in SEEDS]))
    return out


@app.post("/api/optimize")
def optimize(req: OptimizeRequest) -> dict:
    allowed = [m for m in METHODS if m != "none"]
    if req.method not in allowed:
        raise HTTPException(400, f"method must be one of {allowed}")
    sc = scenario_from(req)
    hit = PRECOMPUTED.get(cache_key(req.ignition, req.wind_dir_deg, req.wind_speed_kmh, req.n_units, req.method))
    return hit or run_result(sc, req.method, req.n_units)


@app.post("/api/routes")
def routes(req: RoutesRequest) -> dict:
    """Crew routes from the nearest station to each unit cell (shortest paths until ACO, GC-27)."""
    for r, c in req.cells:
        if not (0 <= r < PARK.rows and 0 <= c < PARK.cols):
            raise HTTPException(400, f"cell {[r, c]} is outside the {PARK.rows} x {PARK.cols} grid")
        if not np.isfinite(PARK.travel_minutes[r, c]):
            raise HTTPException(400, f"cell {[r, c]} cannot be reached by a crew")
    return {"routes": route_for(req.cells)}
