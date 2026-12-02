"""Figures for the data and fire-risk sections of the report (GC-32).

    python make_figures.py        # writes out/figures/fig_grid_layers.png and fig_risk_factors.png
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.colors import ListedColormap, BoundaryNorm  # noqa: E402
import numpy as np  # noqa: E402

import grid_def as G  # noqa: E402
import risk_factors as RF  # noqa: E402

HERE = Path(__file__).resolve().parent
GRID, OUT = HERE / "out" / "grid", HERE / "out" / "figures"
EXTENT = (G.WEST, G.EAST, G.SOUTH, G.NORTH)
WC_CLASSES = [(10, "tree cover", "#006400"), (20, "shrubland", "#ffbb22"), (30, "grassland", "#ffff4c"),
              (40, "cropland", "#f096ff"), (50, "built-up", "#fa0000"), (60, "bare / sparse", "#b4b4b4"),
              (80, "water", "#0064c8"), (90, "wetland", "#0096a0")]


def _park(ax, park):
    ax.contour(park.astype(float), levels=[0.5], colors="black", linewidths=0.8,
               extent=(G.WEST, G.EAST, G.NORTH, G.SOUTH))


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    park = np.load(GRID / "in_park.npy")
    elev = np.load(GRID / "elevation.npy")
    wc = np.load(GRID / "worldcover.npy")
    travel = np.load(GRID / "travel_time.npy")
    risk = np.load(GRID / "risk.npy")
    stations = json.loads((GRID.parent / "stations.json").read_text(encoding="utf-8"))

    fig, axes = plt.subplots(2, 2, figsize=(12, 7.2), dpi=150)
    ax = axes[0, 0]
    im = ax.imshow(elev, cmap="terrain", extent=EXTENT)
    fig.colorbar(im, ax=ax, shrink=0.8, label="m")
    ax.set_title("(a) Elevation, Copernicus DEM")
    ax = axes[0, 1]
    codes = [c for c, _, _ in WC_CLASSES]
    cmap = ListedColormap([col for _, _, col in WC_CLASSES])
    norm = BoundaryNorm([c - 5 for c in codes] + [codes[-1] + 5], cmap.N)
    ax.imshow(np.where(np.isin(wc, codes), wc, 60), cmap=cmap, norm=norm, extent=EXTENT, interpolation="nearest")
    ax.legend(handles=[plt.Rectangle((0, 0), 1, 1, color=col) for _, _, col in WC_CLASSES],
              labels=[n for _, n, _ in WC_CLASSES], fontsize=6, loc="lower left", ncol=2, framealpha=0.85)
    ax.set_title("(b) Land cover, ESA WorldCover 2021")
    ax = axes[1, 0]
    im = ax.imshow(np.where(np.isfinite(travel), np.minimum(travel, 120), np.nan), cmap="viridis", extent=EXTENT)
    fig.colorbar(im, ax=ax, shrink=0.8, label="minutes (capped at 120)")
    for s in stations:
        ax.plot(s["lon"], s["lat"], marker="*", color="red", ms=11, mec="white")
    ax.set_title("(c) Crew travel time from the nearest fire station")
    ax = axes[1, 1]
    im = ax.imshow(risk, cmap="YlOrRd", extent=EXTENT, vmin=0, vmax=1)
    fig.colorbar(im, ax=ax, shrink=0.8, label="relative risk")
    ax.set_title("(d) Learned fire risk (PSO weights)")
    for a in axes.ravel():
        _park(a, park)
        a.tick_params(labelsize=7)
    fig.suptitle("Margalla Hills 100 m grid (black line: national park boundary)", fontsize=11)
    fig.tight_layout()
    fig.savefig(OUT / "fig_grid_layers.png")
    plt.close(fig)

    fig, axes = plt.subplots(2, 3, figsize=(12, 5.4), dpi=150)
    for ax, name in zip(axes.ravel(), RF.FACTORS):
        im = ax.imshow(np.load(GRID / f"f_{name}.npy"), cmap="magma", extent=EXTENT, vmin=0, vmax=1)
        _park(ax, park)
        ax.set_title(name.replace("_", " "), fontsize=9)
        ax.tick_params(labelsize=6)
    fig.colorbar(im, ax=axes, shrink=0.7, label="factor value (0-1)")
    fig.suptitle("The six fire-risk factors (GC-11)", fontsize=11)
    fig.savefig(OUT / "fig_risk_factors.png", bbox_inches="tight")
    plt.close(fig)
    print("figures written to", OUT)


if __name__ == "__main__":
    main()
