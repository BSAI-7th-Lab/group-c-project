# Presentation and demo script (Jira GC-42)

**Margalla Wildfire Planner – Group C** · about 12 minutes + questions

| # | Slide / part | Presenter | Time |
|---|---|---|---|
| 1 | Title | Qasim | 0:20 |
| 2 | The problem | Qasim | 1:00 |
| 3 | Data and the 100 m grid | Khubaib | 1:00 |
| 4 | System architecture | Qasim | 1:00 |
| 5 | Module 1: fire-risk map (PSO) | Khubaib | 1:00 |
| 6 | Module 2: fire model and calibration (PSO) | Zain | 1:15 |
| 7 | Module 3: response optimiser (PSO vs GWO vs baselines) | Mustafa | 1:30 |
| 8 | Module 4: crew routes (ACO) | Abdullah | 1:00 |
| 9 | Results | Abdullah | 1:30 |
| 10 | Live demo | Mustafa (drives), Zain (API) | 2:00 |
| 11 | Testing | Qasim | 0:30 |
| 12 | Conclusion and future work | Qasim | 0:45 |

## Before the presentation

1. `pip install -r backend/requirements.txt`
2. `cd frontend && python -m http.server 8090` and open `http://localhost:8090/?demo`. With `?demo` the badge reads **Pre-computed · real park grid**: the 20 real scenarios work offline, so this is the safe path for the demo.
3. Optional, for any ignition point and wind: in a second terminal `cd backend && uvicorn api.main:app --port 8001`. The dashboard then uses the live API (it still runs on the synthetic test park; say so if asked).
4. Keep a second tab on the real-park data ready in case the API or the network fails.

## Live demo (slide 10)

1. **Risk map.** "This is Margalla Hills on our real 100 m grid, with the park boundary. Darker red means higher fire risk, learned by PSO from NASA fire detections. The black squares are the two fire stations; the dashed circles are our five high-risk ignition points."
2. **Start a fire.** Choose **i3_moderate** from the scenario list (8.3 km/h toward 134°, the median wind at past fire hours). Press **Simulate fire**, then **Play**. "Without a response, this fire burns about 1,800 ha in two and a half hours."
3. **Plan a response.** Keep 4 units and **PSO**, press **Plan response**, then **Play**. "The **What to do** box gives the plan as steps. Unit 3 starts first: it arrives in 16 minutes, 54 minutes before the fire would reach that spot. Unit 4 is on standby, because this simulated fire never reaches it. PSO tried a few hundred plans, each scored by simulating the fire. Each unit protects a 3 × 3 block once it arrives. The solid lines are Abdullah's ACO crew routes along the real roads and trails; the table compares each route with the shortest road route."
4. **Compare.** Point at the bar chart: "No response, random and greedy against GWO and PSO, with the same fire seeds for all." Point at the convergence chart: "PSO and GWO with the same budget." Here PSO saves 17% and GWO 12%; say that this is one scenario and the average over all 15 is closer (15.9% against 14.5%).
5. **Wind matters.** Choose **i3_change** (the same fire, but the wind turns to 180° after 50 minutes) and plan again. "The plan changes with the wind: the units take different positions."

## Questions to be ready for

- *Why PSO and not just the greedy rule?* The greedy arc ignores travel time and terrain; PSO scores every candidate plan with the fire model itself. On 15 real scenarios PSO saved 15.9% against 3.3% for greedy (better in 14 of 15, p < 0.001).
- *Is PSO really better than GWO?* Yes, but only slightly: 15.9% against 14.5%, better in 10 of 15 scenarios (Wilcoxon p = 0.026). GWO still won 5 scenarios. The dashboard shows one saved run per scenario, not the 10-run average, so there PSO is ahead in 8 of the 15 and GWO in 7.
- *Why are some crews on standby?* A plan is scored on the average of several simulated fires (two in the dashboard data, three in the experiments). In the run shown on the map, the fire never reaches that crew's square, so the crew guards it in case the fire grows.
- *Why can the first crew be behind the fire?* The steps are in order of arrival, not importance. PSO chose that position because the whole plan gave the lowest burned area of those it tried.
- *Is the live API on the real park?* No. It runs on the synthetic test park. The reported risk-map, response, re-planning and route results and the 20 demo scenarios use the real 100 m grid; only the calibration test used a synthetic fire.
- *Why the same seeds for every plan?* Common random numbers: plans are compared on identical fire randomness, so a plan cannot win by luck.
- *Is the fire model realistic?* It is the Alexandridis et al. (2008) CA with the published parameters. Our PSO calibration recovered known parameters on a synthetic fire but over-fitted a single fire, so calibrating on several real Margalla fires is future work.
- *Why ACO when Dijkstra is exact?* For a fixed cost Dijkstra is exact and faster (ACO is within a median 2.95%). ACO's cost can change with the time a crew reaches each road as the fire spreads, which a plain shortest-path search cannot handle.
- *Why does the risk map ignore roads?* On this record satellite-detected fires are more common away from roads and villages (AUC 0.37 for nearness to roads), so PSO gave those factors no weight. We report it rather than flip the factors after seeing the data.
