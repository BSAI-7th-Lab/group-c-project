// Base map (GC-15): topographic tiles, scale bar and the park boundary.
// The boundary file comes from the GIS step (Khubaib, GC-10):
// save it as frontend/data/park_boundary.geojson.

import { BOUNDARY_URL, MAP_CENTRE } from "./config.js";

export function createMap(elementId) {
  const map = L.map(elementId, { zoomControl: true }).setView(MAP_CENTRE, 12);
  L.tileLayer("https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png", {
    maxZoom: 17,
    attribution:
      'Map data: &copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors, ' +
      'SRTM | Map style: &copy; <a href="https://opentopomap.org">OpenTopoMap</a> (CC-BY-SA)',
  }).addTo(map);
  L.control.scale({ imperial: false }).addTo(map);
  return map;
}

// Adds the park outline if the file exists; returns the layer or null.
export async function loadBoundary(map) {
  try {
    const res = await fetch(BOUNDARY_URL);
    if (!res.ok) return null;
    const layer = L.geoJSON(await res.json(), {
      style: { color: "#2f6b45", weight: 2, fill: false },
      interactive: false,
    }).addTo(map);
    return layer;
  } catch {
    return null;
  }
}
