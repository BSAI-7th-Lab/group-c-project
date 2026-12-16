// Margalla Wildfire Planner dashboard.
//   GC-36  risk layer, click-to-ignite, wind controls, fire animation
//   GC-37  unit positions, crew routes, result charts, polish
//   GC-44  real park grid, boundary and learned risk layer (data/park/)
//   GC-46  ACO crew routes along the roads and trails
//          action plan: what to do, in order, and where to start

import { API_BASE, DEMO_PATH, FRAME_MS, METHOD_LABELS, PARK_PATH, UNIT_COLOURS } from "./config.js";
import { barChart, lineChart } from "./charts.js";
import { connect } from "./data.js";
import {
  CELL_NONE, FIRE_RGBA, GridGeo, actionSteps, compassName, countState, fireState, formatMinutes, matchScenario,
  nearestScenario, paint, riskColour, routeLatLngs, routeSummary, scenarioLabel, sideText,
} from "./grid.js";
import { createMap, loadBoundary } from "./map.js";

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const METHOD_ORDER = ["none", "random", "greedy", "gwo", "pso"];

const state = {
  source: null, grid: null, geo: null, scenarios: [],
  ignition: null, scenario: null, runs: {}, shown: null,
  step: 0, timer: null,
};

// Leaflet comes from frontend/vendor and is integrity-checked. If the browser
// blocked it, say so instead of leaving a blank map.
if (typeof window.L === "undefined") {
  $("map").innerHTML = '<div class="map-error"><b>The map library did not load.</b>'
    + "<p>Reload with Ctrl + Shift + R. If the map is still blank, restore frontend/vendor "
    + "from GitHub (see frontend/README.md, Troubleshooting).</p></div>";
  $("status").textContent = "The map could not start.";
  $("source-badge").textContent = "Map failed";
  throw new Error("Leaflet did not load (blocked or missing frontend/vendor/leaflet-1.9.4/leaflet.js)");
}

const map = createMap("map");
const layers = {
  risk: null, fire: null,
  ignition: L.layerGroup().addTo(map),
  candidates: L.layerGroup().addTo(map),
  stations: L.layerGroup().addTo(map),
  units: L.layerGroup().addTo(map),
  routes: L.layerGroup().addTo(map),
};

// ---------------------------------------------------------------- helpers

function setStatus(text, kind = "info") {
  const el = $("status");
  el.textContent = text;
  el.dataset.kind = kind;
}

// "−73%" for less burned than no response, "+5%" for more, "0%" for the same.
function changeLabel(value, base) {
  const pct = Math.round(100 * (value / base - 1));
  return pct === 0 ? "0%" : `${pct < 0 ? "−" : "+"}${Math.abs(pct)}%`;
}

function haPerCell() {
  return (state.grid.cell_m * state.grid.cell_m) / 10000;
}

function controls() {
  return {
    windDir: Number($("wind-dir").value),
    windSpeed: Number($("wind-speed").value),
    units: Number($("units").value),
    method: $("method").value,
  };
}

// A canvas the size of the grid, shown as an image overlay; one pixel per cell.
function rasterLayer(opacity) {
  const { rows, cols, bounds } = state.grid;
  const canvas = document.createElement("canvas");
  canvas.width = cols;
  canvas.height = rows;
  const ctx = canvas.getContext("2d");
  const img = ctx.createImageData(cols, rows);
  const overlay = L.imageOverlay(canvas.toDataURL(), bounds, { opacity, className: "raster", interactive: false });
  return {
    overlay,
    draw(colourOf) {
      paint(img.data, rows * cols, colourOf);
      ctx.putImageData(img, 0, 0);
      overlay.setUrl(canvas.toDataURL());
    },
  };
}

// ---------------------------------------------------------------- map controls

const WindControl = L.Control.extend({
  options: { position: "topright" },
  onAdd() {
    const div = L.DomUtil.create("div", "wind-compass");
    div.innerHTML = `<div class="compass-ring"><span class="compass-n">N</span><div class="compass-arrow" id="compass-arrow"></div></div>
      <div class="compass-text" id="compass-text"></div>`;
    div.setAttribute("aria-hidden", "true");
    return div;
  },
});

const LegendControl = L.Control.extend({
  options: { position: "bottomright" },
  onAdd() {
    const div = L.DomUtil.create("div", "legend");
    div.innerHTML = `<div class="legend-title">Fire risk</div>
      <div class="legend-ramp"></div><div class="legend-ends"><span>low</span><span>high</span></div>
      <div class="legend-row"><span class="sw sw-burning"></span>burning</div>
      <div class="legend-row"><span class="sw sw-burned"></span>burned</div>
      <div class="legend-row"><span class="sw sw-block"></span>unit's suppressed area</div>
      <div class="legend-row"><span class="sw sw-route"></span>crew route</div>
      <div class="legend-row"><span class="sw sw-station"></span>fire station</div>`;
    return div;
  },
});

function updateCompass() {
  const { windDir, windSpeed } = controls();
  $("wind-dir-out").textContent = windDir;
  $("wind-speed-out").textContent = windSpeed;
  const arrow = $("compass-arrow");
  if (arrow) arrow.style.transform = `rotate(${windDir}deg)`;
  const text = $("compass-text");
  if (text) text.textContent = `${windSpeed} km/h → ${windDir}°`;
}

// ---------------------------------------------------------------- base layers

function drawRisk() {
  const { risk } = state.grid;
  layers.risk = rasterLayer(Number($("risk-opacity").value) / 100);
  layers.risk.draw((i) => riskColour(risk[i]));
  if ($("risk-toggle").checked) layers.risk.overlay.addTo(map);
  layers.fire = rasterLayer(0.95);
  layers.fire.overlay.addTo(map);
}

function drawStations() {
  for (const s of state.grid.stations) {
    const icon = L.divIcon({ className: "station-icon", html: "", iconSize: [12, 12] });
    L.marker(state.geo.cellCentre(s.row, s.col), { icon, keyboard: false })
      .bindTooltip(esc(s.name), { direction: "top" })
      .addTo(layers.stations);
  }
}

function drawCandidates() {
  layers.candidates.clearLayers();
  const seen = new Set();
  for (const s of state.scenarios) {
    const key = s.ignition.join(",");
    if (seen.has(key)) continue;
    seen.add(key);
    L.circleMarker(state.geo.cellCentre(...s.ignition), {
      radius: 7, color: "#b23a1e", weight: 2, dashArray: "3 3", fillOpacity: 0.05, interactive: false,
    }).addTo(layers.candidates);
  }
}

function drawIgnition() {
  layers.ignition.clearLayers();
  if (!state.ignition) return;
  const icon = L.divIcon({ className: "ignition-icon", html: "<span></span>", iconSize: [18, 18] });
  L.marker(state.geo.cellCentre(...state.ignition), { icon, keyboard: false })
    .bindTooltip("Ignition point", { direction: "top" })
    .addTo(layers.ignition);
}

// ---------------------------------------------------------------- scenario selection

function resetRuns() {
  state.runs = {};
  state.shown = null;
  stopAnimation();
  layers.fire.draw(() => [0, 0, 0, 0]);
  layers.units.clearLayers();
  layers.routes.clearLayers();
  renderResults();
  renderPlayback();
}

// Demo: choose the pre-computed scenario for the current ignition and wind.
function pickDemoScenario(cell) {
  const { windDir } = controls();
  const meta = nearestScenario(state.scenarios, cell, windDir);
  if (!meta) return;
  const changed = !state.scenario || state.scenario.id !== meta.id;
  state.scenario = meta;
  state.ignition = meta.ignition;
  if (meta.wind_dir_deg !== windDir) $("wind-dir").value = meta.wind_dir_deg;
  $("wind-speed").value = meta.wind_speed_kmh;
  $("units").value = String(meta.n_units);
  updateCompass();
  drawIgnition();
  $("scenario").value = meta.id;
  if (changed) resetRuns();
}

// ---------------------------------------------------------------- pre-computed scenarios

function fillScenarioPicker() {
  const select = $("scenario");
  for (const s of state.scenarios) {
    const opt = document.createElement("option");
    opt.value = s.id;
    opt.textContent = scenarioLabel(s);
    select.appendChild(opt);
  }
  select.disabled = state.scenarios.length === 0;
}

// Show which pre-computed scenario (if any) the current settings match.
function syncScenarioPicker() {
  const { windDir, windSpeed, units } = controls();
  const hit = matchScenario(state.scenarios, state.ignition, windDir, windSpeed, units);
  $("scenario").value = hit ? hit.id : "";
}

function onScenarioPicked() {
  const meta = state.scenarios.find((s) => s.id === $("scenario").value);
  if (!meta) return;
  $("wind-dir").value = meta.wind_dir_deg;
  $("wind-speed").value = meta.wind_speed_kmh;
  $("units").value = String(meta.n_units);
  updateCompass();
  state.ignition = meta.ignition;
  state.scenario = meta;
  drawIgnition();
  resetRuns();
  map.panTo(state.geo.cellCentre(...meta.ignition));
  setStatus(`Scenario ${meta.id} loaded. Simulate the fire or plan a response; the results come from the pre-computed file at once.`);
  updateButtons();
}

function onMapClick(e) {
  const cell = state.geo.cellAt(e.latlng.lat, e.latlng.lng);
  if (!cell) return setStatus("That point is outside the model grid.", "warn");
  if (state.source.mode === "demo") {
    pickDemoScenario(cell);
    const moved = cell[0] !== state.ignition[0] || cell[1] !== state.ignition[1];
    setStatus(moved
      ? "Demo data: moved to the nearest pre-computed ignition point (dashed circles). Any cell works with the live API."
      : "Ignition point set. Simulate the fire or plan a response.");
  } else {
    if (!state.grid.burnable[state.geo.index(...cell)]) return setStatus("Nothing burns there. Pick a cell inside the park.", "warn");
    state.ignition = cell;
    drawIgnition();
    resetRuns();
    syncScenarioPicker();
    setStatus("Ignition point set. Simulate the fire or plan a response."
      + ($("scenario").value ? " This matches a pre-computed scenario, so results come at once." : ""));
  }
  updateButtons();
}

function onWindOrUnitsChange() {
  updateCompass();
  if (state.source.mode === "demo") {
    if (!state.ignition) return;
    const want = controls().windDir;
    pickDemoScenario(state.ignition);
    if (state.scenario.wind_dir_deg !== want) {
      setStatus(`Demo data has winds of ${[...new Set(state.scenarios.filter((s) => s.ignition.join() === state.ignition.join()).map((s) => s.wind_dir_deg))].join("°, ")}° for this point; showing the nearest.`);
    }
  } else if (state.ignition) {
    resetRuns();
    syncScenarioPicker();
    setStatus("Scenario changed. Simulate the fire or plan a response again.");
  }
}

// ---------------------------------------------------------------- running

async function getRun(method) {
  if (state.runs[method]) return state.runs[method];
  const { windDir, windSpeed, units } = controls();
  const precomputed = state.source.mode === "api"
    ? matchScenario(state.scenarios, state.ignition, windDir, windSpeed, units) : null;
  if (state.source.mode === "demo" || precomputed) {
    // the whole scenario file at once, so the chart can compare all five methods
    const data = await state.source.scenario(state.source.mode === "demo" ? state.scenario : precomputed);
    Object.assign(state.runs, data.runs);
  } else {
    const req = { ignition: state.ignition, wind_dir_deg: windDir, wind_speed_kmh: windSpeed };
    state.runs[method] = method === "none"
      ? await state.source.simulate(req)
      : await state.source.optimize({ ...req, n_units: units, method });
  }
  return state.runs[method];
}

async function runAndShow(method) {
  if (!state.ignition) return setStatus("Click the map to set an ignition point first.", "warn");
  setBusy(true);
  setStatus(method === "none" ? "Simulating the fire…" : `Planning the response with ${METHOD_LABELS[method]}…`);
  try {
    const run = await getRun(method);
    if (method !== "none" && !state.runs.none && state.source.mode === "api") await getRun("none");
    showRun(method, run);
    const ha = (run.burned_cells * haPerCell()).toFixed(0);
    setStatus(method === "none"
      ? `No response: this fire run burned ${ha} ha in ${formatMinutes(run.steps * run.minutes_per_step)}. The chart shows the average over the fitness runs.`
      : `${METHOD_LABELS[method]} plan shown. Press play to watch the fire with the units in place.`);
  } catch (err) {
    setStatus(`Could not get results: ${err.message}`, "error");
  } finally {
    setBusy(false);
  }
}

function setBusy(busy) {
  document.body.classList.toggle("busy", busy);
  $("simulate").disabled = busy || !state.ignition;
  $("plan").disabled = busy || !state.ignition;
}

function updateButtons() {
  setBusy(false);
}

// ---------------------------------------------------------------- units and routes

function showRun(method, run) {
  state.shown = { method, run };
  layers.units.clearLayers();
  layers.routes.clearLayers();
  const stations = Object.fromEntries(state.grid.stations.map((s) => [s.id, s]));

  (run.routes || []).forEach((route, k) => {
    const colour = UNIT_COLOURS[k % UNIT_COLOURS.length];
    const onRoads = Array.isArray(route.coords) && route.coords.length > 1;
    // ACO routes follow the real roads and trails (solid); grid shortest paths are dashed
    L.polyline(routeLatLngs(route, state.geo), {
      color: colour, weight: onRoads ? 4 : 3, opacity: 0.9, dashArray: onRoads ? null : "6 5", interactive: false,
    }).addTo(layers.routes);
    const st = stations[route.station];
    route.stationName = route.station_name || (st && st.name) || route.station;
  });

  (run.cells || []).forEach(([r, c], k) => {
    const colour = UNIT_COLOURS[k % UNIT_COLOURS.length];
    L.rectangle(state.geo.blockBounds(r, c), { color: colour, weight: 1.5, fillOpacity: 0.12, interactive: false })
      .addTo(layers.units);
    const icon = L.divIcon({
      className: "unit-icon",
      html: `<span style="background:${colour}">${k + 1}</span>`,
      iconSize: [22, 22],
    });
    const route = (run.routes || [])[k];
    const arrival = run.arrival_minutes ? run.arrival_minutes[k] : null;
    L.marker(state.geo.cellCentre(r, c), { icon, keyboard: false })
      .bindPopup(`<b>Unit ${k + 1}</b><br>${route ? `From ${esc(route.stationName || route.station)}<br>` : ""}`
        + `${arrival !== null ? `Arrives after ${formatMinutes(arrival)}` : ""}`
        + `${route && route.method === "aco" ? `<br>Crew route: ${esc(routeSummary(route))}` : ""}`
        + `${route && route.fire_detour ? "<br>The route detours around the fire" : ""}`
        + `${route && route.fire_aware && route.min_fire_distance_m != null
          ? `<br>Closest to the fire on the way: ${route.min_fire_distance_m} m` : ""}`)
      .addTo(layers.units);
  });

  const first = state.ignition && actionSteps(run, state.geo, state.ignition, controls().windDir, state.runs.none)[0];
  if (first && !first.standby) {
    // a pulsing ring around that unit's marker, with a small tag just above it
    const icon = L.divIcon({ className: "start-icon", html: "<i></i><span>Start</span>", iconSize: [36, 36] });
    L.marker(state.geo.cellCentre(...first.cell), { icon, keyboard: false, interactive: false, zIndexOffset: 1000 })
      .addTo(layers.units);
  }

  state.step = 0;
  renderPlayback();
  renderResults();
  play();
}

// ---------------------------------------------------------------- animation

function drawFrame() {
  if (!state.shown) return;
  const n = state.grid.rows * state.grid.cols;
  const fire = state.shown.run;
  const cells = fire.ignited;
  const st = fireState(cells, n, state.step);
  layers.fire.draw((i) => (st[i] === CELL_NONE ? [0, 0, 0, 0] : FIRE_RGBA[st[i]]));
  const { burning, burned } = countState(st);
  $("time-out").textContent = formatMinutes(state.step * fire.minutes_per_step);
  $("burn-out").textContent = `${((burning + burned) * haPerCell()).toFixed(0)} ha burned in this run · ${burning} cells burning`;
  $("step").value = state.step;
}

function renderPlayback() {
  const box = $("playback");
  if (!state.shown) {
    box.hidden = true;
    return;
  }
  box.hidden = false;
  $("step").max = state.shown.run.steps;
  $("shown-label").textContent = METHOD_LABELS[state.shown.method];
  drawFrame();
}

function play() {
  stopAnimation();
  if (!state.shown) return;
  if (state.step >= state.shown.run.steps) state.step = 0;
  $("play").textContent = "Pause";
  state.timer = setInterval(() => {
    if (state.step >= state.shown.run.steps) return stopAnimation();
    state.step += 1;
    drawFrame();
  }, FRAME_MS);
}

function stopAnimation() {
  if (state.timer) clearInterval(state.timer);
  state.timer = null;
  $("play").textContent = "Play";
}

// ---------------------------------------------------------------- action plan

// Whether the crew beats the fire to its spot (times from the no-response fire run).
function reachText(step) {
  if (step.standby) return " In this simulated run the fire never reaches this spot (fire spread is random, so other runs can differ); the crew guards it in case the fire grows.";
  if (step.fireMinutes == null || step.minutes == null) return "";
  const lead = step.fireMinutes - step.minutes;
  return lead >= 0
    ? ` Without a response, this simulated fire would get there after ${formatMinutes(step.fireMinutes)}, ${Math.round(lead) === 0 ? "so the crew arrives just in time." : `so the crew is in place ${formatMinutes(lead)} early.`}`
    : ` The fire gets there first (after ${formatMinutes(step.fireMinutes)}), so this crew stops it spreading further.`;
}

// "What to do": the shown plan as numbered steps, first crew to arrive first.
function actionPlan() {
  if (!state.shown || state.shown.method === "none" || !state.ignition) return "";
  const run = state.shown.run;
  if (!run.cells || !run.cells.length) return "";
  const { windDir, windSpeed } = controls();
  const steps = actionSteps(run, state.geo, state.ignition, windDir, state.runs.none);
  const items = steps.map((step, i) => {
    const start = i === 0 && !step.standby;
    const colour = UNIT_COLOURS[(step.unit - 1) % UNIT_COLOURS.length];
    const who = `Unit ${step.unit}${step.station ? ` from ${esc(step.station)}` : ""}`;
    const when = step.minutes != null ? `arrives in <b>${formatMinutes(step.minutes)}</b> and ` : "";
    return `<li class="${start ? "first" : ""}${step.standby ? " standby" : ""}">
      ${start ? '<span class="start-tag">Start here</span>' : ""}${step.standby ? '<span class="standby-tag">Standby</span>' : ""}
      <span class="dot" style="background:${colour}"></span><b>${who}</b>: ${when}works ${step.side === "origin" ? "at " : step.side === "flank" ? "on " : ""}${sideText(step)}.
      ${reachText(step)}${step.detour ? " Its route goes around the fire." : ""}</li>`;
  }).join("");

  const ha = haPerCell();
  const burned = (m) => (state.runs[m].mean_burned_cells ?? state.runs[m].burned_cells) * ha;
  const outcome = state.runs.none
    ? `<p class="plan-outcome">Expected result: about <b>${burned(state.shown.method).toFixed(0)} ha</b> burned instead of
      ${burned("none").toFixed(0)} ha with no response
      (<b>${changeLabel(burned(state.shown.method), burned("none"))}</b>, mean over the fitness seeds).</p>`
    : "";

  return `<div class="action-plan">
    <h3>What to do</h3>
    <p>The wind (${windSpeed} km/h) pushes the fire toward the <b>${compassName(windDir)}</b>, so that side grows fastest.
      Send all ${steps.length} crews now; they start work in this order:</p>
    <ol>${items}</ol>
    ${outcome}
    <p class="hint">Plan found by ${esc(METHOD_LABELS[state.shown.method])}. Each crew stops the fire in its square on the map once it arrives.</p>
  </div>`;
}

// ---------------------------------------------------------------- results panel

function renderResults() {
  const box = $("results");
  const methods = METHOD_ORDER.filter((m) => state.runs[m]);
  if (!methods.length) {
    box.innerHTML = `<p class="hint">Run a simulation or plan a response to see results.</p>`;
    return;
  }
  const ha = haPerCell();
  const burned = (m) => (state.runs[m].mean_burned_cells ?? state.runs[m].burned_cells) * ha;
  const base = state.runs.none ? burned("none") : null;
  const shown = state.shown && state.shown.method;

  const bars = barChart(methods.map((m) => ({
    label: METHOD_LABELS[m].replace(" (downwind arc)", ""),
    value: burned(m),
    note: base && m !== "none" ? changeLabel(burned(m), base) : "",
    highlight: m === shown,
  })), { unit: "ha", title: "Burned area (mean over the fitness seeds)" });

  const curves = ["pso", "gwo"].filter((m) => state.runs[m] && (state.runs[m].history || []).length > 1);
  const conv = curves.length ? lineChart(curves.map((m) => ({ name: METHOD_LABELS[m], values: state.runs[m].history, cls: `line-${m}` })),
    { title: "Convergence (best fitness, lower is better)", xLabel: "iteration", yLabel: "F(x)" }) : "";

  let unitsTable = "";
  if (state.shown && state.shown.run.cells && state.shown.run.cells.length) {
    const run = state.shown.run;
    const hasAco = (run.routes || []).some((r) => r.method === "aco");
    const rows = run.cells.map((_, k) => {
      const route = (run.routes || [])[k];
      const colour = UNIT_COLOURS[k % UNIT_COLOURS.length];
      return `<tr><td><span class="dot" style="background:${colour}"></span>${k + 1}</td>
        <td>${esc(route ? route.stationName || route.station : "–")}</td>
        <td>${run.arrival_minutes ? formatMinutes(run.arrival_minutes[k]) : "–"}</td>
        ${hasAco ? `<td>${esc(routeSummary(route))}</td>` : ""}</tr>`;
    }).join("");
    unitsTable = `<table class="units"><caption>${esc(METHOD_LABELS[state.shown.method])} plan</caption>
      <thead><tr><th>Unit</th><th>From</th><th>Arrives</th>${hasAco ? "<th>Crew route</th>" : ""}</tr></thead>
      <tbody>${rows}</tbody></table>
      <p class="hint">${run.n_evals ? `${run.n_evals} fitness evaluations · ${run.runtime_s.toFixed(1)} s` : ""}
      ${hasAco ? "<br>Arrives: travel-time map the optimizer uses. Crew route: ACO along the roads and trails, steering clear of this run's fire, compared with the shortest road route (Dijkstra)." : ""}</p>`;
  }
  box.innerHTML = actionPlan() + unitsTable + bars + conv;
}

// ---------------------------------------------------------------- start-up

async function start() {
  updateCompass();
  new WindControl().addTo(map);
  new LegendControl().addTo(map);
  updateCompass();

  const params = new URLSearchParams(location.search);
  const apiBase = params.has("demo") ? null : params.get("api") || API_BASE;
  // ?data=demo forces the synthetic demo grid; otherwise the real park data (GC-44) when it has been built
  const dataPaths = params.get("data") === "demo" ? [DEMO_PATH] : [PARK_PATH, DEMO_PATH];
  const { source, warning } = await connect(apiBase, dataPaths, { quiet: !params.get("api") });
  state.source = source;

  try {
    state.grid = await source.grid();
    state.scenarios = await source.scenarios();
  } catch (err) {
    setStatus(`Could not load the grid: ${err.message}. Build the demo data with "python -m demo.build_demo" in backend/.`, "error");
    return;
  }
  state.geo = new GridGeo(state.grid);
  const realGrid = state.grid.demo === false;
  $("source-badge").textContent = source.mode === "api" ? "Live API"
    : realGrid ? "Pre-computed · real park grid" : "Demo data (synthetic)";
  $("source-badge").dataset.mode = source.mode;
  $("data-note").textContent = realGrid
    ? "Real 100 m grid: Copernicus DEM, ESA WorldCover, OpenStreetMap roads and trails; risk learned with PSO from NASA FIRMS fires."
    : source.mode === "demo" ? "Synthetic demo grid: the layers are made up until the real park data is built." : "";
  drawRisk();
  drawStations();
  drawCandidates();
  fillScenarioPicker();
  const boundary = await loadBoundary(map);
  map.fitBounds(boundary ? boundary.getBounds() : state.grid.bounds, { padding: [10, 10] });

  if (source.mode === "demo") {
    $("units").disabled = true;
    $("wind-speed").disabled = true;
    $("units").title = $("wind-speed").title = "Fixed in the demo data; free with the live API";
  }
  map.on("click", onMapClick);
  const hint = state.scenarios.length ? " Dashed circles mark the pre-computed scenarios." : "";
  setStatus(warning || "Click the map to set an ignition point, or choose a pre-computed scenario." + hint,
    warning ? "warn" : "info");
  renderResults();
}

// ---------------------------------------------------------------- wiring

$("risk-toggle").addEventListener("change", (e) => {
  if (!layers.risk) return;
  if (e.target.checked) layers.risk.overlay.addTo(map);
  else layers.risk.overlay.remove();
});
$("risk-opacity").addEventListener("input", (e) => layers.risk && layers.risk.overlay.setOpacity(e.target.value / 100));
$("wind-dir").addEventListener("input", updateCompass);
$("wind-dir").addEventListener("change", onWindOrUnitsChange);
$("wind-speed").addEventListener("input", updateCompass);
$("wind-speed").addEventListener("change", onWindOrUnitsChange);
$("units").addEventListener("change", onWindOrUnitsChange);
$("scenario").addEventListener("change", onScenarioPicked);
$("simulate").addEventListener("click", () => runAndShow("none"));
$("plan").addEventListener("click", () => runAndShow(controls().method));
$("method").addEventListener("change", () => { if (state.shown && state.shown.method !== "none") runAndShow(controls().method); });
$("play").addEventListener("click", () => (state.timer ? stopAnimation() : play()));
$("step").addEventListener("input", (e) => { stopAnimation(); state.step = Number(e.target.value); drawFrame(); });

start();
