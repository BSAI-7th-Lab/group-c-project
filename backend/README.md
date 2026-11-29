# Backend

Python code for the swarm modules, the fire model and the API.

| Folder | What it holds | Jira |
|---|---|---|
| `optimizer/` | Response optimisation: plan decode/repair, fitness, PSO, GWO, baselines, `run()`, wind-change re-planning, JSON export for the dashboard | GC-16, GC-25, GC-26, GC-35 |
| `demo/` | Stand-in fire model, synthetic grid, demo-data builder, mock API (for the dashboard until the real layers land) | GC-36, GC-37 |
| `tests/` | pytest suite (uses a stand-in fire model until the real one lands) | GC-30 |

Coming next: `firemodel/` (GC-13), `risk/` (GC-21), `routing/` (GC-27), `api/` (GC-12, GC-33), `experiments/` (GC-38).

```bash
pip install numpy scipy pytest
python -m pytest -q

python -m demo.build_demo      # rebuild frontend/data/demo/ (about 5 minutes)
python -m demo.mock_api        # mock API on http://localhost:8001/api
```

See the main [README](../README.md) for the architecture and the interfaces between modules.
