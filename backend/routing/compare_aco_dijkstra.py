"""GC-27/GC-28 results: ACO routes vs Dijkstra, and fire-aware routes.

    cd backend
    python -m routing.compare_aco_dijkstra              # writes routing/results/
    python -m routing.compare_aco_dijkstra --fire-only  # part 2 only

1. Static cost (GC-27): for 30 target cells spread over the burnable part of
   the park, the ACO route from the nearest station vs the Dijkstra optimum:
   gap to the optimal travel time, ACO run time, share of ants that arrived.
2. Fire proximity (GC-28): for the 5 moderate-wind scenarios, the fire is
   simulated with no response; routes to the 4 cells nearest the fire front
   at 30 min are planned with and without the fire cost. Compared by travel
   time and the closest the crew gets to the fire on the way.

Writes aco_vs_dijkstra.csv/.md, fire_aware.csv/.md, routes_fire_aware.geojson
and fig_aco_convergence.png.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
import time

import numpy as np
from scipy import ndimage

from .aco import aco_route
from .fire_aware import FireAwareCost
from .router import Router, demo_router, save_geojson

HERE = Path(__file__).resolve().parent
GRID = HERE.parent / "data" / "grid"
SCENARIOS = HERE.parent / "data" / "scenarios_real.json"
OUT = HERE / "results"


def static_comparison(router: Router, n_targets: int = 30, seed: int = 27) -> list[dict]:
    g = router.g
    rng = np.random.default_rng(seed)
    park = np.load(GRID / "in_park.npy") & np.load(GRID / "burnable.npy")
    travel = np.load(GRID / "travel_time.npy")
    cand = np.argwhere(park & np.isfinite(travel))
    picks = cand[rng.choice(len(cand), size=n_targets, replace=False)]
    rows = []
    for r, c in picks:
        lat, lon = g.grid.latlon_of(int(r), int(c))
        target = g.nearest_node(lat, lon)
        sid = min(router._trees, key=lambda s: router._trees[s][0].get(target, np.inf))
        source = g.station_node[sid]
        dij = router._trees[sid][0][target]
        t0 = time.perf_counter()
        res = aco_route(g, source, target, seed=int(r * 1000 + c), **router.aco_kwargs)
        rows.append({"target_row": int(r), "target_col": int(c), "station": sid,
                     "dijkstra_min": round(dij, 2), "aco_min": round(res.minutes, 2),
                     "gap_pct": round(100 * (res.minutes - dij) / dij, 2) if dij > 0 else 0.0,
                     "aco_seconds": round(time.perf_counter() - t0, 2),
                     "ants_arrived_pct": round(100 * res.success_rate, 1),
                     "convergence": res.convergence})
    return rows


def fire_comparison(router: Router) -> tuple[list[dict], list[dict]]:
    from firemodel.ca import simulate
    from optimizer.response import NO_SUPPRESSION
    from park_grid import fire_scenario, load_grid

    grid = load_grid(GRID)
    scenarios = [s for s in json.loads(SCENARIOS.read_text(encoding="utf-8"))["scenarios"] if s["wind"] == "moderate"]
    rows, routes = [], []
    for s in scenarios:
        sc = fire_scenario(grid, s["ignition"], s["wind_dir_deg"], s["wind_speed_kmh"], s["steps"])
        ignite = simulate(sc, np.full(grid.shape, NO_SUPPRESSION, dtype=np.int64), 11, record=True)
        # targets: burnable cells 2-4 cells outside the fire area at step 6 (30 min), where crews would go
        at6 = (ignite >= 0) & (ignite <= 6)
        ring = ndimage.binary_dilation(at6, iterations=4) & ~ndimage.binary_dilation(at6, iterations=1)
        ring &= grid.burnable() & np.isfinite(grid.layers["travel_time"])
        cells = np.argwhere(ring)
        if len(cells) == 0:
            continue
        pick = cells[np.linspace(0, len(cells) - 1, 4).astype(int)]
        for r, c in pick:
            # measure both routes the way the router does (last 300 m to the unit's cell excluded),
            # so the static and fire-aware distances can be compared
            cost = FireAwareCost(ignite, router.g.grid, target_cell=(int(r), int(c)))
            plain = router.route(int(r), int(c))
            plain_min_dist = cost.min_distance(router.g, router.last_path) if len(router.last_path) > 1 else None
            aware = router.route(int(r), int(c), fire=ignite)
            rows.append({"scenario": s["id"], "target_row": int(r), "target_col": int(c), "station": plain["station"],
                         "plain_minutes": plain["minutes"], "aware_minutes": aware["minutes"],
                         "plain_min_fire_m": None if plain_min_dist is None else round(plain_min_dist),
                         "aware_min_fire_m": aware["min_fire_distance_m"],
                         "fire_detour": aware["fire_detour"]})
            routes += [dict(plain, scenario=s["id"], variant="static ACO"),
                       dict(aware, scenario=s["id"], variant="fire-aware ACO")]
    return rows, routes


def main() -> None:
    import sys

    OUT.mkdir(parents=True, exist_ok=True)
    router = demo_router(GRID)
    print("graph:", router.g.summary())
    if "--fire-only" not in sys.argv:          # --fire-only: rerun part 2 without touching part 1's files
        static_part(router)
    fire_part(router)


def static_part(router: Router) -> None:
    rows = static_comparison(router)
    with (OUT / "aco_vs_dijkstra.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=[k for k in rows[0] if k != "convergence"])
        w.writeheader()
        w.writerows([{k: v for k, v in r.items() if k != "convergence"} for r in rows])
    gaps = np.array([r["gap_pct"] for r in rows])
    md = ["| Routes | Mean gap to Dijkstra | Median gap | Max gap | Optimal (gap < 0.5 %) | Mean ACO time |",
          "|---|---|---|---|---|---|",
          f"| {len(rows)} | {gaps.mean():.2f} % | {np.median(gaps):.2f} % | {gaps.max():.2f} % | "
          f"{int((gaps < 0.5).sum())} of {len(rows)} | {np.mean([r['aco_seconds'] for r in rows]):.1f} s |"]
    (OUT / "aco_vs_dijkstra.md").write_text("\n".join(md) + "\n", encoding="utf-8")

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(6.5, 3.4), dpi=150)
    for r in rows[:10]:
        ax.plot(100 * (np.array(r["convergence"]) - r["dijkstra_min"]) / r["dijkstra_min"], lw=1, alpha=0.8)
    ax.set_xlabel("ACO iteration")
    ax.set_ylabel("gap to Dijkstra (%)")
    ax.set_title("ACO route convergence (10 of the test routes)")
    ax.set_ylim(bottom=0)
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(OUT / "fig_aco_convergence.png")
    plt.close(fig)
    print("\n".join(md))


def fire_part(router: Router) -> None:
    frows, froutes = fire_comparison(router)
    if frows:
        with (OUT / "fire_aware.csv").open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(frows[0]))
            w.writeheader()
            w.writerows(frows)
        save_geojson(froutes, OUT / "routes_fire_aware.geojson")
        pm = np.mean([r["plain_minutes"] for r in frows])
        am = np.mean([r["aware_minutes"] for r in frows])
        pd_ = [r["plain_min_fire_m"] for r in frows if r["plain_min_fire_m"] is not None]
        ad = [r["aware_min_fire_m"] for r in frows if r["aware_min_fire_m"] is not None]
        near = sum(1 for d in pd_ if d < 300)
        fmd = ["| Routes | Static route within 300 m of the fire | Detour kept | Static ACO: mean time | "
               "Fire-aware ACO: mean time | Static: mean closest approach to fire | Fire-aware: mean closest approach | "
               "Static routes through fire (0 m) | Fire-aware through fire |",
               "|---|---|---|---|---|---|---|---|---|",
               f"| {len(frows)} | {near} | {sum(1 for r in frows if r['fire_detour'])} | {pm:.1f} min | {am:.1f} min | "
               f"{np.mean(pd_):.0f} m | {np.mean(ad):.0f} m | "
               f"{sum(1 for d in pd_ if d == 0)} | {sum(1 for d in ad if d == 0)} |",
               "",
               "Closest approach excludes the last 300 m to the unit's cell, as in the router. The fire-aware route "
               "is only planned when the static route comes within 300 m, and kept only if it stays further from "
               "the fire and costs at most 1.5 x the static time + 10 min."]
        (OUT / "fire_aware.md").write_text("\n".join(fmd) + "\n", encoding="utf-8")
        print("\n".join(fmd))


if __name__ == "__main__":
    main()
