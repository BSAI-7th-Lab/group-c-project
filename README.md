# Margalla Wildfire Planner

**Wildfire Risk Prediction and Swarm-Optimized Response Planning for Margalla Hills National Park**

Predict where fires start, simulate how they spread, and use swarm intelligence to send limited crews to the right place by the right route.

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/API-FastAPI-009688?logo=fastapi&logoColor=white)
![Leaflet](https://img.shields.io/badge/Map-Leaflet%201.9.4-199900?logo=leaflet&logoColor=white)
![Swarm algorithms](https://img.shields.io/badge/Swarm-PSO%20%7C%20GWO%20%7C%20ACO-orange)
![Tests](https://img.shields.io/badge/tests-296%20backend%20%7C%2012%20GIS%20%7C%2021%20frontend%20passing-brightgreen)

Swarm Intelligence (AIL 310) semester project · BS(AI) 7th semester · Group C · Department of Computer Science, Bahria University, Islamabad Campus · Fall 2026 · Supervisor: **Ahsan Javed**

---

## Contents

- [What it does](#what-it-does)
- [Key results](#key-results)
- [Dashboard features](#dashboard-features)
- [System architecture](#system-architecture)
- [The four swarm modules](#the-four-swarm-modules)
- [How a response plan is found](#how-a-response-plan-is-found)
- [Tech stack](#tech-stack)
- [Repository structure](#repository-structure)
- [Getting started](#getting-started)
- [Reproducing the results](#reproducing-the-results)
- [API endpoints](#api-endpoints)
- [Testing](#testing)
- [Documentation](#documentation)
- [Team and roles](#team-and-roles)
- [Data sources and acknowledgements](#data-sources-and-acknowledgements)
- [References](#references)

---

## What it does

Almost every year, mainly in the dry pre-monsoon months, forest fires damage Margalla Hills National Park. Most of the park can only be reached on foot. Crews therefore arrive late, and dispatch decisions are made quickly and from experience.

The Margalla Wildfire Planner is a decision-support system that answers three questions:

| # | Question | How the system answers it |
|---|---|---|
| 1 | **Where** is a fire most likely to start? | A fire-risk map whose factor weights are learned by **PSO** from past satellite fire detections |
| 2 | **How** will a fire spread? | A cellular-automaton (CA) fire model (Alexandridis et al., 2008), with a **PSO** calibration method |
| 3 | **Where** should limited units go, and by which **route**? | **PSO** places the units (compared with **GWO** and simple baselines); **ACO** plans the crew routes |

Everything is shown on a web map. You can start a fire, set the wind, and compare the spread **with and without** the optimised response.

The risk-map, response, re-planning and route results all come from a real 100 m grid of the park (189 × 287 cells), built from free data. The dashboard shows this grid from pre-computed scenarios; the live API still runs on a small synthetic test park (see [Getting started](#getting-started)).

![Dashboard on the real park: PSO response plan with ACO crew routes](docs/report/figures/fig_dash_plan.png)

---

## Key results

All results are on the real park grid. Full details are in Chapter 5 of the [final report](docs/report/GroupC_Final_Report.docx).

| Module | Result |
|---|---|
| **Fire-risk map** (PSO weights) | AUC **0.777** on fires from 2022 onwards, against 0.570 for equal weights and 0.766 for fire history alone. Learned weights: fire history 0.79, slope 0.18, fuel 0.03 |
| **Response optimizer** (15 scenarios × 10 runs, K = 4 units) | Burned area saved against no response: **PSO 15.9%**, GWO 14.5%, greedy arc 3.3%, random 0.2%. PSO beat GWO in 10 of 15 scenarios (Wilcoxon p = 0.026) and every baseline (p < 0.001) |
| **Re-planning** after a wind change (50 runs) | Warm-started PSO burned 1.9% less than keeping the plan, and was never worse |
| **Crew routes** (ACO, 30 park cells) | Median gap to Dijkstra's optimum **2.95%**; 9 of 30 routes optimal. The fire-aware cost changed 1 of 20 routes near a fire |
| **Fire model** | About 5 ms per 30-step simulation on the real grid. PSO calibration recovered known parameters on a synthetic fire but over-fitted a single real fire, so the real-grid runs use the published parameters |
| **Tests** | 296 backend, 12 GIS and 21 frontend tests pass; 13 Postman requests with 33 tests for the API |

| Burned area per method | Reduction by wind |
|---|---|
| ![Box plot of burned area per method](docs/report/figures/fig_burned_box.png) | ![Reduction by wind](docs/report/figures/fig_reduction_by_wind.png) |

---

## Dashboard features

The dashboard is a Leaflet web map. It uses the live API when it is running and falls back to pre-computed real-park data when it is not, so it also works offline. After **Plan response**, the **What to do** panel turns the optimiser's plan into plain steps: which crew starts first, when each one arrives and where it works.

| Feature | Jira / PR |
|---|---|
| Fire-risk layer with opacity control and legend | GC-36 |
| Click the map to set the ignition point; wind direction and speed with a compass | GC-36 |
| Fire-spread animation with play/pause and a time slider | GC-36 |
| Unit positions with their 3 × 3 suppressed blocks, crew routes from the stations, arrival times | GC-37 |
| Burned-area chart for every method (% change vs no response) and PSO vs GWO convergence | GC-37 |
| Real park grid, park boundary and the 20 pre-computed real-park scenarios | GC-44 |
| Live API mode with the pre-computed scenario menu | GC-45 |
| ACO crew routes along OSM roads and trails, compared with the shortest route | GC-46 |
| **What to do** panel: crews in working order, with station, arrival time, side of the fire and how early they get there; crews the simulated fire never reaches are marked **Standby** | PR #11 |
| **Start** marker on the map at the first crew to send into action | PR #11, #12 |

Colours, type, layout and map symbols follow the [dashboard style guide](docs/STYLE_GUIDE.md) (WCAG AA contrast).

---

## System architecture

```mermaid
flowchart LR
    subgraph DATA["Free data sources"]
        D1["Copernicus DEM"]
        D2["ESA WorldCover"]
        D3["OpenStreetMap"]
        D4["Open-Meteo wind"]
        D5["NASA FIRMS fires"]
    end

    GIS["GIS pipeline (Python, gis/)<br/>download, clip to park,<br/>resample to 100 m grid"]
    GRID["Grid layers<br/>slope, aspect, fuel, roads,<br/>fire history, travel time"]

    subgraph CORE["Swarm intelligence core"]
        M1["1. Fire-risk prediction<br/>weights tuned by PSO"]
        M2["2. Fire-spread model<br/>CA calibrated by PSO"]
        M3["3. Response optimizer<br/>PSO vs GWO vs baselines"]
        M4["4. Crew route planner<br/>ACO on roads and trails"]
    end

    EXP["Experiments<br/>15 scenarios x 10 runs<br/>Wilcoxon tests"]
    API["FastAPI backend"]
    WEB["Web dashboard<br/>Leaflet map"]

    DATA --> GIS --> GRID --> CORE
    M1 --> M3
    M2 <--> M3
    M3 --> M4
    CORE --> EXP
    CORE <--> API <--> WEB
```

---

## The four swarm modules

| Module | Algorithm | What a particle / ant represents | Fitness (what is optimised) | Owner |
|---|---|---|---|---|
| **1. Fire-risk prediction** | PSO | 6 factor weights: fire history, fuel, slope, aspect, distance to roads, distance to settlements | Maximise AUC on 2017–2021 fires (history from 2012–2016), tested on 2022 onwards | Khubaib |
| **2. Fire-spread model** | PSO calibration | 4 model parameters (p_h, a, c₁, c₂) | Minimise 1 − Dice overlap with a recorded fire | Zain |
| **3. Response optimizer** | PSO (vs GWO and 3 baselines) | Target cells of K = 3–5 units | Minimise mean burned area + λ·travel time + penalty | Mustafa |
| **4. Crew route planner** | ACO, MAX-MIN (vs Dijkstra) | One route from a fire station to a unit on the OSM road and trail graph | Minimise travel time (slower on slopes) + extra cost near the spreading fire | Abdullah |

**Key formulas**

```text
Risk index        R(i) = Σ w_k · f_k(i),          w_k ≥ 0,  Σ w_k = 1
Fire spread       P_burn = p_h (1 + p_veg)(1 + p_den) · p_w · p_s      (Alexandridis et al., 2008)
Calibration       F_cal = 1 − 2|B ∩ H| / (|B| + |H|)
Response fitness  F(x) = (1/S) Σ_s B_s(x) + λ·D(x) + P(x)
PSO               v ← w·v + c1·r1·(pbest − x) + c2·r2·(gbest − x),   x ← x + v
ACO               p_ij ∝ τ_ij^α · η_ij^β,  η = 1 / (edge time + straight-line time to target)
                  τ ← (1 − ρ)·τ + Δτ_best,  τ_min ≤ τ ≤ τ_max
```

---

## How a response plan is found

Each PSO particle is a complete response plan `x = (r1, c1, …, rK, cK)`. Every time a plan is scored, the fire is simulated with that plan applied.

```mermaid
flowchart TD
    A(["Fire scenario:<br/>ignition, wind, K units"]) --> B["Initialise swarm:<br/>30 random plans"]
    B --> C["Decode and repair:<br/>round to cells, move invalid<br/>cells to nearest valid one"]
    C --> D["Build suppression schedule:<br/>3x3 block per unit from<br/>its arrival time"]
    D --> E["Simulate the fire<br/>on the same S = 3 seeds"]
    E --> F["Fitness F(x) = burned area<br/>+ travel time + penalty"]
    F --> G["Update pbest and gbest"]
    G --> H{"Stop?<br/>60 iterations or<br/>15 without improvement"}
    H -- No --> I["Move particles:<br/>new velocity and position"]
    I --> C
    H -- Yes --> J[["Best plan: unit positions"]]
    J --> K{"Wind changes<br/>during the fire?"}
    K -- Yes --> L["Re-plan units not yet<br/>arrived (warm-start PSO)"]
    L --> C
    K -- No --> M["ACO plans crew routes"]
    M --> N(["Output: unit positions<br/>and crew routes"])
```

**Algorithm settings**

| Setting | Value |
|---|---|
| PSO | 30 particles · 60 iterations · c₁ = c₂ = 2.0 · inertia w 0.9 → 0.4 · velocity limit 20% of the grid · stop after 15 iterations without improvement |
| ACO | 20 ants · 100 iterations · α = 1 · β = 2 · ρ = 0.1 · MAX-MIN pheromone limits · goal-directed heuristic |
| Experiments | PSO and GWO with an equal, smaller budget (20 particles or wolves, 30 iterations, stop after 10 without improvement); the 300 optimiser runs take about 80 minutes on 2 cores |
| Re-planning | Units already working stay. Units still on the way are re-planned with PSO, warm-started from the current plan (so it can never be worse), about two thirds jittered best positions from the first run, and random plans |

**Evaluation**

```mermaid
flowchart LR
    S["5 high-risk<br/>ignition points"] --> X["x 3 real fire-day winds<br/>6.2, 8.3, 12.6 km/h"]
    X --> SC["15 scenarios"]
    SC --> R["PSO, GWO, random: 10 runs<br/>greedy, no response: 1 run"]
    R --> M["Burned area, % reduction,<br/>convergence, run time"]
    M --> W["Wilcoxon<br/>signed-rank tests"]
```

---

## Tech stack

| Layer | Tools |
|---|---|
| Core algorithms | Python 3.10+, NumPy, SciPy (PSO, GWO, ACO and the fire model written from scratch) |
| GIS pipeline | rasterio, imagecodecs, Copernicus DEM, ESA WorldCover, OpenStreetMap (Overpass), Open-Meteo, NASA FIRMS |
| Backend API | FastAPI, Uvicorn |
| Frontend | HTML, CSS, vanilla JavaScript, Leaflet 1.9.4 (vendored, works offline) |
| Testing | pytest, Node 18+ test runner, Postman / Newman |
| Project management | Jira (project key GC, 3 sprints), GitHub with a protected `main` (pull request + 1 approving review) |

---

## Repository structure

```text
group-c-project/
├── gis/                  # Module 1 + data (Khubaib): download, 100 m grid, travel time,
│   │                     #   risk factors, PSO risk weights, scenario set -> gis/out/
│   └── tests/            # GIS pipeline tests (12)
├── backend/
│   ├── data/             # real 100 m grid, stations, OSM roads, 20 scenarios
│   ├── firemodel/        # Module 2 - cellular-automaton fire model and PSO calibration
│   ├── optimizer/        # Module 3 - response.py, fitness.py, pso.py, gwo.py, baselines.py,
│   │                     #   replan.py, runner.py, export.py (API contract)
│   ├── routing/          # Module 4 - road graph, ACO, fire-aware cost, router
│   ├── experiments/      # real-grid experiments, statistics, sensitivity, calibration, timing
│   ├── api/              # FastAPI app
│   ├── demo/             # synthetic test park, dashboard data builder, mock API
│   └── tests/            # pytest suite (296 tests)
├── frontend/
│   ├── index.html        # dashboard page
│   ├── css/ js/ vendor/  # styles, app code, offline Leaflet
│   ├── tests/            # Node unit tests (21)
│   └── data/             # park/ (real park, pre-computed), demo/ (synthetic), park boundary
├── postman/              # Postman collection + environments (API tests)
├── docs/                 # style guide, final report, presentation and demo script
└── README.md
```

> Large raw data (DEM, land cover, FIRMS downloads) is **not** stored in Git. Only small processed layers are in the repo.

---

## Getting started

**Requirements:** Python 3.10+, Node 18+ (only for the frontend tests), a modern browser.

```bash
git clone https://github.com/BSAI-7th-Lab/group-c-project.git
cd group-c-project
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r backend/requirements.txt
```

**Start the API** (http://localhost:8001/api, interactive docs at `/docs`):

```bash
cd backend
uvicorn api.main:app --port 8001
```

**Open the dashboard:**

```bash
cd frontend
python -m http.server 8000
# open http://localhost:8000
```

The badge at the top right shows which data you are looking at:

| Open | Badge | What you get |
|---|---|---|
| `http://localhost:8000/?demo` | Pre-computed · real park grid | The **real park**: 20 scenarios with ACO crew routes. The API is not needed. **Use this for demos.** |
| `http://localhost:8000` with the API running | Live API | Any ignition point, wind and 3–5 units, computed on request. It runs on a **synthetic test park** (50 × 139 cells of 200 m) with shortest-path routes, not on the real grid. |
| `http://localhost:8000` without the API | Pre-computed · real park grid | The same as `?demo` |
| `http://localhost:8000/?demo&data=demo` | Demo data (synthetic) | Pre-computed synthetic demo data |

**Try it:** open `?demo`, choose `i3_moderate`, press **Simulate fire**, then **Plan response**, and read **What to do** in the results.

**Call the optimizer from Python:**

```python
from optimizer.response import GridContext
from optimizer.runner import run

ctx = GridContext(burnable=burnable_grid, travel_time=travel_minutes, minutes_per_step=5.0)
scenario = {"ignition": (120, 85), "wind_dir_deg": 135}   # wind blows TOWARD 135°
result = run("pso", scenario, ctx, fire_model, n_units=4, seed=0)
print(result["burned_cells"], result["cells"], result["runtime_s"])
```

`method` can be `"pso"`, `"gwo"`, `"greedy"`, `"random"` or `"none"`. Re-planning after a wind change is `optimizer.replan.run_wind_change(...)`.

---

## Reproducing the results

```bash
cd gis
python download_data.py && python run_pipeline.py && python make_figures.py   # grid, risk map, scenarios
cd ../backend
python -m routing.compare_aco_dijkstra      # ACO vs Dijkstra and fire-aware routes
python -m experiments.run_experiments       # 15 scenarios x 10 runs, about 80 min on 2 cores
python -m experiments.stats                 # tables, Wilcoxon tests, figures
python -m experiments.sensitivity           # K = 2..6 units, wind x0.5 / x1.5
```

How to rebuild the dashboard's pre-computed park data is in [frontend/README.md](frontend/README.md).

---

## API endpoints

The JSON shapes are defined in `backend/optimizer/export.py`.

| Endpoint | Request | Response |
|---|---|---|
| `GET /api/health` | – | server status |
| `GET /api/grid` | – | `rows, cols, cell_m, bounds, minutes_per_step, stations, burnable[], risk[], travel_minutes[]` |
| `GET /api/risk-map` | – | the fire-risk layer |
| `GET /api/scenarios` | – | `{scenarios: [...]}` |
| `GET /api/scenarios/{id}` | – | one pre-computed scenario with all five methods |
| `POST /api/simulate` | `ignition, wind_dir_deg, wind_speed_kmh` | `steps, minutes_per_step, burned_cells, ignited` |
| `POST /api/optimize` | the same, plus `n_units, method` | the simulate fields, plus `cells, arrival_minutes, routes, history, fitness, n_evals, runtime_s` |
| `POST /api/routes` | `cells: [[row, col], ...]` | a route from the nearest station to each cell, with its minutes |

Wind direction is the direction the wind blows **toward** (0 = north, 90 = east). Invalid requests return HTTP 400.

---

## Testing

| Suite | Command | Tests |
|---|---|---|
| Backend | `cd backend && python -m pytest -q` | 296 |
| GIS | `cd gis && python -m pytest -q tests` (needs `shapely`, `rasterio`, `imagecodecs`) | 12 |
| Frontend | `node --test "frontend/tests/*.test.mjs"` | 21 |
| API (Postman) | `npx newman run postman/Margalla_Wildfire_API.postman_collection.json -e postman/FastAPI_backend.postman_environment.json` (API running) | 13 requests, 33 tests |

---

## Documentation

| Document | What is in it |
|---|---|
| [Final report](docs/report/GroupC_Final_Report.docx) | Introduction, literature review, methodology, implementation, results, conclusion, user guide ([how to open it](docs/report/README.md)) |
| [Presentation](docs/presentation/GroupC_Presentation.pptx) and [demo script](docs/presentation/demo_script.md) | 12 slides, who presents what, live-demo steps and likely questions |
| [Dashboard style guide](docs/STYLE_GUIDE.md) | Colours, type, layout, components and map symbols |
| [gis/README.md](gis/README.md) | Data download, the 100 m grid, travel time, risk factors, PSO risk weights, scenarios |
| [backend/README.md](backend/README.md) | Fire model, optimizer, API, experiments |
| [backend/routing/README.md](backend/routing/README.md) | Road graph, ACO, fire-aware routes, experiments and statistics |
| [frontend/README.md](frontend/README.md) | Dashboard features, data sources, rebuilding the real-park data |
| [postman/README.md](postman/README.md) | Running the API tests |

---

## Team and roles

| Member | Enrolment | Role |
|---|---|---|
| **Mustafa Waheed** (team lead) | 01-136232-101 | Response optimizer (PSO, GWO, baselines, re-planning), web dashboard and style guide |
| **Muhammad Zain ul Abidin** | 01-136232-075 | FastAPI backend, fire-spread model and calibration, integration |
| **Khubaib Nasir** | 01-136232-067 | Data collection, GIS preprocessing, travel-time map, fire-risk module |
| **Abdullah Khan** | 01-136232-085 | UI/UX design, ACO route planning, experiments and statistics |
| **Qasim Mustafa** | 01-136232-079 | Documentation, report, testing and presentation |

**Supervisor:** Ahsan Javed. Work ran from 28 Nov to 14 Dec 2026 in three sprints, tracked on the Group C Jira board (project key `GC`); the What to do panel was added on 16 Dec. Every change was merged into `main` through a reviewed pull request.

---

## Data sources and acknowledgements

| Data | Used for |
|---|---|
| Copernicus GLO-30 DEM | Elevation, slope and aspect |
| ESA WorldCover 2021 | Fuel (land-cover) classes |
| OpenStreetMap contributors (ODbL) | Roads, trails, settlements and fire stations |
| Open-Meteo / ERA5 | Wind on recorded fire days |
| NASA FIRMS (VIIRS / MODIS) | Fire history and test fires for the risk map |

We thank our supervisor, **Ahsan Javed**, for guiding the project and reviewing our work through the sprints, and the Department of Computer Science, Bahria University Islamabad. We also thank the providers above for making their data freely available.

---

## References

1. Alexandridis, A. et al. (2008) A cellular automata model for forest fire spread prediction. *Applied Mathematics and Computation*, 204(1), 191–201.
2. Kennedy, J. and Eberhart, R. (1995) Particle Swarm Optimization. *Proc. IEEE ICNN*, 1942–1948.
3. Shi, Y. and Eberhart, R. (1998) A Modified Particle Swarm Optimizer. *Proc. IEEE ICEC*, 69–73.
4. Mirjalili, S., Mirjalili, S.M. and Lewis, A. (2014) Grey Wolf Optimizer. *Advances in Engineering Software*, 69, 46–61.
5. Dorigo, M., Maniezzo, V. and Colorni, A. (1996) Ant System. *IEEE Trans. SMC Part B*, 26(1), 29–41.
6. Stützle, T. and Hoos, H.H. (2000) MAX–MIN Ant System. *Future Generation Computer Systems*, 16(8), 889–914.
7. Dijkstra, E.W. (1959) A note on two problems in connexion with graphs. *Numerische Mathematik*, 1, 269–271.
8. Derrac, J. et al. (2011) A practical tutorial on the use of nonparametric statistical tests as a methodology for comparing evolutionary and swarm intelligence algorithms. *Swarm and Evolutionary Computation*, 1(1), 3–18.
9. Schroeder, W. et al. (2014) The New VIIRS 375 m active fire detection data product. *Remote Sensing of Environment*, 143, 85–96.

The full reference list is in the final report.
