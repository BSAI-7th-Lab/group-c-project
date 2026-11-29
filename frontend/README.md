# Frontend

Leaflet web dashboard for the Margalla Wildfire Planner. Plain HTML, CSS and JavaScript modules, with no build step.

```bash
python -m http.server 8000     # run inside this folder, then open http://localhost:8000
```

Opening `index.html` straight from the file system does not work, because browsers block JavaScript modules on `file://`. Serve the folder as above.

## What it does

1. **Risk layer:** the fire-risk map is drawn over the topographic map. You can switch it off and change its opacity.
2. **Ignition and wind:** click the map to set where the fire starts. Set the wind direction (the direction it blows toward) and speed. The compass at the top right shows them.
3. **Simulate fire:** shows how the fire spreads with no response, as an animation you can play, pause and scrub.
4. **Plan response:** runs PSO, GWO, greedy or random placement. The map then shows:
   - each unit with its 3 x 3 suppressed block
   - the crew route from its station
   - the unit's arrival time
   - the fire spreading with the units in place
5. **Results:** a table of the plan's units, a burned-area chart for every method (with the % change against no response), and PSO vs GWO convergence.

## Data sources

| Mode | When | What works |
|---|---|---|
| Demo data | default; or the API is not reachable | 16 pre-computed scenarios (5 ignition points × 4 wind directions, minus fires that die out by themselves). A click snaps to the nearest scenario point (dashed circles). |
| Live API | `API_BASE` in `js/config.js`, or `?api=<url>` in the page URL | Any ignition cell, any wind, 3–5 units, every method |

The demo data is a **synthetic** grid with a stand-in fire model. It is labelled "Demo data (synthetic)" in the top bar. The unit plans in it come from the project's real optimizer code. To rebuild it, run `python -m demo.build_demo` in `backend/`.

To try live mode before the FastAPI app (GC-33) is ready, run `python -m demo.mock_api` in `backend/`, then open `http://localhost:8000/?api=http://localhost:8001/api`.

The endpoints and JSON shapes are listed in the main README under *Interfaces between modules* and documented in `backend/optimizer/export.py`.

## Files

| File | Purpose |
|---|---|
| `index.html` | Page layout: map plus control panel |
| `css/style.css` | Styles (to be aligned with the Figma style guide, GC-17) |
| `js/config.js` | API address, demo data path, colours, labels |
| `js/app.js` | The dashboard: layers, controls, animation, results |
| `js/map.js` | Base map, topographic tiles, park boundary |
| `js/grid.js` | Grid ↔ map coordinates, fire states, risk colours (no DOM, unit-tested) |
| `js/data.js` | Demo and API data sources with the same interface |
| `js/charts.js` | Small SVG bar and line charts |
| `tests/grid.test.mjs` | Unit tests: `node --test "frontend/tests/*.test.mjs"` |
| `data/demo/` | Generated demo data (`grid.json`, `scenarios.json`, `scenario_*.json`) |
| `data/park_boundary.geojson` | Park outline from the GIS step (GC-10), not yet added; the map works without it |
