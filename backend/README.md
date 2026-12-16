# Backend

Python code for the swarm modules, the fire model and the API.

| Folder / file | What it holds | Jira |
|---|---|---|
| `firemodel/ca.py` | Cellular-automaton fire-spread model (Alexandridis et al. 2008): five cell states, wind and slope, suppression, simulates only the window the fire can reach | GC-13, GC-14 |
| `firemodel/calibration.py` | PSO calibration of (p_h, a, c1, c2) against a recorded fire (1 − Dice), and the comparison on a second fire | GC-23, GC-24 |
| `park_grid.py` | Shared loader for the 100 m park grid (`meta.json` + `.npy` layers) and a fire scenario from it | GC-12, GC-14 |
| `api/main.py` | FastAPI app: `/api/health`, `/api/grid`, `/api/risk-map`, `/api/scenarios` (+ `/{id}`), `/api/simulate`, `/api/optimize`, `/api/routes`; answers pre-computed scenarios at once | GC-12, GC-33, GC-34 |
| `experiments/time_fire_model.py` | Times one simulation and estimates the cost of the full experiments | GC-14 |
| `experiments/calibrate_fire.py` | Calibrates on a recorded FIRMS fire and validates on a second one, results to `experiments/results/` | GC-23, GC-24 |
| `experiments/precompute_scenarios.py` | Pre-computes 15 scenarios (5 ignition points x 3 winds, all five methods) into `data/scenarios/` | GC-34 |
| `optimizer/` | Response optimisation: plan decode/repair, fitness, PSO, GWO, baselines, `run()`, wind-change re-planning, JSON export for the dashboard | GC-16, GC-25, GC-26, GC-35 |
| `demo/` | Stand-in fire model, synthetic grid, demo-data builder, mock API (for the dashboard until the real layers land) | GC-36, GC-37 |
| `tests/` | pytest suite | GC-30 |

Coming next: `risk/` (GC-21), `routing/` (GC-27), more of `experiments/` (GC-38).

```bash
pip install -r requirements.txt
python -m pytest -q

uvicorn api.main:app --port 8001           # FastAPI on http://localhost:8001/api, docs at /docs
python -m experiments.time_fire_model      # time one fire simulation
python -m experiments.precompute_scenarios # rebuild data/scenarios/ (about 5 minutes)
python -m experiments.calibrate_fire --help  # calibrate / validate on FIRMS fires
python -m demo.build_demo                  # rebuild frontend/data/demo/ (about 5 minutes)
python -m demo.mock_api                    # mock API on http://localhost:8001/api
```

## Fire model

```python
from firemodel.ca import simulate
from park_grid import fire_scenario, load_grid

grid = load_grid("data/grid")                          # meta.json + .npy layers from GC-10
scenario = fire_scenario(grid, ignition=(40, 120), wind_dir_deg=90, wind_speed_kmh=20, steps=30)
burned = simulate(scenario, suppress_from, seed=0)     # bool mask; record=True gives ignition steps
```

It has the same call signature as the stand-in models, so `optimizer.runner.run()` takes it unchanged.

**Grid folder expected from GC-10/GC-11:** `meta.json` with `cell_m`, `bounds` `[south, west, north, east]` and `crs`, plus `.npy` layers of one shape (row 0 = north): `elevation` (metres, needed for slope), `worldcover` (ESA class codes) or `burnable` / `non_burnable`, `travel_time`, `risk`.

**API.** It follows the JSON shapes in `optimizer/export.py`, so the dashboard (`?api=http://localhost:8001/api`) and the Postman collection run against it unchanged. It still runs on the synthetic demo grid (flat, so slope plays no part) with the real fire model, and its crew routes are grid shortest paths. The experiments and the dashboard's pre-computed scenarios use the real grid and the ACO routes; moving the API to them is future work.

**Demo from a fresh clone (GC-34).** `pip install -r requirements.txt`, `uvicorn api.main:app --port 8001`, serve `frontend/` (`python -m http.server 8090`) and open `http://localhost:8090/?api=http://localhost:8001/api`. The 15 pre-computed scenarios come back in a few milliseconds; any other ignition point or wind runs live (about 3 s for PSO).

See the main [README](../README.md) for the architecture and the interfaces between modules.
