# GIS data and fire-risk module (Khubaib Nasir · GC-9, GC-10, GC-11, GC-21, GC-22, GC-31, GC-32)

Real data for Margalla Hills National Park on one 100 m grid, the crew travel-time map, the
six fire-risk factors, the PSO-learned risk map with its test on later fires, and the scenario set.

## Run it

```bash
cd gis
pip install numpy scipy shapely rasterio matplotlib imagecodecs     # imagecodecs only for LZW tiles
python download_data.py       # GC-9: ~10 MB of real data into raw/ (or double-click RUN_DOWNLOAD.bat)
python run_pipeline.py        # GC-10, 11, 21, 22, 31 -> out/
python make_figures.py        # report figures -> out/figures/
python -m pytest -q tests     # 12 tests
```

`download_data.py` needs only the Python standard library and no API keys (about 10 MB, a few
minutes). In Git, `raw/` keeps only the small files (FIRMS extract, park outline, download log);
the DEM/WorldCover tiles, OSM and wind files follow team rule 5 (shared drive, not Git), so run
`download_data.py` once before `run_pipeline.py`. The grid it builds is committed in `backend/data/grid/`.

## What each script does

| Jira | Script | Output |
|---|---|---|
| GC-9 | `download_data.py` | `raw/`: Copernicus DEM and ESA WorldCover (only the COG tiles over the park), OSM roads/trails/fire stations/settlements (Overpass), Open-Meteo hourly wind 2012-2025; FIRMS through the API if `FIRMS_MAP_KEY` is set |
| GC-9 | `raw/firms_margalla.csv` | NASA FIRMS MODIS + VIIRS detections around the park, 2000 - Nov 2026 (raw FIRMS rows, cut from github.com/BabarKhanD/firetrace-pakistan) |
| GC-9 | `raw/park_boundary_osm.geojson` | park outline, OSM relation 5755518 (ODbL) |
| GC-10 | `build_grid.py` (+ `grid_def.py`, `cog_window.py`) | `out/grid/`: elevation, slope, aspect, worldcover, fuel, burnable, in_park + `meta.json` |
| GC-11 | `travel_time.py` | `out/grid/travel_time.npy` (minutes), nearest_station, travel_pred, road_speed_kmh, trail; `out/stations.json` |
| GC-11 | `risk_factors.py` | `out/grid/f_*.npy`: the six factors, 0-1 |
| GC-21 | `risk_pso.py` | `out/risk_weights.json` (weights, AUCs, convergence), `out/figures/risk_pso_convergence.png` |
| GC-22 | `evaluate_risk.py` | `out/risk_comparison.csv/.md`, `out/grid/risk.npy`, `out/risk_map.tif`, `out/figures/risk_map.png` |
| GC-31 | `build_scenarios.py` | `out/scenarios.json`: 15 scenarios + 5 wind-change scenarios |
| GC-32 | `make_figures.py`, `../report/GC-32_data_and_fire_risk_sections.md` | report figures and the written sections |

## Results (run of 2 Dec 2026)

* Grid 189 x 287 cells of 100 m; park 8,603 ha, 8,590 cells burnable (94 % tree cover); elevation 488-1,589 m
* 2 OSM fire stations in the grid; every park cell reachable, median 34 min, 90th percentile 56 min
* PSO weights: fire history 0.786, slope 0.180, fuel 0.034, the rest 0; training AUC 0.776 (equal weights 0.544)
* Test on 2022+ fires: AUC 0.777 on the whole grid (equal weights 0.570, fire history only 0.766); 0.642 inside the park
* Scenario winds from 411 fire hours: calm 6.2, moderate 8.3, strong 12.6 km/h, blowing toward the south-east

## Where the outputs go in the project repo

| From here | To the repo |
|---|---|
| `out/grid/` (all files) | `backend/data/grid/` (read by `park_grid.load_grid`, the API and the experiments); already copied in this branch |
| `out/stations.json` | `backend/data/stations.json` |
| `raw/osm_overpass.json` | `backend/data/osm_overpass.json` (Abdullah's road graph reads it) |
| `out/scenarios.json` | `backend/data/scenarios_real.json` |
| `raw/park_boundary_osm.geojson` | `frontend/data/park_boundary.geojson` (the dashboard draws it) |
| `gis/` (code, tests, raw/) | `gis/` |
