// Data sources for the dashboard. Both return the JSON shapes documented in
// backend/optimizer/export.py, so the rest of the app does not care which one it has.
//
// DemoSource  pre-computed scenarios in data/demo/ (fixed ignition points and winds)
// ApiSource   the FastAPI backend (GC-33): any ignition cell, any wind, any method

async function getJSON(url, options) {
  const res = await fetch(url, options);
  if (!res.ok) throw new Error(`${res.status} ${res.statusText} (${url})`);
  return res.json();
}

export class DemoSource {
  constructor(path) {
    this.mode = "demo";
    this.path = path;
    this.cache = new Map();
  }

  grid() {
    return getJSON(`${this.path}/grid.json`);
  }

  async scenarios() {
    return (await getJSON(`${this.path}/scenarios.json`)).scenarios;
  }

  // All five runs of a pre-computed scenario.
  async scenario(meta) {
    if (!this.cache.has(meta.id)) this.cache.set(meta.id, getJSON(`${this.path}/${meta.file}`));
    return this.cache.get(meta.id);
  }
}

export class ApiSource {
  constructor(base) {
    this.mode = "api";
    this.base = base.replace(/\/$/, "");
  }

  grid() {
    return getJSON(`${this.base}/grid`);
  }

  async scenarios() {
    try {
      return (await getJSON(`${this.base}/scenarios`)).scenarios || [];
    } catch {
      return [];
    }
  }

  post(path, body) {
    return getJSON(`${this.base}${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  }

  simulate(req) {
    return this.post("/simulate", req);
  }

  optimize(req) {
    return this.post("/optimize", req);
  }
}

// API if it answers, otherwise the demo data. Returns {source, warning}.
export async function connect(apiBase, demoPath) {
  if (apiBase) {
    const api = new ApiSource(apiBase);
    try {
      await api.grid();
      return { source: api, warning: null };
    } catch (err) {
      return { source: new DemoSource(demoPath), warning: `API not reachable (${err.message}); showing demo data.` };
    }
  }
  return { source: new DemoSource(demoPath), warning: null };
}
