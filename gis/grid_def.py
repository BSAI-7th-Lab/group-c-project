"""The 100 m park grid shared by every GIS script (GC-10).

The grid is regular in latitude/longitude, so it lines up with the dashboard's
Leaflet overlay and with park_grid.ParkGrid.cell_of() (linear in lat/lon).
Cells are 0.0009 deg tall and 0.00108 deg wide, which at 33.76 deg N is
100 m x 100 m to within 0.5 %.

Row 0 is the northern edge, rows increase southward, columns eastward.
"""

from __future__ import annotations

import math

import numpy as np

NORTH, WEST = 33.83, 72.90
DLAT, DLON = 0.0009, 0.00108
ROWS, COLS = 189, 287          # down to 33.66 N, so the two city fire stations in OSM are inside
SOUTH, EAST = round(NORTH - ROWS * DLAT, 6), round(WEST + COLS * DLON, 6)
CELL_M = 100.0
M_PER_DEG_LAT = 110_950.0                         # at 33.76 deg N
M_PER_DEG_LON = 111_320.0 * math.cos(math.radians((NORTH + SOUTH) / 2))


def cell_centres() -> tuple[np.ndarray, np.ndarray]:
    """(lat, lon) of every cell centre, each shaped (ROWS, COLS)."""
    lat = NORTH - (np.arange(ROWS) + 0.5) * DLAT
    lon = WEST + (np.arange(COLS) + 0.5) * DLON
    return np.meshgrid(lat, lon, indexing="ij")


def cell_of(lat, lon):
    """Row and column (int arrays) of points; -1 where outside the grid."""
    lat, lon = np.asarray(lat, float), np.asarray(lon, float)
    r = np.floor((NORTH - lat) / DLAT).astype(int)
    c = np.floor((lon - WEST) / DLON).astype(int)
    bad = (r < 0) | (r >= ROWS) | (c < 0) | (c >= COLS)
    return np.where(bad, -1, r), np.where(bad, -1, c)


def latlon_of(row, col):
    return NORTH - (np.asarray(row) + 0.5) * DLAT, WEST + (np.asarray(col) + 0.5) * DLON


def meta() -> dict:
    return {
        "cell_m": CELL_M,
        "bounds": [SOUTH, WEST, NORTH, EAST],
        "crs": "EPSG:4326",
        "cell_deg": [DLAT, DLON],
        "shape": [ROWS, COLS],
        "row0": "north edge",
    }
