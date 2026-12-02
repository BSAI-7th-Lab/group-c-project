"""Run the whole GIS + risk pipeline after download_data.py (GC-10, GC-11, GC-21, GC-22, GC-31).

    python run_pipeline.py

Steps: build_grid -> travel_time -> risk_factors -> risk_pso -> evaluate_risk -> build_scenarios.
Everything goes to out/. Copy out/grid/ to backend/data/grid/ in the project repo,
out/stations.json and raw/osm_overpass.json next to it (backend/data/), and
out/scenarios.json to backend/data/scenarios_real.json.
"""

from __future__ import annotations

import json
import time

import build_grid
import build_scenarios
import evaluate_risk
import risk_factors
import risk_pso
import travel_time


def main() -> None:
    steps = [("GC-10 grid", build_grid.build), ("GC-11 travel time", travel_time.build),
             ("GC-11 risk factors", risk_factors.build), ("GC-21 PSO risk weights", risk_pso.train),
             ("GC-22 test + export", evaluate_risk.evaluate), ("GC-31 scenarios", build_scenarios.build)]
    report = {}
    for name, fn in steps:
        t0 = time.perf_counter()
        out = fn()
        report[name] = {k: v for k, v in out.items() if k not in ("convergence", "scenarios")} \
            if isinstance(out, dict) else out
        print(f"== {name} ({time.perf_counter() - t0:.1f} s)")
        print(json.dumps(report[name], indent=1)[:1500])
    (risk_pso.OUT / "pipeline_report.json").write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")


if __name__ == "__main__":
    main()
