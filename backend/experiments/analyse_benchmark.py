"""Tables, statistics and charts for the synthetic benchmark (Jira GC-41).

    cd backend
    python -m experiments.analyse_benchmark      # reads/writes experiments/results/
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from scipy.stats import wilcoxon  # noqa: E402

RES = Path(__file__).resolve().parent / "results"
ORDER = ["none", "random", "greedy", "gwo", "pso"]
LABEL = {"none": "No response", "random": "Random", "greedy": "Greedy", "gwo": "GWO", "pso": "PSO"}
COLOR = {"none": "#9e9e9e", "random": "#bcaaa4", "greedy": "#e0a458", "gwo": "#5b8e7d", "pso": "#b5462f"}


def main() -> None:
    bench = json.loads((RES / "benchmark.json").read_text())
    meta, runs = bench["meta"], bench["runs"]
    ha = (meta["park"]["cell_m"] / 100.0) ** 2              # hectares per cell
    scen = sorted({r["scenario"] for r in runs}, key=lambda s: (s.split("_")[0], ["calm", "moderate", "strong"].index(s.split("_")[1])))

    mean = {m: {} for m in ORDER}
    for s in scen:
        for m in ORDER:
            vals = [r["burned_cells"] for r in runs if r["scenario"] == s and r["method"] == m]
            mean[m][s] = float(np.mean(vals))
    red = {m: [100 * (mean["none"][s] - mean[m][s]) / mean["none"][s] for s in scen] for m in ORDER}

    per_scenario = [{"scenario": s, **{m: round(mean[m][s] * ha, 1) for m in ORDER}} for s in scen]
    summary = {}
    for m in ORDER:
        rr = [r for r in runs if r["method"] == m]
        summary[m] = {
            "mean_burned_ha": round(float(np.mean([mean[m][s] for s in scen])) * ha, 1),
            "mean_reduction_pct": round(float(np.mean(red[m])), 1),
            "best_in_scenarios": int(sum(1 for s in scen if mean[m][s] == min(mean[k][s] for k in ORDER))),
            "mean_runtime_s": round(float(np.mean([r["runtime_s"] for r in rr])), 2),
            "mean_evals": round(float(np.mean([r["n_evals"] for r in rr])), 0),
        }
    by_wind = {w: {m: round(float(np.mean([red[m][i] for i, s in enumerate(scen) if s.endswith(w)])), 1) for m in ORDER}
               for w in ["calm", "moderate", "strong"]}
    tests = {}
    for m in ["gwo", "greedy", "random", "none"]:
        a = np.array([mean["pso"][s] for s in scen]); b = np.array([mean[m][s] for s in scen])
        st = wilcoxon(a, b, alternative="less") if np.any(a != b) else None
        tests[m] = {"pso_better": int((a < b).sum()), "ties": int((a == b).sum()), "pso_worse": int((a > b).sum()),
                    "p_value": float(st.pvalue) if st else 1.0}
    # run-to-run spread of the swarms
    spread = {m: round(float(np.mean([np.std([r["burned_cells"] for r in runs if r["scenario"] == s and r["method"] == m]) for s in scen])) * ha, 1)
              for m in ["pso", "gwo"]}

    rp = json.loads((RES / "replan.json").read_text())
    replan = {
        "n": len(rp),
        "fixed_ha": round(float(np.mean([r["fixed_burned"] for r in rp])) * ha, 1),
        "warm_ha": round(float(np.mean([r["warm_burned"] for r in rp])) * ha, 1),
        "cold_ha": round(float(np.mean([r["cold_burned"] for r in rp])) * ha, 1),
        "warm_reduction_pct": round(float(np.mean([r["reduction_vs_fixed_pct"] for r in rp])), 1),
        "warm_better_than_fixed": int(sum(r["warm_burned"] < r["fixed_burned"] for r in rp)),
        "warm_not_worse_than_fixed": int(sum(r["warm_burned"] <= r["fixed_burned"] for r in rp)),
        "warm_better_than_cold": int(sum(r["warm_fitness"] < r["cold_fitness"] for r in rp)),
        "mean_free_units": round(float(np.mean([r["n_free"] for r in rp])), 1),
    }
    cal = json.loads((RES / "calibration.json").read_text())

    out = {"meta": meta, "ha_per_cell": ha, "summary": summary, "by_wind": by_wind, "per_scenario": per_scenario,
           "wilcoxon_pso_vs": tests, "swarm_spread_ha": spread, "replan": replan,
           "calibration": {k: v for k, v in cal.items() if k != "history"}}
    (RES / "summary.json").write_text(json.dumps(out, indent=2))

    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10})
    # 1. reduction by method and wind
    fig, ax = plt.subplots(figsize=(7, 3.4))
    x = np.arange(3); w = 0.2
    for i, m in enumerate(["random", "greedy", "gwo", "pso"]):
        vals = [by_wind[wd][m] for wd in ["calm", "moderate", "strong"]]
        bars = ax.bar(x + (i - 1.5) * w, vals, w, label=LABEL[m], color=COLOR[m])
        ax.bar_label(bars, fmt="%.0f", fontsize=8, padding=2)
    ax.set_xticks(x, ["Calm (5 km/h)", "Moderate (20 km/h)", "Strong (35 km/h)"])
    ax.set_ylabel("Burned-area reduction vs\nno response (%)")
    ax.axhline(0, color="#444", lw=0.8); ax.legend(frameon=False, ncol=4, loc="upper center", bbox_to_anchor=(0.5, 1.15))
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout(); fig.savefig(RES / "fig_reduction_by_wind.png", dpi=200); plt.close(fig)

    # 2. convergence PSO vs GWO (mean of best fitness, normalised per scenario)
    fig, ax = plt.subplots(figsize=(6, 3.2))
    for m in ["gwo", "pso"]:
        curves = []
        for s in scen:
            for r in [r for r in runs if r["scenario"] == s and r["method"] == m]:
                h = np.array(r["history"], dtype=float) / mean["none"][s]
                curves.append(np.pad(h, (0, 26 - len(h)), mode="edge")[:26])
        c = np.mean(curves, axis=0)
        ax.plot(range(len(c)), c, label=LABEL[m], color=COLOR[m], lw=2)
    ax.set_xlabel("Iteration"); ax.set_ylabel("Best fitness /\nno-response burned area")
    ax.legend(frameon=False); ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout(); fig.savefig(RES / "fig_convergence.png", dpi=200); plt.close(fig)

    # 3. re-planning
    fig, ax = plt.subplots(figsize=(5, 3))
    vals = [replan["fixed_ha"], replan["cold_ha"], replan["warm_ha"]]
    bars = ax.bar(["Fixed plan", "Re-plan (cold)", "Re-plan (warm)"], vals, color=["#9e9e9e", "#5b8e7d", "#b5462f"])
    ax.bar_label(bars, fmt="%.0f ha", fontsize=9, padding=2)
    ax.set_ylabel("Mean burned area (ha)"); ax.spines[["top", "right"]].set_visible(False)
    ax.set_ylim(0, max(vals) * 1.18)
    fig.tight_layout(); fig.savefig(RES / "fig_replan.png", dpi=200); plt.close(fig)
    print(json.dumps({k: out[k] for k in ["summary", "by_wind", "wilcoxon_pso_vs", "swarm_spread_ha", "replan", "calibration"]}, indent=1))


if __name__ == "__main__":
    main()
