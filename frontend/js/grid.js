// Grid geometry and raster colouring. No Leaflet or DOM here, so it is unit-tested with Node.
//
// Same convention as the backend: row 0 is the northern edge, rows increase
// southward, columns increase eastward. Flat index = row * cols + col.

export class GridGeo {
  constructor({ rows, cols, bounds }) {
    const [[south, west], [north, east]] = bounds;
    Object.assign(this, { rows, cols, south, west, north, east });
    this.dLat = (north - south) / rows;
    this.dLng = (east - west) / cols;
  }

  index(row, col) {
    return row * this.cols + col;
  }

  rowCol(index) {
    return [Math.floor(index / this.cols), index % this.cols];
  }

  cellCentre(row, col) {
    return [this.north - (row + 0.5) * this.dLat, this.west + (col + 0.5) * this.dLng];
  }

  cellBounds(row, col) {
    return [
      [this.north - (row + 1) * this.dLat, this.west + col * this.dLng],
      [this.north - row * this.dLat, this.west + (col + 1) * this.dLng],
    ];
  }

  // The cell under a map position, or null outside the grid.
  cellAt(lat, lng) {
    const row = Math.floor((this.north - lat) / this.dLat);
    const col = Math.floor((lng - this.west) / this.dLng);
    if (row < 0 || row >= this.rows || col < 0 || col >= this.cols) return null;
    return [row, col];
  }

  // Bounds of the block of cells a unit suppresses (radius 1 = 3 x 3), clipped to the grid.
  blockBounds(row, col, radius = 1) {
    const r0 = Math.max(row - radius, 0), r1 = Math.min(row + radius, this.rows - 1);
    const c0 = Math.max(col - radius, 0), c1 = Math.min(col + radius, this.cols - 1);
    return [this.cellBounds(r1, c0)[0], this.cellBounds(r0, c1)[1]];
  }
}

export const CELL_NONE = 0, CELL_BURNING = 1, CELL_BURNED = 2;

// State of every cell at step t. ignited = [[index, step], ...]: a cell burns
// during the step it ignites and is burned out afterwards.
export function fireState(ignited, nCells, t) {
  const state = new Uint8Array(nCells);
  for (const [i, step] of ignited) {
    if (step > t) continue;
    state[i] = step === t ? CELL_BURNING : CELL_BURNED;
  }
  return state;
}

export function countState(state) {
  let burning = 0, burned = 0;
  for (const s of state) {
    if (s === CELL_BURNING) burning++;
    else if (s === CELL_BURNED) burned++;
  }
  return { burning, burned };
}

// Risk 0..1 -> RGBA on a yellow-orange-red ramp; null (outside the park) is transparent.
const RISK_STOPS = [
  [0.0, [255, 245, 190]],
  [0.5, [253, 141, 60]],
  [1.0, [189, 0, 38]],
];

export function riskColour(v, alpha = 255) {
  if (v === null || v === undefined || Number.isNaN(v)) return [0, 0, 0, 0];
  const x = Math.min(Math.max(v, 0), 1);
  for (let k = 1; k < RISK_STOPS.length; k++) {
    const [x1, c1] = RISK_STOPS[k];
    if (x <= x1) {
      const [x0, c0] = RISK_STOPS[k - 1];
      const t = (x - x0) / (x1 - x0);
      return [0, 1, 2].map((j) => Math.round(c0[j] + t * (c1[j] - c0[j]))).concat(alpha);
    }
  }
  return [...RISK_STOPS.at(-1)[1], alpha];
}

export const FIRE_RGBA = {
  [CELL_BURNING]: [255, 120, 0, 255],
  [CELL_BURNED]: [70, 30, 20, 210],
};

// Fill an RGBA pixel buffer (rows x cols) from a per-cell colour function.
export function paint(pixels, nCells, colourOf) {
  for (let i = 0; i < nCells; i++) {
    const [r, g, b, a] = colourOf(i);
    const p = i * 4;
    pixels[p] = r; pixels[p + 1] = g; pixels[p + 2] = b; pixels[p + 3] = a;
  }
  return pixels;
}

// Smallest angle between two compass directions, in degrees.
export function angleGap(a, b) {
  const d = Math.abs((((a - b) % 360) + 360) % 360);
  return Math.min(d, 360 - d);
}

// Demo mode: the pre-computed scenario closest to the clicked cell and chosen wind.
// Wind-change scenarios (GC-31) share their ignition and first wind with another
// scenario, so they are only chosen from the picker, never by a click.
export function nearestScenario(scenarios, [row, col], windDeg) {
  let best = null, bestKey = Infinity;
  for (const s of scenarios) {
    if (s.wind_change) continue;
    const dist = Math.hypot(s.ignition[0] - row, s.ignition[1] - col);
    const key = dist * 1000 + angleGap(s.wind_dir_deg, windDeg);
    if (key < bestKey) { best = s; bestKey = key; }
  }
  return best;
}

export function formatMinutes(min) {
  const h = Math.floor(min / 60), m = Math.round(min % 60);
  return h ? `${h} h ${String(m).padStart(2, "0")} min` : `${m} min`;
}

// Text for the scenario picker, e.g. "i1_calm · 5 km/h toward 45° · 4 units".
export function scenarioLabel(s) {
  const change = s.wind_change
    ? ` · turns to ${s.wind_change.wind_dir_deg}° after ${s.wind_change.step * 5} min` : "";
  return `${s.id} · ${s.wind_speed_kmh} km/h toward ${s.wind_dir_deg}°${change} · ${s.n_units} units`;
}

// The pre-computed scenario that exactly matches the current settings, or null.
// The API answers such a request from its file at once (no waiting in the live demo).
export function matchScenario(scenarios, ignition, windDir, windSpeed, units) {
  if (!ignition) return null;
  return scenarios.find((s) => !s.wind_change
    && s.ignition[0] === ignition[0] && s.ignition[1] === ignition[1]
    && angleGap(s.wind_dir_deg, windDir) < 0.05
    && Math.abs(s.wind_speed_kmh - windSpeed) < 0.05
    && s.n_units === units) || null;
}

// Crew route as map points: the road/trail geometry when the route has it (ACO
// routes, GC-46), otherwise the centres of the grid cells it passes through.
export function routeLatLngs(route, geo) {
  if (Array.isArray(route.coords) && route.coords.length > 1) return route.coords.map(([lat, lon]) => [lat, lon]);
  return (route.path || []).map(([r, c]) => geo.cellCentre(r, c));
}

// "ACO 23 min (+1.3% vs shortest)" for the units table; "" when the route has no comparison.
export function routeSummary(route) {
  if (!route || route.minutes == null) return "";
  const head = `${route.method === "aco" ? "ACO " : ""}${formatMinutes(route.minutes)}`;
  if (route.gap_pct == null) return head;
  const gap = Math.abs(route.gap_pct) < 0.05 ? "same as shortest" : `${route.gap_pct > 0 ? "+" : ""}${route.gap_pct.toFixed(1)}% vs shortest`;
  return `${head} (${gap})`;
}

// ---------------------------------------------------------------- action plan (what to do, in order)

const COMPASS = ["north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west"];

// Compass bearing in degrees (0 = north, 90 = east) from one [lat, lng] to another.
export function bearingDeg([lat1, lng1], [lat2, lng2]) {
  const dx = (lng2 - lng1) * Math.cos(((lat1 + lat2) / 2) * Math.PI / 180);
  const dy = lat2 - lat1;
  return (Math.atan2(dx, dy) * 180 / Math.PI + 360) % 360;
}

export function compassName(deg) {
  return COMPASS[Math.round((((deg % 360) + 360) % 360) / 45) % 8];
}

// Which part of the fire a unit works on, from the wind it is blowing TOWARD:
// "head" (downwind, spreads fastest), "flank" (the sides) or "back" (upwind, slowest).
export function fireSide(bearing, windDirDeg) {
  const gap = angleGap(bearing, windDirDeg);
  if (gap <= 60) return "head";
  if (gap >= 120) return "back";
  return "flank";
}

// Distance in km between two [lat, lng] points (haversine).
export function distanceKm([lat1, lng1], [lat2, lng2]) {
  const rad = Math.PI / 180;
  const a = Math.sin((lat2 - lat1) * rad / 2) ** 2
    + Math.cos(lat1 * rad) * Math.cos(lat2 * rad) * Math.sin((lng2 - lng1) * rad / 2) ** 2;
  return 2 * 6371 * Math.asin(Math.sqrt(a));
}

// Minutes until the fire first reaches the block around (row, col), from a fire
// run's ignited list ([[index, step], ...]); null if it never gets there.
export function fireReachMinutes(fire, geo, row, col, radius = 1) {
  if (!fire || !fire.ignited) return null;
  const wanted = new Set();
  for (let r = Math.max(row - radius, 0); r <= Math.min(row + radius, geo.rows - 1); r++) {
    for (let c = Math.max(col - radius, 0); c <= Math.min(col + radius, geo.cols - 1); c++) wanted.add(geo.index(r, c));
  }
  let first = null;
  for (const [i, step] of fire.ignited) {
    if (wanted.has(i) && (first === null || step < first)) first = step;
  }
  return first === null ? null : first * (fire.minutes_per_step || 0);
}

// The units of a plan as ordered steps. Every unit is sent at once; the order is when
// each one starts working. Units whose block the fire reaches (in the no-response run
// `fire`, when given) come first, by arrival; the rest are on standby at the end.
export function actionSteps(run, geo, ignition, windDirDeg, fire = null) {
  const start = geo.cellCentre(...ignition);
  const steps = (run.cells || []).map(([r, c], k) => {
    const target = geo.cellCentre(r, c);
    const route = (run.routes || [])[k] || null;
    const bearing = bearingDeg(start, target);
    const km = distanceKm(start, target);
    return {
      unit: k + 1,
      station: route ? route.station_name || route.stationName || route.station : null,
      minutes: run.arrival_minutes ? run.arrival_minutes[k] : null,
      // a unit placed on the ignition cell itself has no side
      side: km < 0.05 ? "origin" : fireSide(bearing, windDirDeg),
      direction: compassName(bearing),
      km,
      detour: Boolean(route && route.fire_detour),
      cell: [r, c],
      fireMinutes: fire ? fireReachMinutes(fire, geo, r, c) : null,
      standby: Boolean(fire) && fireReachMinutes(fire, geo, r, c) === null,
    };
  });
  return steps.sort((a, b) => a.standby - b.standby
    || (a.minutes ?? Infinity) - (b.minutes ?? Infinity) || a.unit - b.unit);
}

// Plain-English description of where a unit works (it may be waiting ahead of the fire, not on it yet).
export function sideText(step) {
  if (step.side === "origin") return "where the fire started";
  const where = `${step.direction} of where it started, ${step.km.toFixed(1)} km away`;
  if (step.side === "head") return `ahead of the fire on the downwind side (where it spreads fastest), ${where}`;
  if (step.side === "back") return `behind the fire on the upwind side (where it spreads slowest), ${where}`;
  return `the ${step.direction} side of the fire, ${where}`;
}
