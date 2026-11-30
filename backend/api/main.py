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
"""

from __future__ import annotations

import numpy as np
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from demo.synthetic_park import build_park
from firemodel.ca import simulate
from optimizer.export import fire_payload, grid_payload, run_payload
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


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/api/grid")
def grid() -> dict:
    return grid_payload(PARK.burnable, PARK.risk, PARK.travel_minutes, PARK.bounds, PARK.cell_m,
                        MINUTES_PER_STEP, STATIONS)


@app.get("/api/scenarios")
def scenarios() -> dict:
    return {"scenarios": []}          # pre-computed scenarios come with GC-31 / GC-34


@app.post("/api/simulate")
def simulate_fire(req: FireRequest) -> dict:
    sc = scenario_from(req)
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
    row = run(req.method, sc, CTX, simulate, n_units=req.n_units, seed=0, fitness_kwargs={"seeds": SEEDS},
              optimiser_kwargs=BUDGET if req.method in ("pso", "gwo") else None)
    plan = decode(np.asarray(row["cells"], dtype=float).ravel(), CTX)
    fire = fire_payload(simulate(sc, suppression_schedule(plan, CTX), SEEDS[0], record=True), STEPS, MINUTES_PER_STEP)
    cells = plan.cells.tolist()
    routes = [{"unit": u + 1, **PARK.route(r, c)} for u, (r, c) in enumerate(cells)]
    return run_payload(row, fire, [PARK.travel_minutes[r, c] for r, c in cells], routes)
