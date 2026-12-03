"""GC-31: the scenario set, 5 high-risk ignition points x 3 wind conditions, plus wind-change versions.

    python build_scenarios.py     # after evaluate_risk.py (needs out/grid/risk.npy) and the Open-Meteo files

Ignition points: the 5 highest-risk burnable cells inside the park, at least
3 km apart, so they spread along the ridge.

Winds come from the real weather on past fire days: for every VIIRS detection
inside the park (2012-2025), the Open-Meteo ERA5 wind at the park centre in
that hour. Calm, moderate and strong are the 25th, 50th and 90th percentiles
of that wind speed. The direction of each is the circular mean of the
directions in that speed band. Open-Meteo gives the direction the wind blows
FROM; the fire model wants the direction it blows TOWARD, so 180 deg is added.

Wind-change versions (for re-planning, GC-35): moderate wind that turns at
step 10 (50 minutes) to the second most common fire-day direction.

Writes out/scenarios.json in the shape the API and the experiments use.
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

import firms
import grid_def as G

HERE = Path(__file__).resolve().parent
RAW, GRID, OUT = HERE / "raw", HERE / "out" / "grid", HERE / "out"
N_IGNITIONS, MIN_SEP_CELLS = 5, 30
STEPS, CHANGE_STEP = 30, 10


def load_wind(raw: Path) -> dict[str, tuple[float, float]]:
    """'YYYY-MM-DDTHH:00' local time -> (speed km/h, direction FROM in degrees)."""
    out = {}
    for f in sorted((raw / "openmeteo").glob("wind_*.json")):
        h = json.loads(f.read_text(encoding="utf-8"))["hourly"]
        for t, s, d in zip(h["time"], h["wind_speed_10m"], h["wind_direction_10m"]):
            if s is not None and d is not None:
                out[t] = (float(s), float(d))
    return out


def circular_mean(deg) -> float:
    a = np.radians(np.asarray(deg, float))
    return float((np.degrees(np.arctan2(np.sin(a).mean(), np.cos(a).mean())) + 360) % 360)


def fire_hour_winds(raw: Path, park: np.ndarray) -> list[tuple[float, float]]:
    wind = load_wind(raw)
    out = []
    for d in firms.load_detections(raw):
        r, c = G.cell_of(d["lat"], d["lon"])
        if r < 0 or not park[r, c]:
            continue
        # FIRMS time is UTC hhmm; Open-Meteo times are Pakistan time (UTC+5)
        utc = datetime.strptime(f"{d['date']} {d['time']}", "%Y-%m-%d %H%M")
        local = utc + timedelta(hours=5, minutes=30)          # +5 h, and round to the nearest hour
        key = local.strftime("%Y-%m-%dT%H:00")
        if key in wind:
            out.append(wind[key])
    return out


def ignition_points(risk: np.ndarray, park: np.ndarray, burnable: np.ndarray, travel: np.ndarray):
    ok = park & burnable & np.isfinite(risk) & np.isfinite(travel)
    order = np.argsort(np.where(ok, risk, -1).ravel())[::-1]
    picks = []
    for idx in order:
        r, c = divmod(int(idx), G.COLS)
        if not ok[r, c]:
            break
        if all(np.hypot(r - pr, c - pc) >= MIN_SEP_CELLS for pr, pc in picks):
            picks.append((r, c))
        if len(picks) == N_IGNITIONS:
            break
    return sorted(picks, key=lambda p: p[1])                  # west to east


def build(raw: Path = RAW, grid: Path = GRID, out: Path = OUT) -> dict:
    risk = np.load(grid / "risk.npy")
    park = np.load(grid / "in_park.npy").astype(bool)
    burnable = np.load(grid / "burnable.npy").astype(bool)
    travel = np.load(grid / "travel_time.npy")
    winds = fire_hour_winds(raw, park)
    if len(winds) < 20:
        raise RuntimeError(f"only {len(winds)} fire hours matched the wind data")
    speeds = np.array([s for s, _ in winds])
    dirs_from = np.array([d for _, d in winds])
    q25, q50, q90 = np.percentile(speeds, [25, 50, 90])
    bands = {"calm": speeds <= np.percentile(speeds, 33.3),
             "moderate": (speeds > np.percentile(speeds, 33.3)) & (speeds <= np.percentile(speeds, 66.7)),
             "strong": speeds > np.percentile(speeds, 66.7)}
    conditions = {}
    for label, speed in (("calm", q25), ("moderate", q50), ("strong", q90)):
        toward = (circular_mean(dirs_from[bands[label]]) + 180.0) % 360.0
        conditions[label] = {"wind_speed_kmh": round(float(speed), 1), "wind_dir_deg": round(toward)}
    sectors = Counter(int(((d + 180.0) % 360 + 22.5) // 45) % 8 * 45 for d in dirs_from)
    main_dir, second_dir = [d for d, _ in sectors.most_common(2)]

    scenarios = []
    for k, (r, c) in enumerate(ignition_points(risk, park, burnable, travel)):
        lat, lon = G.latlon_of(r, c)
        base = {"ignition": [r, c], "lat": round(float(lat), 5), "lon": round(float(lon), 5),
                "risk": round(float(risk[r, c]), 3), "travel_minutes": round(float(travel[r, c]), 1),
                "steps": STEPS, "cell_m": G.CELL_M}
        for label, cond in conditions.items():
            scenarios.append({"id": f"i{k + 1}_{label}", "wind": label, **base, **cond})
        mod = conditions["moderate"]
        new_dir = second_dir if abs(((second_dir - mod["wind_dir_deg"]) + 180) % 360 - 180) >= 45 else main_dir
        scenarios.append({"id": f"i{k + 1}_change", "wind": "change", **base, **mod,
                          "wind_change": {"step": CHANGE_STEP, "wind_dir_deg": int(new_dir)}})
    data = {
        "source": "GC-31: ignition points from the learned risk map (GC-21/22); winds from Open-Meteo ERA5 "
                  "at the hours of VIIRS fire detections in the park, 2012-2025",
        "fire_hours_matched": len(winds),
        "wind_speed_percentiles_kmh": {"p25": round(float(q25), 1), "p50": round(float(q50), 1),
                                       "p90": round(float(q90), 1)},
        "fire_day_direction_sectors_toward": {str(k): v for k, v in sorted(sectors.items())},
        "scenarios": scenarios,
    }
    (out / "scenarios.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
    return data


if __name__ == "__main__":
    d = build()
    print(json.dumps({k: d[k] for k in ("fire_hours_matched", "wind_speed_percentiles_kmh")}, indent=1))
    for s in d["scenarios"]:
        print(s["id"], s["ignition"], s["wind_speed_kmh"], s["wind_dir_deg"], s.get("wind_change", ""))
