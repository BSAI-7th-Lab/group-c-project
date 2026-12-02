"""GC-22: test the risk map on 2022+ fires, compare with simple maps, export for the dashboard.

    python evaluate_risk.py      # after risk_pso.py

Test set: VIIRS detections from 2022 onwards. Fire history for every map uses
2012-2021 only. Compared maps:
  * PSO weights (GC-21)
  * equal weights (1/6 each)
  * fire history only
  * fuel only

Writes out/risk_comparison.csv and .md (table for the report), and the final
risk map: out/grid/risk.npy (0..1, NaN on non-burnable cells), out/risk_map.tif
(GeoTIFF, EPSG:4326) and out/figures/risk_map.png.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

import numpy as np

import firms
import grid_def as G
import risk_factors as RF
from risk_pso import auc, normalise, sample_mask, stack

HERE = Path(__file__).resolve().parent
RAW, GRID, OUT = HERE / "raw", HERE / "out" / "grid", HERE / "out"
TEST_YEARS = (2022, 2100)


def evaluate(raw: Path = RAW, grid: Path = GRID, out: Path = OUT, plot: bool = True) -> dict:
    det = firms.load_detections(raw)
    weights_info = json.loads((out / "risk_weights.json").read_text(encoding="utf-8"))
    w = normalise(np.array([weights_info["weights"][k] for k in RF.FACTORS]))
    factors = RF.all_factors(det, RF.HISTORY_YEARS, grid, raw)
    full = stack(factors)
    mask = sample_mask(grid)
    park = np.load(grid / "in_park.npy").astype(bool)
    y_all = firms.count_grid(det, *TEST_YEARS) > 0

    maps = {
        "PSO weights (GC-21)": full @ w,
        "Equal weights": full.mean(axis=-1),
        "Fire history only": factors["fire_history"],
        "Fuel only": factors["fuel"],
    }
    rows = []
    for name, m in maps.items():
        rows.append({"map": name,
                     "auc_grid": round(auc(m[mask], y_all[mask]), 3),
                     "auc_park": round(auc(m[mask & park], y_all[mask & park]), 3)})
    test_info = {"test_years": "2022 onwards", "cells_grid": int(mask.sum()), "burned_grid": int(y_all[mask].sum()),
                 "cells_park": int((mask & park).sum()), "burned_park": int(y_all[mask & park].sum())}
    with (out / "risk_comparison.csv").open("w", newline="", encoding="utf-8") as fh:
        wr = csv.DictWriter(fh, fieldnames=["map", "auc_grid", "auc_park"])
        wr.writeheader()
        wr.writerows(rows)
    md = ["| Risk map | AUC, whole grid | AUC, inside the park |", "|---|---|---|"]
    md += [f"| {r['map']} | {r['auc_grid']:.3f} | {r['auc_park']:.3f} |" for r in rows]
    md.append("")
    md.append(f"Test fires: VIIRS detections 2022 onwards; {test_info['burned_grid']} of {test_info['cells_grid']} "
              f"burnable cells in the grid ({test_info['burned_park']} of {test_info['cells_park']} in the park). "
              f"Fire history for every map: 2012-2021.")
    (out / "risk_comparison.md").write_text("\n".join(md) + "\n", encoding="utf-8")

    risk = np.where(mask, maps["PSO weights (GC-21)"], np.nan)
    lo, hi = np.nanmin(risk), np.nanmax(risk)
    risk = (risk - lo) / (hi - lo)                       # stretch to 0..1 for the colour scale
    np.save(grid / "risk.npy", risk.astype(np.float32))
    _geotiff(risk, out / "risk_map.tif")
    if plot:
        _png(risk, park, out / "figures" / "risk_map.png")
    return {"comparison": rows, **test_info}


def _geotiff(risk: np.ndarray, path: Path) -> None:
    import rasterio
    from rasterio.transform import from_origin
    with rasterio.open(path, "w", driver="GTiff", width=G.COLS, height=G.ROWS, count=1, dtype="float32",
                       crs="EPSG:4326", transform=from_origin(G.WEST, G.NORTH, G.DLON, G.DLAT), nodata=np.nan,
                       compress="deflate") as dst:
        dst.write(risk.astype(np.float32), 1)


def _png(risk: np.ndarray, park: np.ndarray, path: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    path.parent.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(9, 5), dpi=150)
    im = ax.imshow(risk, cmap="YlOrRd", extent=(G.WEST, G.EAST, G.SOUTH, G.NORTH), vmin=0, vmax=1)
    ax.contour(park.astype(float), levels=[0.5], colors="#1b4f72", linewidths=1.0,
               extent=(G.WEST, G.EAST, G.NORTH, G.SOUTH))
    ax.set_xlabel("longitude")
    ax.set_ylabel("latitude")
    ax.set_title("Learned fire-risk map, Margalla Hills (blue line: park boundary)")
    fig.colorbar(im, ax=ax, shrink=0.8, label="relative risk")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


if __name__ == "__main__":
    print(json.dumps(evaluate(), indent=1))
