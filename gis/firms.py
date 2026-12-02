"""NASA FIRMS fire detections on the grid (GC-9, GC-11, GC-21).

Source: raw/firms_margalla.csv, NASA FIRMS MODIS and VIIRS detections around
the park, 2000 - Nov 2026 (archive + NRT). It was cut from the harmonised
FIRMS table published by github.com/BabarKhanD/firetrace-pakistan (raw NASA
FIRMS rows, unchanged). If FIRMS_MAP_KEY was set, download_data.py also saved
the API answers in raw/firms/ and they are added here.

Only VIIRS detections (375 m pixels, 2012 onwards) with nominal or high
confidence are used: MODIS pixels (1 km) are ten times the cell area.
"""

from __future__ import annotations

import csv
from pathlib import Path

import numpy as np

import grid_def as G


def load_detections(raw: Path) -> list[dict]:
    rows = []
    files = [raw / "firms_margalla.csv"] + sorted((raw / "firms").glob("*.csv")) if (raw / "firms").exists() \
        else [raw / "firms_margalla.csv"]
    seen = set()
    for f in files:
        with f.open(encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                inst = (row.get("instrument") or row.get("original_instrument") or "").upper()
                family = row.get("sensor_family") or ("VIIRS" if "VIIRS" in inst or row.get("satellite", "") in ("N", "N20", "N21", "1", "2") else "MODIS")
                if family != "VIIRS":
                    continue
                conf = (row.get("confidence") or "").lower()
                if conf in ("l", "low"):
                    continue
                date = str(row["acq_date"])[:10]
                key = (round(float(row["latitude"]), 4), round(float(row["longitude"]), 4), date, str(row["acq_time"]))
                if key in seen:
                    continue
                seen.add(key)
                rows.append({"lat": float(row["latitude"]), "lon": float(row["longitude"]),
                             "date": date, "year": int(date[:4]), "time": str(row["acq_time"]).zfill(4)})
    return rows


def count_grid(detections, first_year: int, last_year: int) -> np.ndarray:
    """Number of detections whose centre falls in each cell, years inclusive."""
    pts = [(d["lat"], d["lon"]) for d in detections if first_year <= d["year"] <= last_year]
    out = np.zeros((G.ROWS, G.COLS))
    if pts:
        lat, lon = np.array(pts).T
        r, c = G.cell_of(lat, lon)
        ok = r >= 0
        np.add.at(out, (r[ok], c[ok]), 1)
    return out
