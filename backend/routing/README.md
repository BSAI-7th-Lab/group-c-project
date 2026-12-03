# Crew routing (ACO) and experiments (Abdullah Khan · GC-18, GC-27, GC-28, GC-38, GC-39)

Copy `routing/` and the files in `experiments/` into `backend/`, and `tests/test_routing.py` into
`backend/tests/`. They use the shared code in the repo: `park_grid.py` and `firemodel/ca.py` (Zain),
`optimizer/` (Mustafa), and Khubaib's GIS outputs in `backend/data/` (grid/, stations.json,
osm_overpass.json, scenarios_real.json).

## Routing

| Jira | File | What it does |
|---|---|---|
| GC-18 | `routing/road_graph.py` | Road and trail graph from the OSM download: every highway way becomes edges between its nodes, chains of 2-neighbour nodes are merged so only junctions and dead ends stay (14,706 nodes, 39,740 directed edges on the real data). Edge cost in minutes: roads `length / class speed x (1 + 2 |grade|)`, trails `length / Tobler speed`, grade from the DEM. Stations snapped to the nearest node. Heap Dijkstra as the reference. |
| GC-27 | `routing/aco.py` | ACO from scratch: 20 ants, 100 iterations, alpha 1, beta 2, rho 0.1, `p_ij ~ tau^alpha eta^beta`. MAX-MIN Ant System pheromone limits, iteration-best / best-so-far deposit, a shortcut local search on every route, search limited to an ellipse around station and target. |
| GC-28 | `routing/fire_aware.py` | Time-dependent cost: a crew reaching an edge at minute t pays +120 min per 100 m piece that is burning (or will be within 10 min), and up to +20 min for pieces closer than 300 m to the fire front at that time. Uses the fire model's ignition-time map. |
| GC-27/28 | `routing/router.py` | `Router.route(row, col, fire=None)`: nearest station, ACO route, walk from the road to the cell, Dijkstra comparison, GeoJSON export; `demo_router()` plugs into the dashboard builder. |
| GC-27/28 | `routing/compare_aco_dijkstra.py` | Results: ACO vs Dijkstra on 30 park cells, static vs fire-aware routes on the 5 moderate-wind scenarios -> `routing/results/` |

**Why the heuristic includes the distance to the target.** With the textbook `eta = 1 / edge cost`
the ants wander on a network of ~15,000 junctions: on the Margalla graph the routes after 100
iterations were 57-386 % slower than Dijkstra. With `eta = 1 / (edge cost + straight-line time to the
target at 60 km/h)` (the A*-style heuristic used for ACO on road maps; `heuristic="goal"`, the
default) and MAX-MIN pheromone limits, the routes come within a few % of Dijkstra. Both versions stay
in the code (`heuristic="edge"` is the textbook one), so the report can show the difference.

## Experiments

| Jira | File | What it does |
|---|---|---|
| GC-38 | `experiments/run_experiments.py` | 15 real scenarios x 10 runs x 5 methods through `optimizer.runner.run()` with the CA fire model on the real grid; re-planning vs fixed plan on the 5 wind-change scenarios -> `experiments/results_real/results.csv`, `replan.csv`, `convergence.json`, `meta.json` |
| GC-39 | `experiments/stats.py` | Summary table, Wilcoxon signed-rank tests (PSO vs GWO and vs each baseline, warm re-plan vs fixed), box plot, reduction by wind, convergence and re-planning charts |
| GC-39 | `experiments/sensitivity.py` | PSO with K = 2..6 units and wind speed x0.5 / x1 / x1.5 |

Budget: PSO and GWO each get 20 particles/wolves, 30 iterations, stop after 10 iterations without
improvement, 3 common fire seeds. (One fire run on the real grid takes about 8 ms, so the 30 x 60
budget of GC-25 would take about 4 hours for all 300 optimiser runs.)

```bash
cd backend
python -m routing.compare_aco_dijkstra
python -m experiments.run_experiments          # about 1 hour on 2 cores
python -m experiments.stats
python -m experiments.sensitivity
python -m pytest -q tests/test_routing.py       # 9 tests
```
