// Where the dashboard gets its data.
//
// API_BASE: the FastAPI backend (GC-33), started with
//   cd backend && uvicorn api.main:app --port 8001
// The dashboard tries it first. If it is not running, the dashboard quietly uses
// pre-computed data: the real park in data/park/ if it has been built (GC-44), else the
// synthetic demo in data/demo/ (both built by `python -m demo.build_demo` in backend/).
// In the page URL, ?api=<url> points at another server, ?demo skips the API and
// ?demo&data=demo forces the synthetic grid.

export const API_BASE = "http://localhost:8001/api";
export const DEMO_PATH = "data/demo";       // synthetic grid (always there)
export const PARK_PATH = "data/park";       // real park grid (GC-44), used first when it has been built
export const BOUNDARY_URL = "data/park_boundary.geojson";

export const MAP_CENTRE = [33.755, 73.06];   // approximate centre of the national park
export const FRAME_MS = 180;                 // animation speed: one fire step per frame

export const METHOD_LABELS = {
  none: "No response",
  random: "Random",
  greedy: "Greedy (downwind arc)",
  gwo: "GWO",
  pso: "PSO",
};

export const UNIT_COLOURS = ["#1f6feb", "#8250df", "#0f7b6c", "#9a6700", "#cf222e", "#57606a"];
