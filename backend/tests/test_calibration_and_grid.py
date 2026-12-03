"""Tests for the fire-model calibration (GC-23, GC-24) and the grid loader (GC-12, GC-14)."""

import json

import numpy as np
import pytest

from firemodel.calibration import compare, calibrate, detection_mask, dice
from firemodel.ca import PUBLISHED, simulate
from optimizer.response import NO_SUPPRESSION
from park_grid import fire_scenario, load_grid


def test_dice():
    a = np.zeros((5, 5), dtype=bool)
    b = np.zeros((5, 5), dtype=bool)
    assert dice(a, b) == 1.0                            # both empty: identical
    a[0, :4] = True
    b[0, 2:] = True
    assert dice(a, b) == pytest.approx(2 * 2 / (4 + 3))
    assert dice(a, a) == 1.0


def test_detection_mask_buffers_each_point():
    mask = detection_mask([(10, 10)], (21, 21), buffer_cells=2)
    assert mask[10, 10] and mask[8, 10] and mask[10, 12]
    assert not mask[7, 10] and not mask[8, 8]          # (8, 8) is 2.8 cells away
    assert mask.sum() == 13


def recorded_fire():
    """A 'recorded' fire made with known parameters, to check the calibration finds them."""
    sc = {"burnable": np.ones((41, 41), dtype=bool), "ignition": (20, 10), "wind_dir_deg": 90.0,
          "wind_speed_kmh": 15.0, "steps": 18, "cell_m": 100.0}
    truth = {"p_h": 0.40, "a": 0.078, "c1": 0.045, "c2": 0.131}
    observed = simulate({**sc, "params": truth}, np.full((41, 41), NO_SUPPRESSION), 99)
    return sc, observed


def test_calibration_improves_the_overlap():
    sc, observed = recorded_fire()
    result = calibrate(sc, observed, n_particles=8, iterations=8, seed=0)
    assert result["dice_calibrated"] > result["dice_published"]
    assert result["history"] == sorted(result["history"], reverse=True)    # never gets worse
    assert set(result["params"]) == {"p_h", "a", "c1", "c2"}


def test_compare_scores_each_parameter_set():
    sc, observed = recorded_fire()
    scores = compare({"published": PUBLISHED, "truth": {**PUBLISHED, "p_h": 0.40}}, sc, observed)
    assert scores["truth"] > scores["published"]


def write_grid(folder, layers, meta=None):
    folder.mkdir()
    (folder / "meta.json").write_text(json.dumps(meta or {"cell_m": 100, "bounds": [33.7, 72.9, 33.8, 73.2]}))
    for name, array in layers.items():
        np.save(folder / f"{name}.npy", array)


def test_load_grid_and_build_a_fire_scenario(tmp_path):
    cover = np.full((10, 30), 10)                        # tree cover
    cover[:, :5] = 50                                    # built-up strip
    cover[0, 5:] = 30                                    # grassland row
    write_grid(tmp_path / "grid", {"worldcover": cover, "elevation": np.zeros((10, 30))})
    grid = load_grid(tmp_path / "grid")
    assert grid.shape == (10, 30)
    sc = fire_scenario(grid, (5, 15), wind_dir_deg=90, wind_speed_kmh=20, steps=10)
    assert not sc["burnable"][:, :5].any() and sc["burnable"][:, 5:].all()
    assert sc["p_veg"][5, 15] == pytest.approx(0.4) and sc["p_veg"][0, 15] == pytest.approx(-0.3)
    burned = simulate(sc, np.full((10, 30), NO_SUPPRESSION), 0)
    assert burned[5, 15] and not burned[:, :5].any()


def test_non_burnable_layer_and_cell_lookup(tmp_path):
    rock = np.zeros((10, 30), dtype=bool)
    rock[2, 2] = True
    write_grid(tmp_path / "grid", {"non_burnable": rock})
    grid = load_grid(tmp_path / "grid")
    assert not grid.burnable()[2, 2] and grid.burnable().sum() == 299
    assert grid.cell_of(33.795, 72.905) == (0, 0)        # north-west corner
    assert grid.cell_of(33.705, 73.195) == (9, 29)       # south-east corner
    with pytest.raises(ValueError):
        grid.cell_of(34.0, 73.0)


def test_layers_with_different_shapes_are_rejected(tmp_path):
    write_grid(tmp_path / "grid", {"burnable": np.ones((10, 30)), "elevation": np.zeros((10, 29))})
    with pytest.raises(ValueError, match="different shapes"):
        load_grid(tmp_path / "grid")
