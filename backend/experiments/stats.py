"""GC-39: statistics, sensitivity analysis and result charts.

    cd backend
    python -m experiments.stats                     # reads experiments/results_real/, writes tables + figures there

Tests (Wilcoxon signed-rank, paired by scenario, on the mean burned area of
each method in each scenario; two-sided; alpha = 0.05):
  * PSO vs GWO, PSO vs greedy, PSO vs random, PSO vs no response
  * warm re-planning vs fixed plan (paired by scenario and seed)

Sensitivity: see sensitivity.py (sensitivity.csv, fig_sensitivity.png):
  * number of units K = 2..6 on the moderate-wind scenarios
  * wind speed x0.5, x1, x1.5 with K = 4

Writes summary_table.md/.csv, wilcoxon.md/.csv, replan_summary.md and the
figures fig_burned_box.png, fig_convergence.png, fig_reduction_by_wind.png and
fig_replan.png.
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from scipy.stats import wilcoxon  # noqa: E402

HERE = Path(__file__).resolve().parent
RES = HERE / "results_real"
ORDER = ["none", "random", "greedy", "gwo", "pso"]
LABEL = {"none": "No response", "random": "Random", "greedy": "Greedy arc", "gwo": "GWO", "pso": "PSO"}
COLOR = {"none": "#9e9e9e", "random": "#bcaaa4", "greedy": "#e0a458", "gwo": "#5b8e7d", "pso": "#b5462f"}
WINDS = ["calm", "moderate", "strong"]


def read_csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def per_scenario_means(rows) -> dict:
    acc = defaultdict(list)
    for r in rows:
        acc[(r["scenario"], r["method"])].append(float(r["burned_ha"]))
    return {k: float(np.mean(v)) for k, v in acc.items()}


def wilcoxon_row(a, b, name):
    a, b = np.asarray(a), np.asarray(b)
    diff = a - b
    if np.allclose(diff, 0):
        return {"comparison": name, "n": len(a), "mean_diff_ha": 0.0, "median_diff_ha": 0.0, "W": "", "p_value": 1.0,
                "significant": "no"}
    res = wilcoxon(a, b, zero_method="wilcox", alternative="two-sided")
    return {"comparison": name, "n": len(a), "mean_diff_ha": round(float(np.mean(diff)), 2),
            "median_diff_ha": round(float(np.median(diff)), 2),
            "W": round(float(res.statistic), 1), "p_value": round(float(res.pvalue), 4),
            "significant": "yes" if res.pvalue < 0.05 else "no"}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--res", type=Path, default=RES)
    args = ap.parse_args()
    res = args.res
    rows = read_csv(res / "results.csv")
    means = per_scenario_means(rows)
    scenarios = sorted({r["scenario"] for r in rows}, key=lambda s: (s.split("_")[0], WINDS.index(s.split("_")[1])))

    # ---- summary table
    table = []
    for m in ORDER:
        vals = [means[(s, m)] for s in scenarios]
        red = [float(r["reduction_vs_none_pct"]) for r in rows if r["method"] == m]
        rt = [float(r["runtime_s"]) for r in rows if r["method"] == m]
        table.append({"method": LABEL[m], "mean_burned_ha": round(float(np.mean(vals)), 1),
                      "median_burned_ha": round(float(np.median(vals)), 1),
                      "mean_reduction_pct": round(float(np.mean(red)), 1),
                      "mean_runtime_s": round(float(np.mean(rt)), 2)})
    with (res / "summary_table.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(table[0]))
        w.writeheader()
        w.writerows(table)
    md = ["| Method | Mean burned (ha) | Median burned (ha) | Mean reduction vs no response | Mean run time (s) |",
          "|---|---|---|---|---|"]
    md += [f"| {t['method']} | {t['mean_burned_ha']} | {t['median_burned_ha']} | {t['mean_reduction_pct']} % | "
           f"{t['mean_runtime_s']} |" for t in table]
    (res / "summary_table.md").write_text("\n".join(md) + "\n", encoding="utf-8")

    # ---- Wilcoxon
    def col(m):
        return [means[(s, m)] for s in scenarios]
    tests = [wilcoxon_row(col("pso"), col("gwo"), "PSO vs GWO"),
             wilcoxon_row(col("pso"), col("greedy"), "PSO vs greedy arc"),
             wilcoxon_row(col("pso"), col("random"), "PSO vs random"),
             wilcoxon_row(col("pso"), col("none"), "PSO vs no response"),
             wilcoxon_row(col("gwo"), col("greedy"), "GWO vs greedy arc")]
    replan_path = res / "replan.csv"
    if replan_path.exists():
        rp = read_csv(replan_path)
        tests.append(wilcoxon_row([float(r["warm_burned"]) for r in rp], [float(r["fixed_burned"]) for r in rp],
                                  "Warm re-plan vs fixed plan"))
        if rp and rp[0].get("cold_burned"):
            tests.append(wilcoxon_row([float(r["warm_burned"]) for r in rp], [float(r["cold_burned"]) for r in rp],
                                      "Warm vs cold re-plan"))
    with (res / "wilcoxon.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(tests[0]))
        w.writeheader()
        w.writerows(tests)
    md = ["| Comparison | n | Mean difference (ha) | Median difference (ha) | W | p | Significant (0.05) |",
          "|---|---|---|---|---|---|---|"]
    md += [f"| {t['comparison']} | {t['n']} | {t['mean_diff_ha']} | {t['median_diff_ha']} | {t['W']} | {t['p_value']} | "
           f"{t['significant']} |" for t in tests]
    md.append("")
    md.append("Negative difference = the first method burns less. Paired by scenario (15 pairs; burned area "
              "averaged over the runs of each method); re-planning paired by scenario and seed (50 pairs; on the "
              "100 m grid one cell is one hectare). Pairs with no difference are left out of W, as in the Wilcoxon test.")
    (res / "wilcoxon.md").write_text("\n".join(md) + "\n", encoding="utf-8")

    # ---- box plot of burned area per method (all runs)
    fig, ax = plt.subplots(figsize=(7, 3.8), dpi=150)
    data = [[float(r["burned_ha"]) for r in rows if r["method"] == m] for m in ORDER]
    bp = ax.boxplot(data, patch_artist=True, widths=0.6)
    ax.set_xticks(range(1, len(ORDER) + 1), [LABEL[m] for m in ORDER])
    for patch, m in zip(bp["boxes"], ORDER):
        patch.set_facecolor(COLOR[m])
        patch.set_alpha(0.85)
    ax.set_ylabel("burned area (ha)")
    ax.set_title("Burned area per method, 15 scenarios on the real park grid")
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    fig.savefig(res / "fig_burned_box.png")
    plt.close(fig)

    # ---- reduction by wind
    fig, ax = plt.subplots(figsize=(7, 3.6), dpi=150)
    width = 0.2
    for k, m in enumerate(["random", "greedy", "gwo", "pso"]):
        vals = [np.mean([float(r["reduction_vs_none_pct"]) for r in rows if r["method"] == m and r["wind"] == wd])
                for wd in WINDS]
        ax.bar(np.arange(3) + (k - 1.5) * width, vals, width, label=LABEL[m], color=COLOR[m])
    ax.set_xticks(range(3), [w.capitalize() for w in WINDS])
    ax.set_ylabel("burned area saved vs no response (%)")
    ax.legend(frameon=False, ncol=4, fontsize=8)
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    fig.savefig(res / "fig_reduction_by_wind.png")
    plt.close(fig)

    # ---- convergence
    conv_path = res / "convergence.json"
    if conv_path.exists():
        conv = json.loads(conv_path.read_text(encoding="utf-8"))
        fig, ax = plt.subplots(figsize=(6.5, 3.6), dpi=150)
        for m in ("pso", "gwo"):
            curves = [v for k, v in conv.items() if k.split("|")[1] == m]
            if not curves:
                continue
            n = max(len(c) for c in curves)
            padded = np.array([c + [c[-1]] * (n - len(c)) for c in curves])
            norm = padded / padded[:, :1]                     # relative to the first iteration's best
            ax.plot(norm.mean(axis=0), color=COLOR[m], lw=2, label=f"{LABEL[m]} (mean of {len(curves)} runs)")
        ax.set_xlabel("iteration")
        ax.set_ylabel("best fitness / first-iteration best")
        ax.set_title("Convergence, PSO vs GWO")
        ax.legend(frameon=False)
        ax.grid(alpha=0.3)
        fig.tight_layout()
        fig.savefig(res / "fig_convergence.png")
        plt.close(fig)

    # ---- re-planning
    if replan_path.exists():
        rp = read_csv(replan_path)
        sc = sorted({r["scenario"] for r in rp})
        fig, ax = plt.subplots(figsize=(6.5, 3.6), dpi=150)
        series = [("fixed_burned", "Fixed plan", "#9e9e9e"), ("cold_burned", "Cold re-plan", "#e0a458"),
                  ("warm_burned", "Warm re-plan (PSO)", "#b5462f")]
        for k, (key, lab, colr) in enumerate(series):
            if not rp[0].get(key):
                continue
            vals = [np.mean([float(r[key]) for r in rp if r["scenario"] == s]) for s in sc]
            ax.bar(np.arange(len(sc)) + (k - 1) * 0.27, vals, 0.27, label=lab, color=colr)
        ax.set_xticks(range(len(sc)), sc, fontsize=8)
        ax.set_ylabel("burned area (ha)")
        ax.set_title("Wind change part-way: fixed plan vs re-planning")
        ax.legend(frameon=False, fontsize=8)
        ax.grid(axis="y", alpha=0.3)
        fig.tight_layout()
        fig.savefig(res / "fig_replan.png")
        plt.close(fig)
        lines = ["| Scenario | Fixed plan | Warm re-plan | Cold re-plan | Warm vs fixed |", "|---|---|---|---|---|"]
        for s in sc:
            f = np.mean([float(r["fixed_burned"]) for r in rp if r["scenario"] == s])
            wv = np.mean([float(r["warm_burned"]) for r in rp if r["scenario"] == s])
            cv = np.mean([float(r["cold_burned"]) for r in rp if r["scenario"] == s]) if rp[0].get("cold_burned") else float("nan")
            lines.append(f"| {s} | {f:.1f} | {wv:.1f} | {cv:.1f} | {100 * (f - wv) / f:.1f} % less |")
        (res / "replan_summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print((res / "summary_table.md").read_text())
    print((res / "wilcoxon.md").read_text())


if __name__ == "__main__":
    main()
