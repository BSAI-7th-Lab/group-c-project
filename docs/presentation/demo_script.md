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

1. `cd backend && pip install -r requirements.txt`
2. Start the API: `uvicorn api.main:app --port 8001`
3. In a second terminal: `cd frontend && python -m http.server 8000`
4. Open `http://localhost:8000/?api=http://localhost:8001/api` (live API) and, in a second tab, `http://localhost:8000` (demo data, works offline).
5. Keep the second tab ready: if the network or the API fails, switch to it and carry on.

## Live demo (slide 10)

1. **Risk map.** "This is the park on our grid. Darker red means higher fire risk. The black squares are fire stations."
2. **Start a fire.** Click a dark-red cell near the southern edge. Set the wind to *toward 0° (north), 20 km/h* with the slider. Press **Simulate fire**, then **Play**. "Without a response, the fire runs uphill with the wind. Watch the burned hectares at the bottom of the panel."
3. **Plan a response.** Keep 4 units, choose **PSO**, press **Plan response**. "PSO tried several hundred plans, each one scored by simulating the fire. Every unit protects a 3 × 3 block once it arrives; the dashed lines are the crew routes from the stations." Press **Play** again.
4. **Compare.** Point at the bar chart: "No response, random and greedy against GWO and PSO, same fire seeds for all." Point at the convergence chart: "PSO and GWO with the same number of evaluations."
5. **Wind matters.** Change the wind to *toward 90° (east)* and press **Plan response** again. "The plan changes with the wind: units move to the downwind side."

## Questions to be ready for

- *Why PSO and not just the greedy rule?* The greedy arc ignores travel time and terrain; PSO scores every candidate plan with the fire model itself.
- *Why the same seeds for every plan?* Common random numbers: plans are compared on identical fire randomness, so a plan cannot win by luck.
- *Is the fire model realistic?* It is the Alexandridis et al. (2008) CA, calibrated with PSO against FIRMS detections; Dice overlap is reported in the report.
- *Why are the results on a synthetic grid?* The real 100 m Margalla layers were still being prepared; the code runs unchanged on them once they are added.
