// Small dependency-free SVG charts for the results panel (GC-37).
// Each function returns an SVG string, so it can be tested without a browser.

const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

function niceMax(v) {
  if (v <= 0) return 1;
  const p = 10 ** Math.floor(Math.log10(v));
  return [1, 2, 2.5, 5, 10].map((m) => m * p).find((m) => m >= v);
}

// Horizontal bars. items: [{label, value, note?, highlight?}]
export function barChart(items, { width = 268, unit = "", title = "" } = {}) {
  const rowH = 26, labelW = 92, top = title ? 22 : 4, valueW = 70;
  const plotW = width - labelW - valueW;
  const max = niceMax(Math.max(...items.map((d) => d.value), 0));
  const height = top + items.length * rowH + 4;
  const rows = items.map((d, k) => {
    const y = top + k * rowH;
    const w = Math.max(1, (d.value / max) * plotW);
    const cls = d.highlight ? "bar bar-hi" : "bar";
    return `<g class="bar-row">
      <text class="bar-label" x="${labelW - 6}" y="${y + 16}" text-anchor="end">${esc(d.label)}</text>
      <rect class="${cls}" x="${labelW}" y="${y + 5}" width="${w.toFixed(1)}" height="${rowH - 10}" rx="2"/>
      <text class="bar-value" x="${labelW + w + 4}" y="${y + 16}">${esc(d.value.toFixed(0))}${unit ? " " + esc(unit) : ""}${d.note ? ` <tspan class="bar-note">${esc(d.note)}</tspan>` : ""}</text>
    </g>`;
  });
  return `<svg class="chart" viewBox="0 0 ${width} ${height}" role="img" aria-label="${esc(title || "bar chart")}">
    ${title ? `<text class="chart-title" x="0" y="13">${esc(title)}</text>` : ""}
    ${rows.join("")}
  </svg>`;
}

// Line chart. series: [{name, values, cls}] plotted against index (iteration).
export function lineChart(series, { width = 268, height = 150, title = "", xLabel = "", yLabel = "" } = {}) {
  const left = 40, right = 8, top = title ? 22 : 8, bottom = 30;
  const plotW = width - left - right, plotH = height - top - bottom;
  const all = series.flatMap((s) => s.values);
  if (!all.length) return "";
  let lo = Math.min(...all), hi = Math.max(...all);
  if (hi === lo) { hi += 1; lo -= 1; }
  const pad = (hi - lo) * 0.08; lo -= pad; hi += pad;
  const n = Math.max(...series.map((s) => s.values.length));
  const x = (i) => left + (n > 1 ? (i / (n - 1)) * plotW : plotW / 2);
  const y = (v) => top + (1 - (v - lo) / (hi - lo)) * plotH;
  const ticks = [lo, (lo + hi) / 2, hi].map((v) =>
    `<text class="axis-tick" x="${left - 4}" y="${(y(v) + 3).toFixed(1)}" text-anchor="end">${v.toFixed(0)}</text>
     <line class="grid-line" x1="${left}" x2="${left + plotW}" y1="${y(v).toFixed(1)}" y2="${y(v).toFixed(1)}"/>`).join("");
  const lines = series.map((s) => {
    const pts = s.values.map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(" ");
    return `<polyline class="line ${esc(s.cls || "")}" points="${pts}" fill="none"/>`;
  }).join("");
  const legend = series.map((s, k) =>
    `<g transform="translate(${left + k * 70},${height - 6})"><line class="line ${esc(s.cls || "")}" x1="0" x2="14" y1="-4" y2="-4"/><text class="legend" x="18" y="0">${esc(s.name)}</text></g>`).join("");
  return `<svg class="chart" viewBox="0 0 ${width} ${height}" role="img" aria-label="${esc(title || "line chart")}">
    ${title ? `<text class="chart-title" x="0" y="13">${esc(title)}</text>` : ""}
    ${ticks}
    ${lines}
    <text class="axis-label" x="${left + plotW}" y="${top + plotH + 12}" text-anchor="end">${esc(xLabel)}</text>
    <text class="axis-label" x="2" y="${top - 2 + (title ? 0 : 6)}">${esc(yLabel)}</text>
    ${legend}
  </svg>`;
}
