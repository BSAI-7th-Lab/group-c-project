"""Tests for the GIS and risk pipeline (GC-9, GC-10, GC-11, GC-21, GC-31).

    cd gis
    python -m pytest -q tests
"""

import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import build_grid  # noqa: E402
import build_scenarios  # noqa: E402
import grid_def as G  # noqa: E402
import osm  # noqa: E402
from cog_window import read_window  # noqa: E402
from risk_pso import auc, normalise, pso  # noqa: E402
from travel_time import tobler_kmh  # noqa: E402


def test_grid_cells_are_100_m_and_round_trip():
    assert G.DLAT * G.M_PER_DEG_LAT == pytest.approx(100, abs=0.5)
    assert G.DLON * G.M_PER_DEG_LON == pytest.approx(100, abs=0.5)
    lat, lon = G.latlon_of(np.array([0, 100, G.ROWS - 1]), np.array([0, 50, G.COLS - 1]))
    r, c = G.cell_of(lat, lon)
    assert r.tolist() == [0, 100, G.ROWS - 1] and c.tolist() == [0, 50, G.COLS - 1]
    assert G.cell_of(G.NORTH + 0.01, G.WEST + 0.01)[0] == -1             # outside -> -1


def _write_cog(path, arr, west, north, res, **kw):
    import rasterio
    from rasterio.transform import from_origin
    with rasterio.open(path, "w", driver="GTiff", width=arr.shape[1], height=arr.shape[0], count=1, dtype=arr.dtype,
                       crs="EPSG:4326", transform=from_origin(west, north, res, res), tiled=True,
                       blockxsize=256, blockysize=256, **kw) as d:
        d.write(arr, 1)


@pytest.mark.parametrize("dtype,kw", [("float32", {"compress": "deflate", "predictor": 3}),
                                      ("uint8", {"compress": "lzw"}),
                                      ("int16", {"compress": "deflate", "predictor": 2})])
def test_cog_tiles_decode_like_rasterio(tmp_path, monkeypatch, dtype, kw):
    """download_data.py fetches only the tiles over the park; cog_window decodes them."""
    import download_data as D
    import http.server
    import re
    import threading

    arr = (np.add.outer(np.arange(1024), 3 * np.arange(1024)) % 251).astype(dtype)
    f = tmp_path / "t.tif"
    _write_cog(f, arr, 72.8, 33.9, 0.0005, **kw)
    data = f.read_bytes()

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            a, b = (int(x) for x in re.match(r"bytes=(\d+)-(\d+)", self.headers["Range"]).groups())
            part = data[a:b + 1]                          # like S3: past the end, send what there is
            self.send_response(206)
            self.send_header("Content-Length", str(len(part)))
            self.end_headers()
            self.wfile.write(part)

        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setattr(D, "RAW", tmp_path)
    monkeypatch.setattr(D, "LOG", tmp_path / "log.txt")
    assert D.fetch_cog_window("x", f"http://127.0.0.1:{srv.server_address[1]}/t.tif")
    srv.shutdown()
    out, (lon0, sx, lat0, sy) = read_window(tmp_path / "cog_x")
    c0, r0 = round((lon0 - 72.8) / 0.0005), round((33.9 - lat0) / 0.0005)
    assert np.array_equal(out, arr[r0:r0 + out.shape[0], c0:c0 + out.shape[1]])
    assert lon0 <= G.WEST and lat0 >= G.NORTH                          # covers the grid's north-west corner


def test_slope_and_aspect_of_a_tilted_plane():
    rr = np.mgrid[0:G.ROWS, 0:G.COLS][0]
    plane = 1000.0 - 10.0 * rr                                         # 10 m higher per 100 m northward
    slope, aspect = build_grid.slope_aspect(plane)
    assert np.allclose(slope[5:-5, 5:-5], np.degrees(np.arctan(0.1)), atol=0.1)
    assert np.allclose(aspect[5:-5, 5:-5], 180.0, atol=0.5)            # the face looks south
    flat_slope, flat_aspect = build_grid.slope_aspect(np.zeros((G.ROWS, G.COLS)))
    assert (flat_aspect == -1).all() and (flat_slope == 0).all()


def test_auc_matches_its_definition():
    scores = np.array([0.1, 0.4, 0.35, 0.8])
    labels = np.array([0, 0, 1, 1])
    assert auc(scores, labels) == pytest.approx(0.75)                  # 3 of 4 pairs ranked right
    assert auc(np.ones(4), labels) == pytest.approx(0.5)               # ties count half
    with pytest.raises(ValueError):
        auc(scores, np.zeros(4))


def test_weights_are_non_negative_and_sum_to_one():
    w = normalise(np.array([-0.2, 0.3, 0.0, 0.5]))
    assert w.sum() == pytest.approx(1) and (w >= 0).all() and w[0] == pytest.approx(0.2)
    assert normalise(np.zeros(3)).tolist() == pytest.approx([1 / 3] * 3)


def test_pso_recovers_a_known_weighting():
    rng = np.random.default_rng(0)
    F = rng.random((3000, 3))
    y = (F @ np.array([0.7, 0.0, 0.3]) + 0.05 * rng.standard_normal(3000)) > 0.6
    best, best_auc, curve = pso(lambda p: auc(F @ normalise(p), y), dims=3, n_particles=15, iterations=30)
    w = normalise(best)
    assert best_auc > 0.95 and w[1] < 0.1 and w[0] > w[2] > 0.1
    assert curve == sorted(curve)                                       # best so far only improves


def test_roads_are_rasterised_with_their_speed():
    road = {"highway": "primary", "coords": [(G.latlon_of(50, 10)[0], G.latlon_of(50, 10)[1]),
                                             (G.latlon_of(50, 60)[0], G.latlon_of(50, 60)[1])]}
    trail = {"highway": "path", "coords": [(G.latlon_of(20, 30)[0], G.latlon_of(20, 30)[1]),
                                           (G.latlon_of(40, 30)[0], G.latlon_of(40, 30)[1])]}
    speed, foot = osm.rasterize_roads([road, trail])
    assert (speed[50, 10:61] == osm.SPEED_KMH["primary"]).all()
    assert foot[20:41, 30].all() and not foot[50, 30]
    assert speed[0, 0] == 0


def test_tobler_walking_speed():
    assert tobler_kmh(np.array([-0.05]))[0] == pytest.approx(6.0)
    assert tobler_kmh(np.array([0.5]))[0] < 1.0


def test_wind_direction_mean_wraps_round_north():
    assert build_scenarios.circular_mean([350, 10]) == pytest.approx(0, abs=1e-6) or \
        build_scenarios.circular_mean([350, 10]) == pytest.approx(360, abs=1e-6)
    assert build_scenarios.circular_mean([80, 100]) == pytest.approx(90)


def test_ignition_points_are_high_risk_and_spread_out():
    risk = np.zeros((G.ROWS, G.COLS))
    risk[60, 100] = 1.0
    risk[61, 101] = 0.99                                               # too close to the first
    risk[60, 200] = 0.9
    ok = np.ones((G.ROWS, G.COLS), bool)
    picks = build_scenarios.ignition_points(risk, ok, ok, np.zeros((G.ROWS, G.COLS)))
    assert (60, 100) in picks and (60, 200) in picks and (61, 101) not in picks
    assert all(np.hypot(a[0] - b[0], a[1] - b[1]) >= build_scenarios.MIN_SEP_CELLS
               for i, a in enumerate(picks) for b in picks[i + 1:])
