# Postman: API tests (Jira GC-43)

| File | What it is |
|---|---|
| `Margalla_Wildfire_API.postman_collection.json` | 7 requests with 17 test assertions: grid, scenarios, simulate, optimize (PSO and GWO), and two requests that must be rejected with `400 Bad Request` |
| `Local_mock_API.postman_environment.json` | Environment with `baseUrl = http://localhost:8001/api` |

**In Postman:**
1. Click **Import** and add both files.
2. Select the **Local mock API** environment.
3. Start the API, then **Run collection**.

**From the command line** (Newman, Postman's runner):

```bash
cd backend && python -m demo.mock_api          # terminal 1
npx newman run postman/Margalla_Wildfire_API.postman_collection.json \
  -e postman/Local_mock_API.postman_environment.json            # terminal 2
```

For the real FastAPI server (GC-33), change `baseUrl` in the environment. The tests check the JSON shapes in `backend/optimizer/export.py`, so they pass on any server that follows that contract.

| Request | Method and path | Expected |
|---|---|---|
| 1. Get the grid | `GET /api/grid` | 200; `burnable`, `risk` and `travel_minutes` each have `rows × cols` values; at least one station |
| 2. List scenarios | `GET /api/scenarios` | 200; `scenarios` is a list |
| 3. Simulate the fire | `POST /api/simulate` | 200; `burned_cells` equals the number of `ignited` cells; the ignition cell burns at step 0 |
| 4. Optimize with PSO | `POST /api/optimize` | 200; one cell, arrival time and route per unit; convergence never gets worse; burns no more than no response |
| 5. Optimize with GWO | `POST /api/optimize` | 200; same result fields as PSO |
| 6. Unknown method | `POST /api/optimize` with `"method": "abc"` | 400 with an error message |
| 7. Ignition outside the grid | `POST /api/simulate` with `[999, 0]` | 400 |
