# Frontend

Leaflet web dashboard for the Margalla Wildfire Planner. Plain HTML, CSS and JavaScript modules, with no build step.

```bash
python -m http.server 8000     # run inside this folder, then open http://localhost:8000
```

Opening `index.html` straight from the file system does not work, because browsers block JavaScript modules on `file://`. Serve the folder as above.

## What it does

1. **Risk layer:** the fire-risk map is drawn over the topographic map. You can switch it off and change its opacity.
2. **Ignition and wind:** choose a pre-computed scenario, or click the map to set where the fire starts. Set the wind direction (the direction it blows toward) and speed. The compass at the top right shows them.
3. **Simulate fire:** shows how the fire spreads with no response, as an animation you can play, pause and scrub.
4. **Plan response:** runs PSO, GWO, greedy or random placement. The map then shows:
   - each unit with its 3 x 3 suppressed block
   - the crew route from its station: with the real park data these are Abdullah's ACO routes along the OSM roads and trails (solid lines), planned to keep clear of that run's fire; on the synthetic grid they are grid shortest paths (dashed)
   - the unit's arrival time
   - the fire spreading with the units in place
5. **What to do:** the plan as plain steps at the top of the results. It names the side the wind pushes the fire toward, then lists the crews in the order they start work, each with its station, arrival time and where it works (ahead of the fire on the downwind side, on a flank, or behind it, with the direction and distance from where the fire started). It compares each arrival with when the no-response fire would reach that spot. The first crew whose spot the fire reaches is marked **Start here**, also on the map; crews whose spot this simulated fire never reaches are marked **Standby**. It ends with the expected burned area against no response.
6. **Results:** a table of the plan's units (station, arrival time and, for ACO routes, the route time and its gap to the shortest road route), a burned-area chart for every method (with the % change against no response), and PSO vs GWO convergence.

## Data sources

The dashboard first tries the FastAPI backend at `http://localhost:8001/api` (`API_BASE` in `js/config.js`). If that server isn't running, it quietly switches to the demo data. The top bar always shows which source is in use.

```bash
cd backend && uvicorn api.main:app --port 8001     # terminal 1: the API (GC-33)
cd frontend && python -m http.server 8000           # terminal 2: open http://localhost:8000
```

| Mode | When | What works |
|---|---|---|
| Live API | The FastAPI server answers (default), or `?api=<url>` points at another server | Runs on the **synthetic test park**, not the real grid. Any ignition cell, any wind, 3–5 units, every method. The **Pre-computed scenario** menu lists Zain's 15 scenarios (GC-34); choosing one loads all five methods from file at once, which makes it the safe path when showing the live API. |
| Real park, pre-computed (GC-44) | The API is not running, or `?demo` is in the URL, and `data/park/` exists | The 15 + 5 real scenarios (GC-31) on the real 100 m grid, with the cellular-automaton fire model and ACO crew routes. A click snaps to the nearest scenario point. Badge: "Pre-computed · real park grid". |
| Demo data | No API and no `data/park/`, or `?demo&data=demo` in the URL | 16 pre-computed scenarios on a synthetic grid. A click snaps to the nearest scenario point (dashed circles). |

The demo data is a **synthetic** grid with a stand-in fire model. It is labelled "Demo data (synthetic)" in the top bar. The unit plans in it come from the project's real optimizer code. To rebuild it, run `python -m demo.build_demo` in `backend/`.

### Building the real park data (GC-44, GC-46)

Needs Khubaib's GIS outputs in `backend/data/` (`grid/`, `stations.json`, `osm_overpass.json`,
`scenarios_real.json`), Zain's fire model (`firemodel/ca.py`) and Abdullah's router (`routing/`):

```bash
cd backend
python -m demo.build_demo --grid data/grid --scenarios data/scenarios_real.json \
    --fire ca --router routing.router:demo_router --out ../frontend/data/park      # about 40 minutes
```

Copy Khubaib's park outline to `frontend/data/park_boundary.geojson` so the map draws it.
The dashboard then opens on the real park by itself; `?demo&data=demo` still shows the synthetic grid.

`python -m demo.mock_api` in `backend/` starts a small mock with the same endpoints as the FastAPI app, for testing without it.

The endpoints and JSON shapes are listed in the main README under *Interfaces between modules* and documented in `backend/optimizer/export.py`.

## Files

| File | Purpose |
|---|---|
| `index.html` | Page layout: map plus control panel |
| `css/style.css` | Styles (to be aligned with the Figma style guide, GC-17) |
| `js/config.js` | API address, demo data path, colours, labels |
| `js/app.js` | The dashboard: layers, controls, animation, results |
| `js/map.js` | Base map, topographic tiles, park boundary |
| `js/grid.js` | Grid ↔ map coordinates, fire states, risk colours, action-plan steps (no DOM, unit-tested) |
| `js/data.js` | Demo and API data sources with the same interface |
| `js/charts.js` | Small SVG bar and line charts |
| `tests/grid.test.mjs` | Unit tests: `node --test "frontend/tests/*.test.mjs"` |
| `data/demo/` | Generated demo data on the synthetic grid (`grid.json`, `scenarios.json`, `scenario_*.json`) |
| `data/park/` | The same files on the real park grid (GC-44), built as above; used first when present |
| `data/park_boundary.geojson` | Park outline from the GIS step (OSM relation 5755518); the map works without it |
| `DEMO_CHECKLIST.md` | Steps for the final demo and the rehearsal (GC-46) |

## Troubleshooting

| What you see | Fix |
|---|---|
| Blank map, panel stuck on "Loading the grid…" or a "map library did not load" box | The browser blocked `vendor/leaflet-1.9.4/leaflet.js` because its bytes changed (usually Git converting line endings on Windows). `.gitattributes` now stops this for new checkouts. To repair an old one, delete the file and run `git -c core.autocrlf=false checkout -- frontend/vendor` from the repository root. |
| Old screens or a missing feature after a `git pull` | The browser kept the old JavaScript. Reload with **Ctrl + Shift + R**. |
| `PermissionError: [WinError 10013]` when starting the server | Another program is using port 8000. Use another port, e.g. `python -m http.server 8765`, and open http://localhost:8765. |
