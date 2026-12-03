// Run with:  node --test frontend/tests/
import assert from "node:assert/strict";
import test from "node:test";

import { barChart, lineChart } from "../js/charts.js";
import {
  CELL_BURNED, CELL_BURNING, CELL_NONE, GridGeo, angleGap, countState, fireState, formatMinutes,
  matchScenario, nearestScenario, paint, riskColour, routeLatLngs, routeSummary, scenarioLabel,
} from "../js/grid.js";

const geo = new GridGeo({ rows: 10, cols: 20, bounds: [[33.0, 73.0], [34.0, 75.0]] });

test("row 0 is the northern edge and columns run east", () => {
  const [lat0, lng0] = geo.cellCentre(0, 0);
  const [lat9, lng19] = geo.cellCentre(9, 19);
  assert.ok(lat0 > lat9);
  assert.ok(lng19 > lng0);
  assert.deepEqual(geo.cellCentre(0, 0).map((v) => +v.toFixed(3)), [33.95, 73.05]);
});

test("cellAt is the inverse of cellCentre and rejects points outside", () => {
  for (const [r, c] of [[0, 0], [3, 7], [9, 19]]) {
    assert.deepEqual(geo.cellAt(...geo.cellCentre(r, c)), [r, c]);
  }
  assert.equal(geo.cellAt(34.5, 74), null);
  assert.equal(geo.cellAt(33.5, 72.9), null);
});

test("index and rowCol round-trip", () => {
  assert.equal(geo.index(2, 5), 45);
  assert.deepEqual(geo.rowCol(45), [2, 5]);
});

test("a unit's block covers 3 x 3 cells and is clipped at the edge", () => {
  const [[s, w], [n, e]] = geo.blockBounds(5, 5);
  assert.ok(Math.abs((n - s) - 3 * geo.dLat) < 1e-9);
  assert.ok(Math.abs((e - w) - 3 * geo.dLng) < 1e-9);
  const [[, w0], [n0]] = geo.blockBounds(0, 0);
  assert.equal(n0, geo.north);
  assert.equal(w0, geo.west);
});

test("fireState: a cell burns in its ignition step and is burned out afterwards", () => {
  const ignited = [[0, 0], [1, 1], [2, 1], [3, 2]];
  assert.deepEqual([...fireState(ignited, 5, 0)], [CELL_BURNING, CELL_NONE, CELL_NONE, CELL_NONE, CELL_NONE]);
  assert.deepEqual([...fireState(ignited, 5, 1)], [CELL_BURNED, CELL_BURNING, CELL_BURNING, CELL_NONE, CELL_NONE]);
  const end = fireState(ignited, 5, 9);
  assert.deepEqual([...end], [CELL_BURNED, CELL_BURNED, CELL_BURNED, CELL_BURNED, CELL_NONE]);
  assert.deepEqual(countState(fireState(ignited, 5, 1)), { burning: 2, burned: 1 });
});

test("risk colours: transparent outside the park, ramp ends inside", () => {
  assert.deepEqual(riskColour(null), [0, 0, 0, 0]);
  assert.deepEqual(riskColour(0), [255, 245, 190, 255]);
  assert.deepEqual(riskColour(1), [189, 0, 38, 255]);
  assert.deepEqual(riskColour(2), [189, 0, 38, 255]);
});

test("paint fills an RGBA buffer cell by cell", () => {
  const px = paint(new Uint8ClampedArray(8), 2, (i) => [i, 2, 3, 4]);
  assert.deepEqual([...px], [0, 2, 3, 4, 1, 2, 3, 4]);
});

test("angleGap wraps around north", () => {
  assert.equal(angleGap(350, 10), 20);
  assert.equal(angleGap(0, 180), 180);
  assert.equal(angleGap(-90, 270), 0);
});

test("nearestScenario prefers the closest ignition, then the closest wind", () => {
  const sc = [
    { id: "a0", ignition: [5, 5], wind_dir_deg: 0 },
    { id: "a90", ignition: [5, 5], wind_dir_deg: 90 },
    { id: "b0", ignition: [20, 30], wind_dir_deg: 0 },
  ];
  assert.equal(nearestScenario(sc, [6, 4], 80).id, "a90");
  assert.equal(nearestScenario(sc, [6, 4], 350).id, "a0");
  assert.equal(nearestScenario(sc, [19, 31], 90).id, "b0");
  assert.equal(nearestScenario([], [0, 0], 0), null);
});

test("formatMinutes", () => {
  assert.equal(formatMinutes(45), "45 min");
  assert.equal(formatMinutes(125), "2 h 05 min");
});

test("charts render SVG and escape labels", () => {
  const bars = barChart([{ label: "PSO <best>", value: 120, highlight: true, note: "−40%" }, { label: "None", value: 200 }],
    { unit: "ha", title: "Burned" });
  assert.match(bars, /^<svg/);
  assert.match(bars, /PSO &lt;best&gt;/);
  assert.match(bars, /bar bar-hi/);
  const line = lineChart([{ name: "PSO", values: [10, 8, 7], cls: "line-pso" }], { title: "Conv" });
  assert.match(line, /<polyline class="line line-pso"/);
  assert.equal(lineChart([{ name: "x", values: [] }]), "");
});

test("scenario picker label and exact match", () => {
  const sc = [
    { id: "i1_calm", ignition: [40, 20], wind_dir_deg: 45, wind_speed_kmh: 5, n_units: 4 },
    { id: "i1_strong", ignition: [40, 20], wind_dir_deg: 45, wind_speed_kmh: 30, n_units: 4 },
  ];
  assert.equal(scenarioLabel(sc[0]), "i1_calm · 5 km/h toward 45° · 4 units");
  assert.equal(matchScenario(sc, [40, 20], 45, 30, 4).id, "i1_strong");
  assert.equal(matchScenario(sc, [40, 20], 405, 5, 4).id, "i1_calm");   // 405° is 45°
  assert.equal(matchScenario(sc, [40, 20], 45, 20, 4), null);           // speed differs
  assert.equal(matchScenario(sc, [40, 20], 45, 5, 3), null);            // units differ
  assert.equal(matchScenario(sc, null, 45, 5, 4), null);
});

test("wind-change scenarios: labelled, never matched or picked by a click", () => {
  const base = { ignition: [40, 20], wind_dir_deg: 45, wind_speed_kmh: 12, n_units: 4 };
  const sc = [
    { ...base, id: "i1_change", wind_change: { step: 10, wind_dir_deg: 135 } },
    { ...base, id: "i1_moderate" },
  ];
  assert.equal(scenarioLabel(sc[0]), "i1_change · 12 km/h toward 45° · turns to 135° after 50 min · 4 units");
  assert.equal(matchScenario(sc, [40, 20], 45, 12, 4).id, "i1_moderate");
  assert.equal(nearestScenario(sc, [40, 20], 45).id, "i1_moderate");
});

test("routes: road geometry when present, else cell centres; summary text", () => {
  const geo = new GridGeo({ rows: 10, cols: 20, bounds: [[33.7, 73.0], [33.8, 73.2]] });
  const aco = { coords: [[33.71, 73.01], [33.72, 73.02]], path: [[9, 0], [8, 1]], method: "aco", minutes: 23.4, gap_pct: 1.26 };
  assert.deepEqual(routeLatLngs(aco, geo), [[33.71, 73.01], [33.72, 73.02]]);
  const cells = { path: [[0, 0], [1, 1]], minutes: 7 };
  assert.deepEqual(routeLatLngs(cells, geo), [geo.cellCentre(0, 0), geo.cellCentre(1, 1)]);
  assert.equal(routeSummary(aco), "ACO 23 min (+1.3% vs shortest)");
  assert.equal(routeSummary({ ...aco, gap_pct: 0 }), "ACO 23 min (same as shortest)");
  assert.equal(routeSummary(cells), "7 min");
  assert.equal(routeSummary(null), "");
});
