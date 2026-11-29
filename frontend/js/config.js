// Where the dashboard gets its data.
//
// API_BASE: the FastAPI backend (GC-33), e.g. "http://localhost:8001/api".
// Leave it null to use the demo data in data/demo/ (built by
// `python -m demo.build_demo` in backend/). Adding ?api=<url> to the page URL
// overrides it without editing this file.

export const API_BASE = null;
export const DEMO_PATH = "data/demo";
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

export const UNIT_COLOURS = ["#1f6feb", "#8250df", "#0f7b6c", "#bf8700", "#cf222e", "#57606a"];
