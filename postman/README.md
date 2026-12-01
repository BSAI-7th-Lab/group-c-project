# Postman: API tests (Jira GC-43, GC-45)

| File | What it is |
|---|---|
| `Margalla_Wildfire_API.postman_collection.json` | 13 requests with 33 test assertions, covering every endpoint of the API. Three of the requests must be rejected with `400 Bad Request`. |
| `FastAPI_backend.postman_environment.json` | Environment for the FastAPI server (`uvicorn api.main:app --port 8001`) |
| `Local_mock_API.postman_environment.json` | Environment for the mock (`python -m demo.mock_api`) |

Both environments use `baseUrl = http://localhost:8001/api`; run one server at a time.

**In Postman:**
1. Click **Import** and add the three files.
2. Select an environment.
3. Start that server, then **Run collection**.

**From the command line** (Newman, Postman's runner):

```bash
cd backend && uvicorn api.main:app --port 8001          # terminal 1
npx newman run postman/Margalla_Wildfire_API.postman_collection.json \
  -e postman/FastAPI_backend.postman_environment.json             # terminal 2
```

The tests check the JSON shapes in `backend/optimizer/export.py`. They pass against both servers: 33/33 on 1 Dec 2026.

| Request | Method and path | Expected |
|---|---|---|
| 1. Get the grid | `GET /api/grid` | 200; `burnable`, `risk` and `travel_minutes` each have `rows × cols` values; at least one station |
| 2. List scenarios | `GET /api/scenarios` | 200; a list; every entry has id, ignition, wind, units and file (the first is remembered for 10 and 11) |
| 3. Simulate the fire | `POST /api/simulate` | 200; `burned_cells` equals the number of `ignited` cells; the ignition cell burns at step 0 |
| 4. Optimize with PSO | `POST /api/optimize` | 200; one cell, arrival time and route per unit; convergence never gets worse; burns no more than no response |
| 5. Optimize with GWO | `POST /api/optimize` | 200; same result fields as PSO |
| 6. Unknown method | `POST /api/optimize` with `"method": "abc"` | 400 with an error message |
| 7. Ignition outside the grid | `POST /api/simulate` with `[999, 0]` | 400 |
| 8. Health check | `GET /api/health` | 200, `{"status": "ok"}` |
| 9. Risk map | `GET /api/risk-map` | 200; one value per cell, each between 0 and 1 or null |
| 10. One pre-computed scenario | `GET /api/scenarios/{id}` | 200; all five methods; PSO burns no more than no response |
| 11. Pre-computed optimize | `POST /api/optimize` with that scenario's settings | 200 in under 1 s, with the same plan as the stored file (the live demo depends on this) |
| 12. Crew routes | `POST /api/routes` | 200; one route per cell, ending at that cell, with station and minutes |
| 13. Route cell outside the grid | `POST /api/routes` with `[999, 0]` | 400 |
