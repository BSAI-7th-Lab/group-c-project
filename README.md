# 🔥 Margalla Wildfire Planner

**Wildfire Risk Prediction and Swarm-Optimized Response Planning for Margalla Hills National Park**

Swarm Intelligence semester project · BS(AI) 7th semester · Group C · Bahria University, Islamabad
Supervisor: **Ahsan Javed**

---

## Contents

- [What the project does](#what-the-project-does)
- [Results](#results)
- [Documentation](#documentation)
- [System architecture](#system-architecture)
- [The four swarm modules](#the-four-swarm-modules)
- [How a response plan is found](#how-a-response-plan-is-found)
- [Repository structure](#repository-structure)
- [Getting started](#getting-started)
- [Using the optimizer](#using-the-optimizer)
- [Interfaces between modules](#interfaces-between-modules)
- [Evaluation plan](#evaluation-plan)
- [Team and timeline](#team-and-timeline)
- [Progress](#progress)
- [How we work](#how-we-work)
- [References](#references)

---

## What the project does

Almost every year, mainly in the dry months before the monsoon, forest fires damage parts of Margalla Hills National Park. Most of the park can only be reached on foot, so crews often arrive late, and decisions about where to send them are made quickly and from experience.

This project builds a decision-support system that answers three questions:

| # | Question | How we answer it |
|---|---|---|
| 1 | **Where** is a fire most likely to start? | A fire-risk map whose factor weights are learned by **PSO** from past satellite fire detections |
| 2 | **How** will a fire spread once it starts? | A cellular-automaton fire model, with a **PSO** calibration method |
| 3 | **Where should limited units go, and by which route?** | **PSO** places the units (compared with **GWO** and simple baselines); **ACO** plans the crew routes |

Everything is shown on a web map where you can start a fire, set the wind and compare the spread **with and without** the optimised response.

![Dashboard on the real park: PSO response plan with ACO crew routes](docs/report/figures/fig_dash_plan.png)

---

## Results

All results are on the real 100 m grid of the park (189 × 287 cells) built from free data. Full details are in Chapter 5 of the [final report](docs/report/GroupC_Final_Report.docx).

| Module | Result |
|---|---|
| **Fire-risk map** (PSO weights) | AUC **0.777** on fires from 2022 onwards, against 0.570 for equal weights and 0.766 for fire history alone. Learned weights: fire history 0.79, slope 0.18, fuel 0.03 |
| **Response optimizer** (15 scenarios × 10 runs, K = 4 units) | Burned area saved against no response: **PSO 15.9%**, GWO 14.5%, greedy arc 3.3%, random 0.2%. PSO beat GWO in 10 of 15 scenarios (Wilcoxon p = 0.026) and every baseline (p < 0.001) |
| **Re-planning** after a wind change (50 runs) | Warm-started PSO burned 1.9% less than keeping the plan, and was never worse |
| **Crew routes** (ACO, 30 park cells) | Median gap to Dijkstra's optimum **2.95%**, 9 of 30 routes optimal. The fire-aware cost changed 1 of 20 routes near a fire |
| **Fire model** | About 5 ms per 30-step simulation on the real grid; the PSO calibration recovered known parameters on a synthetic fire but over-fitted a single fire, so the real-grid runs use the published parameters |
| **Tests** | 296 backend, 12 GIS and 14 frontend tests pass; 13 Postman requests with 33 tests for the API |

| Burned area per method | Reduction by wind |
|---|---|
| ![Box plot of burned area per method](docs/report/figures/fig_burned_box.png) | ![Reduction by wind](docs/report/figures/fig_reduction_by_wind.png) |

---

## Documentation

| Document | What is in it |
|---|---|
| [Final report](docs/report/GroupC_Final_Report.docx) | Introduction, literature review, methodology, implementation, results, conclusion, user guide ([how to open it](docs/report/README.md)) |
| [Presentation](docs/presentation/GroupC_Presentation.pptx) and [demo script](docs/presentation/demo_script.md) | 12 slides, who presents what, live-demo steps and likely questions |
| [Dashboard style guide](docs/STYLE_GUIDE.md) | Colours, type, layout, components and map symbols (GC-17) |
| [gis/README.md](gis/README.md) | Data download, the 100 m grid, travel time, risk factors, PSO risk weights, scenarios |
| [backend/README.md](backend/README.md) | Fire model, optimizer, API, experiments |
| [backend/routing/README.md](backend/routing/README.md) | Road graph, ACO, fire-aware routes, experiments and statistics |
| [frontend/README.md](frontend/README.md) | Dashboard features and data sources, rebuilding the real-park data |
| [postman/README.md](postman/README.md) | Running the API tests |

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
| **2. Fire-spread model** | PSO calibration | 4 model parameters (p_h, a, c₁, c₂) | Minimise 1 − Dice overlap with a recorded fire (tested on synthetic fires) | Zain |
| **3. Response optimizer** | PSO (vs GWO, 3 baselines) | Target cells of K = 3–5 units | Minimise mean burned area + λ·travel time + penalty | Mustafa |
| **4. Crew route planner** | ACO, MAX-MIN (vs Dijkstra) | One route from a fire station to a unit on the OSM road and trail graph | Minimise travel time (slowed on slopes) + extra cost near the spreading fire | Abdullah |

**Key formulas**

```text
Risk index        R(i) = Σ w_k · f_k(i),          w_k ≥ 0,  Σ w_k = 1
Fire spread       P_burn = p_h (1 + p_veg)(1 + p_den) · p_w · p_s      (Alexandridis et al., 2008)
Calibration       F_cal = 1 − 2|B ∩ H| / (|B| + |H|)
Response fitness  F(x) = (1/S) Σ_s B_s(x) + λ·D(x) + P(x)
PSO               v ← w·v + c1·r1·(pbest − x) + c2·r2·(gbest − x),   x ← x + v
ACO               p_ij ∝ τ_ij^α · η_ij^β,  η = 1 / (edge time + straight-line time to target),  τ ← (1 − ρ)·τ + Δτ_best, τ_min ≤ τ ≤ τ_max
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

**PSO settings:** 30 particles · 60 iterations · c₁ = c₂ = 2.0 · inertia w falling from 0.9 to 0.4 · velocity limit 20 % of the grid · early stop after 15 iterations without improvement.
**ACO settings:** 20 ants · 100 iterations · α = 1 · β = 2 · ρ = 0.1 · MAX-MIN pheromone limits · goal-directed heuristic.
**Experiments:** PSO and GWO with a smaller, equal budget (20 particles or wolves, 30 iterations, stop after 10 without improvement), so the 300 optimiser runs take about 80 minutes.

---

## Repository structure

```text
group-c-project/
├── gis/                        # Module 1 + data (Khubaib): download, 100 m grid, travel time,
│   │                           #   risk factors, PSO risk weights, scenario set -> gis/out/
│   └── tests/                  # GIS pipeline tests
├── backend/
│   ├── data/                   # the real 100 m grid, stations, OSM roads, 20 scenarios
│   ├── firemodel/              # Module 2 - cellular-automaton fire model and PSO calibration
│   ├── optimizer/              # Module 3 - response optimisation
│   │   ├── response.py         #   plan decode, repair, suppression schedule
│   │   ├── fitness.py          #   F(x) with common random numbers
│   │   ├── pso.py, gwo.py      #   PSO and GWO (from scratch)
│   │   ├── baselines.py        #   no response, random, greedy downwind arc
│   │   ├── replan.py           #   re-planning after a wind change (warm-start PSO)
│   │   ├── runner.py           #   run(method, scenario, ...) for experiments
│   │   └── export.py           #   JSON shapes the dashboard reads (API contract)
│   ├── routing/                # Module 4 - road graph, ACO, fire-aware cost, router
│   ├── experiments/            # real-grid experiments, statistics, sensitivity, calibration, timing
│   ├── api/                    # FastAPI app
│   ├── demo/                   # synthetic test park, stand-in fire, dashboard data builder, mock API
│   ├── park_grid.py            # shared grid loader
│   └── tests/                  # pytest suite (296 tests)
├── frontend/
│   ├── index.html              # dashboard page
│   ├── css/, js/, vendor/      # styles, app code, offline Leaflet
│   ├── tests/                  # Node unit tests (node --test)
│   └── data/                   # park/ (real park, pre-computed), demo/ (synthetic), park_boundary.geojson
├── postman/                    # Postman collection + environments (API tests)
├── docs/                       # style guide, final report, presentation and demo script
├── .gitignore
└── README.md
```

> Large raw data (DEM, land cover, FIRMS downloads) is **not** stored in Git. Keep it on the shared drive; only small processed layers go in the repo.

---

## Getting started

**Requirements:** Python 3.10+, a modern browser.

```bash
git clone https://github.com/BSAI-7th-Lab/group-c-project.git
cd group-c-project

python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r backend/requirements.txt

# run the tests (296 backend tests)
cd backend
python -m pytest -q

# start the API (FastAPI) on http://localhost:8001/api, interactive docs at /docs
uvicorn api.main:app --port 8001
```

**Dashboard:** serve the `frontend` folder and open it in a browser:

```bash
cd frontend
python -m http.server 8000
# open http://localhost:8000
```

It uses the FastAPI server when it is running. Otherwise it opens the **real park** from `frontend/data/park/`: the 20 scenarios on the real 100 m grid, pre-computed with the cellular-automaton fire model, the optimizer and the ACO router (badge "Pre-computed · real park grid"). `?demo&data=demo` shows the synthetic demo data instead. How to rebuild the data is in `frontend/README.md`. The live API still starts on the synthetic test park (`backend/demo/synthetic_park.py`); see the report, Section 4.3.

| Feature | Jira |
|---|---|
| Fire-risk layer with opacity control and legend | GC-36 |
| Click the map to set the ignition point; wind direction and speed with a compass | GC-36 |
| Fire-spread animation with play/pause and a time slider | GC-36 |
| Unit positions with their 3 x 3 suppressed blocks, crew routes from the stations, arrival times | GC-37 |
| Burned-area chart for every method (% change vs no response) and PSO vs GWO convergence | GC-37 |
| Real park grid, park boundary and the 20 pre-computed real scenarios | GC-44 |
| Live API mode with the pre-computed scenario menu | GC-45 |
| ACO crew routes along the OSM roads and trails, compared with the shortest route | GC-46 |

**Frontend tests:** `node --test "frontend/tests/*.test.mjs"` (14 tests, Node 18+).

**GIS tests:** `cd gis && python -m pytest -q tests` (12 tests; needs `imagecodecs` and `rasterio`).

**API tests (Postman):** import the collection and an environment from `postman/` into Postman, or run them from the command line with `npx newman run postman/Margalla_Wildfire_API.postman_collection.json -e postman/FastAPI_backend.postman_environment.json` while the API runs. That runs 13 requests and 33 tests, including three invalid requests that must return 400; see `postman/README.md`.

**Reproduce the results:**

```bash
cd gis
python download_data.py && python run_pipeline.py && python make_figures.py   # grid, risk map, scenarios
cd ../backend
python -m routing.compare_aco_dijkstra      # ACO vs Dijkstra and fire-aware routes
python -m experiments.run_experiments       # 15 scenarios x 10 runs, about 80 min on 2 cores
python -m experiments.stats                 # tables, Wilcoxon tests, figures
python -m experiments.sensitivity           # K = 2..6 units, wind x0.5 / x1.5
```

---

## Using the optimizer

Every method is called through one function, so the experiments treat PSO, GWO and the baselines the same way.

```python
from optimizer.response import GridContext
from optimizer.runner import run

ctx = GridContext(
    burnable=burnable_grid,        # bool array, True where vegetation can burn
    travel_time=travel_minutes,    # float array, minutes from nearest station (inf = unreachable)
    minutes_per_step=5.0,          # minutes per fire-model time step
)

scenario = {
    "ignition": (120, 85),         # grid row, column
    "wind_dir_deg": 135,           # direction the wind blows TOWARD (0 = north, 90 = east)
    # ...plus whatever the fire model needs
}

result = run("pso", scenario, ctx, fire_model, n_units=4, seed=0)
print(result["burned_cells"], result["cells"], result["runtime_s"])
```

`method` can be `"pso"`, `"gwo"`, `"greedy"`, `"random"` or `"none"`. The result row holds burned cells, fitness, travel minutes, penalty, number of evaluations, run time, chosen cells and the convergence history.

### Re-planning after a wind change

If the wind turns during a fire, units that are already working stay where they are. Units still on the way are re-planned with PSO, starting from the first run's swarm instead of from scratch.

```python
from optimizer.replan import run_wind_change

row = run_wind_change(scenario, ctx, fire_model,
                      t_change=12,            # step at which the wind turns
                      new_wind_dir_deg=180,   # new direction (blowing toward)
                      n_units=4, seed=0)
print(row["fixed_burned"], row["warm_burned"], row["cold_burned"])
```

The function does four things in order:

1. Plans with the forecast wind.
2. Scores that fixed plan once the wind has changed.
3. Re-plans the units that have not arrived yet, with a warm start.
4. Re-plans them again from a random swarm with the same budget, for comparison.

**Warm start.** The new swarm is made of three parts:

- **The current plan.** This means re-planning can never do worse than keeping the plan.
- **About two thirds:** the best positions from the first run, slightly jittered.
- **The rest:** random plans.

**Arrival times.** A unit sent to a new target is treated as dispatched again from the station at `t_change`. This is a cautious assumption until ACO redirect times are available (GC-28).

For the dashboard, `situation_at(plan, t)` and `replan(...)` handle a single re-plan step.

---

## Interfaces between modules

These contracts let everyone work in parallel. Change them only after agreeing in the group.

```mermaid
flowchart LR
    GIS["Data / GIS<br/>(Khubaib)"] -- "burnable, travel_time,<br/>factor layers (.npy)" --> OPT["Response optimizer<br/>(Mustafa)"]
    OPT -- "suppress_from grid" --> FM["Fire model<br/>(Zain)"]
    FM -- "burned mask" --> OPT
    OPT -- "unit cells" --> ACO["ACO routing<br/>(Abdullah)"]
    OPT -- "run() result rows" --> EXP["Experiments<br/>(Abdullah)"]
    OPT -- "plan + convergence" --> API["FastAPI<br/>(Zain)"]
    ACO -- "routes as GeoJSON" --> API
    API --> WEB["Dashboard<br/>(Mustafa)"]
```

| Contract | Shape | Meaning |
|---|---|---|
| `fire_model(scenario, suppress_from, seed)` | returns `bool` array, grid shape | Cells burned at the end of the simulation |
| `suppress_from` | `int` array, grid shape | First time step a cell is suppressed; `NO_SUPPRESSION` where no unit works |
| `travel_time` | `float` array, grid shape | Minutes from the nearest fire station; `inf` = unreachable |
| Wind direction | degrees | Direction the wind blows **toward**. Open-Meteo gives where it comes **from**, so add 180° |
| `scenario["wind_change"]` | `{"step": int, "wind_dir_deg": float}`, optional | Wind turns at `step`. The fire model reads the wind each step through `wind_direction_at(scenario, t)` |

**API for the dashboard (GC-33).** The dashboard calls these endpoints. The JSON shapes are defined and documented in `backend/optimizer/export.py`, and `backend/demo/mock_api.py` is a working example.

| Endpoint | Request | Response |
|---|---|---|
| `GET /api/grid` | – | `rows, cols, cell_m, bounds, minutes_per_step, stations, burnable[], risk[], travel_minutes[]` (flat, row-major) |
| `GET /api/health` | – | server status |
| `GET /api/risk-map` | – | the fire-risk layer |
| `GET /api/scenarios` | – | `{scenarios: [...]}` |
| `GET /api/scenarios/{id}` | – | one pre-computed scenario with all five methods |
| `POST /api/simulate` | `ignition, wind_dir_deg, wind_speed_kmh` | `steps, minutes_per_step, burned_cells, ignited: [[cell, step], ...]` |
| `POST /api/optimize` | the same, plus `n_units, method` | the simulate fields, plus `cells, arrival_minutes, routes, history, fitness, n_evals, runtime_s` |
| `POST /api/routes` | `cells: [[row, col], ...]` | a route from the nearest station to each cell, with its minutes |

---

## Evaluation plan

```mermaid
flowchart LR
    S["5 high-risk<br/>ignition points"] --> X["x 3 real fire-day winds<br/>6.2, 8.3, 12.6 km/h"]
    X --> SC["15 scenarios"]
    SC --> R["PSO, GWO, random: 10 runs<br/>greedy, no response: 1 run"]
    R --> M["Burned area, % reduction,<br/>convergence, run time"]
    M --> W["Wilcoxon<br/>signed-rank tests"]
```

| Module | Compared with | Metric |
|---|---|---|
| Fire-risk map | Equal weights, fire history only, fuel only | AUC on 2022+ fires |
| Fire model | Published parameters | Dice overlap on a validation fire |
| Response optimizer | GWO, greedy, random, no response | Burned area (ha), % reduction, Wilcoxon test |
| Re-planning | Fixed plan, cold-start PSO | Burned area in wind-change scenarios |
| Crew routes | Dijkstra, static ACO route | Gap to the optimal time, closest approach to the fire |

---

## Team and timeline

| Member | Role |
|---|---|
| **Mustafa Waheed** | Response optimizer (PSO, GWO, baselines, re-planning), web dashboard and its style guide |
| **Muhammad Zain ul Abidin** | FastAPI backend, fire-spread model and calibration, integration |
| **Khubaib Nasir** | Data collection, GIS preprocessing, travel-time map, fire-risk module |
| **Abdullah Khan** | UI/UX design, ACO route planning, experiments and statistics |
| **Qasim Mustafa** | Documentation, report, testing and presentation |

Tasks are tracked on the **Group C Jira board** (project key `GC`).

```mermaid
gantt
    title Original plan (28 Nov - 14 Dec 2026)
    dateFormat YYYY-MM-DD
    axisFormat %d %b

    section Sprint 1
    Data download and 100 m grid          :s1a, 2026-11-28, 4d
    Fire model on synthetic grid           :s1b, 2026-11-28, 4d
    Response model and dashboard skeleton  :s1c, 2026-11-28, 5d
    Road graph and literature review       :s1d, 2026-11-30, 3d
    Real-grid fire model, travel time      :s1e, 2026-12-02, 2d
    Review 1                               :milestone, 2026-12-03, 0d

    section Sprint 2
    PSO optimizer and fitness              :s2a, 2026-12-03, 3d
    Risk map with PSO                      :s2b, 2026-12-04, 6d
    Fire model calibration                 :s2c, 2026-12-04, 5d
    GWO and baselines, ACO, unit tests     :s2d, 2026-12-06, 3d
    Review 2                               :milestone, 2026-12-09, 0d

    section Sprint 3
    Re-planning, API, experiments          :s3a, 2026-12-09, 3d
    Dashboard features, statistics, report :s3b, 2026-12-11, 4d
    Delivery                               :milestone, 2026-12-14, 0d
```

---

## Progress

All five branches were merged into `main` on 3–4 December 2026 (pull requests #1 to #7); the final report, slides and route tests are in pull request #8. Status on Jira (project GC):

| Member | Jira tasks | Status |
|---|---|---|
| Khubaib Nasir | GC-5, GC-9 – GC-11, GC-21, GC-22, GC-31, GC-32: data, 100 m grid, travel time, risk map, scenarios | ✅ Merged (#4) |
| Muhammad Zain ul Abidin | GC-2, GC-12 – GC-14, GC-23, GC-24, GC-33, GC-34: API, fire model, calibration, scenarios | ✅ Merged (#2) |
| Mustafa Waheed | GC-1, GC-15, GC-16, GC-25, GC-26, GC-35 – GC-37, GC-43 – GC-46: optimizer, dashboard, Postman, real-park data | ✅ Merged (#1, #6, #7) |
| Abdullah Khan | GC-3, GC-17, GC-18, GC-27, GC-28, GC-38, GC-39: Figma design, style guide, road graph, ACO, experiments, statistics | ✅ Merged (#5; the style guide `docs/STYLE_GUIDE.md` was committed by Mustafa in #1) |
| Qasim Mustafa | GC-4, GC-19, GC-20, GC-29, GC-30, GC-40 – GC-42: report, tests, presentation | ✅ Merged (#3); final report, slides and ACO property tests in #8 (GC-4, in review) |

**Final results** (real grid, 15 scenarios × 10 runs, K = 4 units): PSO saved 15.9% of the burned area on average, GWO 14.5%, the greedy arc 3.3% and random placement 0.2% (PSO vs GWO: Wilcoxon p = 0.026). The learned risk map reached AUC 0.777 on fires from 2022 onwards (equal weights: 0.570), and ACO crew routes came within a median 2.95% of Dijkstra. Details: `docs/report/GroupC_Final_Report.docx`, Chapter 5.

**Still open:**

- The live API starts on the synthetic test park; the dashboard shows the real park from 20 pre-computed scenarios.
- The fire model uses the published parameters; calibration on several real Margalla fires is future work.
- The title page of the report still needs the university logo and one enrolment number.

---

## How we work

```mermaid
gitGraph
    commit id: "Create README"
    branch mustafa/dashboard-and-optimizer
    checkout mustafa/dashboard-and-optimizer
    commit id: "GC-16 response model"
    commit id: "GC-25 PSO"
    commit id: "GC-26 GWO + baselines"
    commit id: "GC-15 dashboard"
    checkout main
    merge mustafa/dashboard-and-optimizer
    branch zain/fire-model
    checkout zain/fire-model
    commit id: "GC-13 CA model"
    checkout main
    merge zain/fire-model
```

1. **One branch per person or feature**, e.g. `khubaib/data-grid`, `zain/fire-model`.
2. **Start every commit message with the Jira key**, e.g. `GC-13: add CA fire model`, so commits show up on the Jira task.
3. **Open a pull request into `main`**, and have one teammate review it before merging.
4. **Run the tests before pushing:** `cd backend && python -m pytest -q`.
5. **No large data files in Git.** Raw downloads go on the shared drive.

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

The full list is in the final report. Data: NASA FIRMS · ESA WorldCover 2021 · Copernicus GLO-30 DEM · OpenStreetMap contributors (ODbL) · Open-Meteo / ERA5.
