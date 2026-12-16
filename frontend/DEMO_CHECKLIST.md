# Final demo: build and rehearsal checklist (GC-46)

This goes with Qasim's presenter script (`docs/presentation/demo_script.md`, GC-42). Mustafa drives the dashboard; Zain runs the API.

## 1. The day before

- [ ] Merge the open branches, then put Khubaib's GIS outputs in `backend/data/` and the park outline in `frontend/data/park_boundary.geojson`. The list of files is in `frontend/README.md`.
- [ ] Build the real-park data. It takes about 40 minutes on a laptop:
  `cd backend && python -m demo.build_demo --grid data/grid --scenarios data/scenarios_real.json --fire ca --router routing.router:demo_router --out ../frontend/data/park`
- [ ] Run the tests: `cd backend && python -m pytest -q` and `node --test "frontend/tests/*.test.mjs"`.
- [ ] Open every scenario from the **Pre-computed scenario** menu (15 plus the 5 wind-change ones). For each one, press **Simulate fire** and **Plan response** with PSO and check that:
  - [ ] the fire starts at the red ignition marker and spreads with the wind arrow
  - [ ] the four units sit near the fire, and each crew route (solid line) runs from a fire station along roads and trails to its unit
  - [ ] the units table shows the station, the arrival time and "ACO … vs shortest"
  - [ ] **What to do** lists the four crews, with **Start here** on the first one (or **Standby** on crews the fire never reaches), and the **Start** tag on the map is at the same unit
  - [ ] the bar chart shows all five methods
- [ ] Take the report screenshots (GC-40): the risk map, a fire with no response, the PSO plan with routes, the results panel, and one wind-change scenario.

## 2. On the presentation PC

- [ ] `cd backend && uvicorn api.main:app --port 8001` (Zain)
- [ ] `cd frontend && python -m http.server 8000`
- [ ] **Tab 1:** `http://localhost:8000/?api=http://localhost:8001/api`. The badge says "Live API". This is the synthetic test park, so use Tab 2 to show the real one.
- [ ] **Tab 2:** `http://localhost:8000/?demo`. The badge says "Pre-computed · real park grid". Use this tab for the main demo; it also works if the API fails.
- [ ] **Tab 3:** `http://localhost:8000/?demo&data=demo`, the synthetic grid. Use it only if the real data is missing.
- [ ] Leaflet is served from `vendor/`, so the page works offline. Only the background map tiles need the internet, and the risk map, fire, units and routes still show without them.
- [ ] Browser zoom at 100 %, window maximised, side panel fully visible.

## 3. Rehearsal with Zain (GC-34)

- [ ] Run through the demo once on the live API and once on the fallback tab, and time it (target 2:00).
- [ ] Choose the scenario to show and write its id on the script, e.g. the highest-risk ignition point with moderate wind.
- [ ] Practise the switch: stop the API in the middle of the demo, go to tab 2 and carry on.
- [ ] Show one wind-change scenario if there is time: the picker labels it "turns to …° after 50 min".
- [ ] Agree who answers questions on routes (Abdullah), the risk map (Khubaib), and the fire model and API (Zain).
