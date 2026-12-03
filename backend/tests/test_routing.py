"""Tests for the road graph (GC-18), ACO (GC-27) and the fire-aware cost (GC-28).

Small hand-made OSM answer and grid, so the tests run without the real data.
"""

import json
import math

import numpy as np
import pytest

from routing.aco import aco_route, corridor
from routing.fire_aware import FireAwareCost
from routing.road_graph import RoadGraph, tobler_kmh
from routing.router import Router, routes_geojson

ROWS, COLS = 40, 60
SOUTH, WEST, NORTH, EAST = 33.70, 72.90, 33.736, 72.9648        # 0.0009 x 0.00108 deg cells


def lat_of(r):
    return NORTH - (r + 0.5) * (NORTH - SOUTH) / ROWS


def lon_of(c):
    return WEST + (c + 0.5) * (EAST - WEST) / COLS


def way(wid, hw, cells):
    return {"type": "way", "id": wid, "tags": {"highway": hw},
            "geometry": [{"lat": lat_of(r), "lon": lon_of(c)} for r, c in cells]}


@pytest.fixture()
def files(tmp_path):
    """A ladder of roads: a fast road along the bottom, a slow track on top, rungs between them,
    and a dead-end footpath up a hill."""
    els = [way(1, "primary", [(35, c) for c in range(2, 58, 4)]),
           way(2, "track", [(10, c) for c in range(2, 58, 4)])]
    for k, c in enumerate(range(2, 58, 12)):
        els.append(way(10 + k, "tertiary", [(35, c), (22, c), (10, c)]))
    els.append(way(30, "path", [(10, 26), (5, 27), (2, 28)]))
    osm = tmp_path / "osm.json"
    osm.write_text(json.dumps({"elements": els}))
    grid = tmp_path / "grid"
    grid.mkdir()
    rr = np.mgrid[0:ROWS, 0:COLS][0]
    np.save(grid / "elevation.npy", (500 + 10.0 * (ROWS - rr)).astype(np.float32))     # rises to the north
    (grid / "meta.json").write_text(json.dumps({"cell_m": 100, "bounds": [SOUTH, WEST, NORTH, EAST]}))
    st = tmp_path / "stations.json"
    st.write_text(json.dumps([{"id": "S1", "name": "West", "lat": lat_of(36), "lon": lon_of(2)},
                              {"id": "S2", "name": "East", "lat": lat_of(36), "lon": lon_of(57)}]))
    return osm, grid, st


@pytest.fixture()
def graph(files):
    return RoadGraph.from_files(*files)


def test_tobler_is_fastest_slightly_downhill():
    assert tobler_kmh(-0.05) == pytest.approx(6.0)
    assert tobler_kmh(0.0) == pytest.approx(5.04, abs=0.01)
    assert tobler_kmh(0.3) < tobler_kmh(-0.3) < tobler_kmh(0.0)


def test_graph_is_contracted_to_junctions_and_ends(graph):
    s = graph.summary()
    assert s["stations"] == 2
    # only junctions and dead ends are kept: plain road points (two neighbours) are merged away
    kept = {(round(lat, 6), round(lon, 6)) for lat, lon in graph.pos.values()}
    assert (round(lat_of(35), 6), round(lon_of(6), 6)) not in kept          # a point along the main road
    assert (round(lat_of(22), 6), round(lon_of(14), 6)) not in kept         # the middle of a rung
    assert (round(lat_of(35), 6), round(lon_of(14), 6)) in kept             # a junction
    assert (round(lat_of(2), 6), round(lon_of(28), 6)) in kept              # the dead end of the trail
    # every merged edge keeps its geometry from one node to the other
    for u, edges in graph.adj.items():
        for e in edges:
            assert e.coords[0] == graph.pos[u] and e.coords[-1] == graph.pos[e.to]


def test_uphill_costs_more_than_downhill_on_a_trail(graph):
    top = graph.nearest_node(lat_of(2), lon_of(28))
    (u, e), = [(u, e) for u, edges in graph.adj.items() for e in edges if e.to == top]
    back = graph.edge(top, u)
    assert e.foot and e.minutes > back.minutes            # climbing north is slower than coming down


def test_dijkstra_prefers_the_fast_road(graph):
    s1 = graph.station_node["S1"]
    target = graph.nearest_node(lat_of(35), lon_of(50))
    path, minutes = graph.dijkstra(s1, target)
    assert path[0] == s1 and path[-1] == target
    assert minutes == pytest.approx(graph.path_cost(path))
    lats = [graph.pos[n][0] for n in path]
    assert min(lats) < lat_of(30)                         # stays on the bottom road, never climbs to the track


def test_aco_finds_the_dijkstra_route(graph):
    s1 = graph.station_node["S1"]
    target = graph.nearest_node(lat_of(10), lon_of(50))
    _, best = graph.dijkstra(s1, target)
    res = aco_route(graph, s1, target, n_ants=20, iterations=40, seed=3)
    assert res.path[0] == s1 and res.path[-1] == target
    assert res.minutes == pytest.approx(graph.path_cost(res.path))
    assert res.minutes <= best * 1.03                     # within 3 % of optimal
    assert res.convergence == sorted(res.convergence, reverse=True)   # best-so-far never gets worse
    assert all(b in {e.to for e in graph.adj[a]} for a, b in zip(res.path, res.path[1:]))   # connected


def test_textbook_heuristic_still_reaches_the_target(graph):
    s2 = graph.station_node["S2"]
    target = graph.nearest_node(lat_of(10), lon_of(2))
    res = aco_route(graph, s2, target, iterations=20, heuristic="edge", seed=1)
    assert res.path and res.path[-1] == target and math.isfinite(res.minutes)


def test_corridor_keeps_both_ends(graph):
    a, b = graph.station_node["S1"], graph.station_node["S2"]
    area = corridor(graph, a, b)
    assert a in area and b in area and len(area) <= len(graph.pos)


def test_fire_aware_route_avoids_a_burning_road(files, graph):
    # the fire has already taken the middle of the bottom road when the crew would get there
    ignite = np.full((ROWS, COLS), -1)
    ignite[30:40, 20:40] = 0
    cost = FireAwareCost(ignite, graph.grid, minutes_per_step=5.0)
    s1 = graph.station_node["S1"]
    target = graph.nearest_node(lat_of(35), lon_of(54))
    plain = aco_route(graph, s1, target, iterations=30, seed=0)
    aware = aco_route(graph, s1, target, iterations=30, seed=0, edge_cost=cost)
    assert cost.min_distance(graph, plain.path) == 0.0           # straight through the fire
    assert cost.min_distance(graph, aware.path) > 0.0            # goes round by the track
    assert graph.path_cost(aware.path) > graph.path_cost(plain.path)


def test_router_output_and_geojson(files):
    router = Router.load(files[0], files[1], files[2],
                         aco_kwargs={"iterations": 20})
    out = router.route(5, 27)
    assert out["station"] in ("S1", "S2") and out["method"] == "aco"
    assert out["minutes"] >= out["dijkstra_minutes"] - 1e-6
    assert out["path"][-1] == [5, 27] and len(out["coords"]) >= 2
    gj = routes_geojson([out])
    coords = gj["features"][0]["geometry"]["coordinates"]
    assert coords[0] == [out["coords"][0][1], out["coords"][0][0]]   # GeoJSON is lon, lat
