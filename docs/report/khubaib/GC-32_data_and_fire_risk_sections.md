# Report sections: Data and Fire-Risk Module (GC-32)

*Draft for the final report, written for Qasim to place in the methodology and results chapters. Figures are in `gis/out/figures/`, tables in `gis/out/`. All numbers below come from the pipeline run of 2 December 2026 (`gis/out/pipeline_report.json`).*

## 3.1 Study area

Margalla Hills National Park lies on the northern edge of Islamabad, on the first ridges of the Himalayan foothills. The park outline used here is the OpenStreetMap relation 5755518. On our grid it covers **8,603 ha**, against 8,609.5 ha computed from the polygon. The model grid covers the park plus a margin of about 1.5 km on every side, and reaches south to 33.66° N so that it includes the city fire stations. Elevation in the grid ranges from **488 m** in the city to **1,589 m** on the ridge, and the steepest 100 m cell has a slope of **47°**.

## 3.2 Data sources

| Layer | Source | Resolution | Licence |
|---|---|---|---|
| Elevation | Copernicus GLO-30 DEM, tiles N33 E072 and N33 E073 (AWS open data) | 30 m | Copernicus DEM licence (free use) |
| Land cover | ESA WorldCover 2021 v200, tile N33E072 | 10 m | CC BY 4.0 |
| Roads, tracks, trails, fire stations, settlements | OpenStreetMap through the Overpass API | vector | ODbL |
| Park boundary | OpenStreetMap relation 5755518 | vector | ODbL |
| Fire detections | NASA FIRMS, VIIRS 375 m (2012 to Nov 2026) and MODIS 1 km | points | NASA open data |
| Wind | Open-Meteo historical archive (ERA5), hourly 10 m wind at 33.75° N, 73.05° E, 2012–2025 | hourly | CC BY 4.0 |

`download_data.py` downloads everything without API keys. The DEM and WorldCover files are cloud-optimised GeoTIFFs. Rather than downloading whole tiles (25–300 MB each), the script reads each file's header and requests only the internal tiles that overlap the park: 9.1 MB in total. The FIRMS archive needs a free MAP_KEY. Instead, the 7,894 detections around the park (33.58–33.88° N, 72.84–73.28° E) were taken from a published harmonised copy of the raw FIRMS records (github.com/BabarKhanD/firetrace-pakistan, built from the NASA FIRMS archive and NRT feeds). The script also downloads directly from FIRMS when a key is set.

## 3.3 Pre-processing and the 100 m grid (GC-10)

All layers are resampled to one grid of **189 × 287 cells**. Each cell is 0.0009° of latitude by 0.00108° of longitude, which is 100 m × 100 m to within 0.5 % at 33.76° N. The grid is regular in latitude and longitude, so it lines up exactly with the dashboard map overlay. Row 0 is the northern edge.

* **Elevation:** the mean of the 30 m DEM pixels in each cell. **Slope** and **aspect** are computed from the 100 m elevation using central differences. Aspect is the compass direction the slope faces; cells with less than 1° of slope are treated as flat.
* **Land cover:** the majority WorldCover class among the roughly 100 pixels of 10 m in each cell. A **fuel score** is the mean over the same pixels: trees 1.0, shrubs 0.85, grass 0.7, crops 0.4, everything else 0.
* **Burnable cells:** tree, shrub, grass and crop cells (WorldCover 10–40). Built-up land, bare ground and water do not burn.

Inside the park, 8,116 cells are tree cover, 268 shrubland, 122 grassland and 84 cropland; only 13 are built-up. In total, 8,590 of the park's 8,603 cells can burn (Figure 3.1).

Every layer is saved as a NumPy array of the same shape, together with `meta.json` (bounds, cell size, CRS). This is the folder format that `backend/park_grid.py` reads with a single `load_grid()` call.

## 3.4 Crew travel-time map (GC-11)

OpenStreetMap has two fire stations inside the grid: **Islamabad Fire Department** (33.700° N, 73.073° E) and **Fire Brigade** (33.673° N, 73.017° E). Each station is snapped to its nearest road cell.

Travel time is the shortest-path time on an 8-neighbour graph of the cells, computed with Dijkstra's algorithm from both stations at once:

* **By vehicle** on roads and jeep tracks, at speeds set by the road class: from 80 km/h on motorways down to 25 km/h on residential roads and 12 km/h on tracks.
* **On foot** on trails and through the forest, at Tobler's hiking speed, 6·exp(−3.5·|slope + 0.05|) km/h. Off-trail walking is multiplied by 0.6, so climbing the steep southern face of the ridge is slow.
* **Water cannot be crossed.**

The OSM data has 10,465 road and trail ways in the area, which become 16,292 road cells and 2,436 trail cells. Every burnable cell in the park can be reached. The median travel time is **34 min** and the 90th percentile is **56 min** (Figure 3.1c).

## 3.5 Fire-risk factors (GC-11)

There are six factors, each scaled to 0–1 (Figure 3.2):

1. **Fire history:** density of past VIIRS detections, smoothed with a Gaussian kernel of σ = 375 m (one VIIRS pixel).
2. **Fuel:** the fuel score from 3.3.
3. **Slope:** slope ÷ 45°, capped at 1.
4. **Aspect:** (1 + cos(aspect − 202.5°)) ÷ 2. South-south-west faces get the most sun and score highest; flat cells score 0.5.
5. **Near roads:** exp(−d / 1 km), where d is the distance to the nearest road, track or trail.
6. **Near settlements:** exp(−d / 1.5 km), where d is the distance to the nearest built-up cell or OSM settlement.

## 3.6 Learning the factor weights with PSO (GC-21)

The risk of cell *i* is R(i) = Σ w_k f_k(i), with w_k ≥ 0 and Σ w_k = 1. Each PSO particle holds six numbers. Before a particle is scored, its numbers are made non-negative (absolute value) and divided by their sum. Fitness is the **AUC** for separating burned from unburned burnable cells.

The training set is built so that no fire is used to predict itself. The fire-history factor is built from **2012–2016** detections, and the labels are the cells with a detection in **2017–2021** (759 of 44,209 burnable cells). PSO settings: 30 particles, 100 iterations, inertia 0.9 → 0.4, c1 = c2 = 2, velocity limit 0.2, seed 67. The convergence curve is in Figure 3.3.

**Learned weights:** fire history **0.786**, slope **0.180**, fuel **0.034**, aspect 0, near roads 0, near settlements 0. The training AUC is **0.776**; with equal weights it would be 0.544.

The two human-access factors scored *below* 0.5 on their own: AUC 0.374 for near roads and 0.273 for near settlements. On the Margalla record, satellite-detected fires are more common *away* from roads and villages, high on the ridges. With the weights kept non-negative, PSO therefore gives these two factors no weight. We report this as a finding rather than flipping the factors after looking at the data. One possible reason is that small fires next to roads are put out before a satellite sees them, while remote fires grow large enough to be detected.

## 3.7 Testing the risk map (GC-22)

The test set is fires from **2022 onwards** (VIIRS, to November 2026), which were never used in training. Fire history for every map is built from 2012–2021.

| Risk map | AUC, whole grid | AUC, inside the park |
|---|---|---|
| PSO weights (GC-21) | **0.777** | 0.642 |
| Equal weights | 0.570 | 0.457 |
| Fire history only | 0.766 | **0.646** |
| Fuel only | 0.642 | 0.485 |

The test set has 1,312 burned cells out of 44,209 burnable cells in the grid, and 206 out of 8,590 inside the park.

On the whole grid, the PSO-weighted map is the best of the four. It is clearly better than equal weights (+0.21 AUC) and slightly better than fire history alone. Inside the park, where almost every cell is forest on steep ground, the PSO map and fire history alone are equal (0.642 vs 0.646). Fuel and slope add little there because they hardly vary. The final map (Figure 3.1d) is exported as `risk.npy` for the API, `risk_map.tif` (GeoTIFF, EPSG:4326) and `risk_map.png`.

## 3.8 Scenario set (GC-31)

* **Ignition points:** the five highest-risk burnable cells inside the park that are at least 3 km apart. Sorted west to east they are cells (97, 53), (82, 109), (82, 156), (63, 201) and (34, 213).
* **Winds:** for each of the 411 hours with a VIIRS detection inside the park (2012–2025), we took the ERA5 wind at the park centre. Calm, moderate and strong are the 25th, 50th and 90th percentiles of wind speed at those hours: **6.2, 8.3 and 12.6 km/h**. The direction for each is the mean of the directions in its speed band. All three blow toward the south-east (151°, 134° and 102°), which is the most common direction at fire hours (146 of 411 hours).
* **Wind-change versions:** the moderate wind turns at step 10 (50 min) to blow toward 180°, the next most common fire-hour direction.

This gives 15 scenarios plus 5 wind-change scenarios, saved in `scenarios.json`.

## 3.9 Limitations

* **Detection resolution:** a FIRMS VIIRS pixel is 375 m across, but the grid cell is 100 m. A detection marks the cell that holds the pixel centre, so labels can be about one cell off, and fires under the canopy or smaller than a pixel are missed.
* **OSM completeness:** OSM roads and trails are well mapped in the park (2,436 trail cells), but OSM has only two fire stations in the grid. Rescue 1122 and CDA stations missing from OSM are not modelled, so travel times are an upper bound.
* **ERA5 winds:** ERA5 wind is a reanalysis at about 31 km resolution. It smooths out the valley and slope winds in the hills, so the scenario winds are on the low side.
* **Land cover date:** WorldCover is from 2021. Recent clearing along the park edge is not shown.
* **Missing factors:** human factors had no weight on this record (3.6). Fuel moisture, which strongly drives fire, is not in the model.
