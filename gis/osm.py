"""Read the Overpass answer (raw/osm_overpass.json) into simple Python objects (GC-9/GC-11)."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

import grid_def as G

# Travel speed in km/h by OSM highway class: vehicle on roads, on foot on paths
SPEED_KMH = {
    "motorway": 80, "motorway_link": 50, "trunk": 60, "trunk_link": 40, "primary": 50, "primary_link": 35,
    "secondary": 40, "secondary_link": 30, "tertiary": 35, "tertiary_link": 25, "unclassified": 25,
    "residential": 25, "living_street": 15, "service": 15, "road": 20, "track": 12,
    "path": 3.5, "footway": 3.5, "bridleway": 3.5, "steps": 2.0, "pedestrian": 4.0, "cycleway": 4.0,
}
ON_FOOT = {"path", "footway", "bridleway", "steps", "pedestrian", "cycleway"}


def load(raw: Path) -> dict:
    els = json.loads((raw / "osm_overpass.json").read_text(encoding="utf-8"))["elements"]
    roads, stations, places = [], [], []
    for e in els:
        tags = e.get("tags", {})
        if e["type"] == "way" and "highway" in tags and "geometry" in e:
            hw = tags["highway"]
            if hw not in SPEED_KMH:
                continue                                       # construction, proposed, platform, ...
            roads.append({"id": e["id"], "highway": hw, "name": tags.get("name:en") or tags.get("name", ""),
                          "coords": [(p["lat"], p["lon"]) for p in e["geometry"] if p],
                          "nodes": e.get("nodes", [])})
            continue
        lat = e.get("lat", e.get("center", {}).get("lat"))
        lon = e.get("lon", e.get("center", {}).get("lon"))
        if lat is None:
            continue
        name = tags.get("name:en") or tags.get("name") or ""
        if "extinguisher" in name.lower():
            continue                                           # a mapped extinguisher, not a station
        if tags.get("amenity") == "fire_station":
            stations.append({"osm_id": f"{e['type']}/{e['id']}", "name": name or "Fire station", "lat": lat, "lon": lon,
                             "kind": "fire_station"})
        elif tags.get("emergency") == "ambulance_station":
            stations.append({"osm_id": f"{e['type']}/{e['id']}", "name": name or "Rescue station", "lat": lat, "lon": lon,
                             "kind": "rescue_station"})
        elif "place" in tags:
            places.append({"name": name, "place": tags["place"], "lat": lat, "lon": lon})
    return {"roads": roads, "stations": stations, "places": places}


def densify(coords, step_m: float = 20.0):
    """Points every ~step_m along a polyline of (lat, lon)."""
    out = []
    for (a_lat, a_lon), (b_lat, b_lon) in zip(coords, coords[1:]):
        d = np.hypot((b_lat - a_lat) * G.M_PER_DEG_LAT, (b_lon - a_lon) * G.M_PER_DEG_LON)
        n = max(int(d // step_m), 1)
        t = np.arange(n) / n
        out.append(np.column_stack([a_lat + (b_lat - a_lat) * t, a_lon + (b_lon - a_lon) * t]))
    if coords:
        out.append(np.array([coords[-1]]))
    return np.vstack(out) if out else np.zeros((0, 2))


def rasterize_roads(roads) -> tuple[np.ndarray, np.ndarray]:
    """speed_kmh grid (best road in each cell, 0 = no road) and an on-foot flag grid."""
    speed = np.zeros((G.ROWS, G.COLS))
    foot = np.zeros((G.ROWS, G.COLS), dtype=bool)
    for road in roads:
        pts = densify(road["coords"])
        r, c = G.cell_of(pts[:, 0], pts[:, 1])
        ok = r >= 0
        v = SPEED_KMH[road["highway"]]
        np.maximum.at(speed, (r[ok], c[ok]), v)
        if road["highway"] in ON_FOOT:
            foot[r[ok], c[ok]] = True
    foot &= speed <= max(SPEED_KMH[h] for h in ON_FOOT)       # a cell with a real road is not "on foot"
    return speed, foot
