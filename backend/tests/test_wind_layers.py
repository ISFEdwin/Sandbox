"""Streamlines follow the 2.5D outlines, and a closer view draws a finer sheet."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.wind_layers import (  # noqa: E402
    STATUS,
    _advect,
    _ceiling_field,
    _deflection_field,
    _ease_agl,
    trace_layer,
    wind_picture,
)


class _Grid:
    """40 by 40 cells of 5 m, so the geometry and the spacing agree."""

    rows = 40
    cols = 40
    cell_area_m2 = 25.0
    bounds = (113.99, 22.43, 113.991952, 22.431809)


def _box(rows: int, cols: int, r0: int, r1: int, c0: int, c1: int, height: float) -> np.ndarray:
    field = np.zeros((rows, cols))
    field[r0:r1, c0:c1] = height
    return field


def _lonlat(grid: _Grid, row: float, col: float) -> tuple[float, float]:
    x0, y0, x1, y1 = grid.bounds
    return (
        x0 + col / grid.cols * (x1 - x0),
        y1 - row / grid.rows * (y1 - y0),
    )


def test_the_deflection_is_a_unit_vector_and_never_points_into_a_box() -> None:
    height = _box(40, 40, 16, 24, 16, 24, 40.0)
    blocked = height >= 3.0
    u, v = _deflection_field(blocked, "N", 5.0)
    magnitude = np.hypot(u, v)
    open_cells = ~blocked
    assert np.allclose(magnitude[open_cells], 1.0, atol=1e-6)
    assert np.allclose(u[blocked], 0.0)
    assert np.allclose(v[blocked], 0.0)
    # A north wind travels south, which is down the array.
    assert np.mean(v[open_cells]) < -0.5


def test_a_streamline_slides_along_the_wall_instead_of_through_it() -> None:
    height = _box(40, 40, 16, 24, 16, 24, 40.0)
    blocked = height >= 3.0
    u, v = _deflection_field(blocked, "N", 5.0)
    start = _lonlat(_Grid(), 2.0, 19.5)
    path = _advect(start[0], start[1], _Grid(), u, v, blocked, 1.75, 150.0)
    assert len(path) >= 20
    grid = _Grid()
    x0, y0, x1, y1 = grid.bounds
    rows = [int((y1 - lat) / (y1 - y0) * grid.rows) for _lon, lat in path]
    cols = [int((lon - x0) / (x1 - x0) * grid.cols) for lon, _lat in path]
    assert all(not blocked[r, c] for r, c in zip(rows, cols))
    # It reaches the far side of the block, so it went around, not through.
    assert max(rows) > 24
    # And it never wanders more than a few metres off the face it passed.
    beside = [c for r, c in zip(rows, cols) if 16 <= r < 24]
    assert beside
    assert min(min(abs(c - 16), abs(c - 23)) for c in beside) <= 3


def test_the_deflection_does_not_shift_a_line_that_misses_the_block() -> None:
    """A streamline far from any box must stay on its seed longitude."""
    height = _box(40, 40, 16, 24, 16, 24, 40.0)
    blocked = height >= 3.0
    u, v = _deflection_field(blocked, "N", 5.0)
    grid = _Grid()
    start = _lonlat(grid, 2.0, 32.5)
    path = _advect(start[0], start[1], grid, u, v, blocked, 1.75, 120.0)
    assert len(path) >= 20
    assert max(abs(lon - start[0]) for lon, _lat in path) < 1.0e-4


def test_the_street_height_is_the_roof_of_the_street_it_is_in() -> None:
    height = _box(40, 40, 10, 30, 10, 30, 14.0)
    ceiling = _ceiling_field(height, 5.0)
    assert np.isclose(ceiling[20, 20], 14.0, atol=0.1)
    # The gap beside the block carries that roof height into the street.
    assert ceiling[20, 8] > 12.0
    # Open ground far from the block falls away to the street floor.
    assert ceiling[20, 2] < 4.0


def test_the_ceiling_ramps_toward_a_tower_instead_of_stepping() -> None:
    height = _box(40, 40, 14, 26, 24, 32, 94.0)
    ceiling = _ceiling_field(height, 5.0)
    profile = [float(ceiling[20, c]) for c in range(4, 26)]
    assert max(profile) > 80.0
    steps = [abs(later - earlier) for earlier, later in zip(profile, profile[1:])]
    assert max(steps) < 20.0


def test_a_close_layer_draws_more_threads_than_the_far_layer() -> None:
    height = _box(40, 40, 15, 25, 15, 25, 40.0)
    wind = np.full((40, 40), 3.0)
    grid = _Grid()
    far = trace_layer(grid, height, wind, "N", "district", 16, 40, 8.0, False, 40)
    close = trace_layer(grid, height, wind, "N", "building", 3, 16, 8.0, True, 520)
    picture = wind_picture(grid, height, wind, "N", 3.0)
    assert picture["status"] == STATUS
    assert far["count"] >= 1
    assert close["count"] > far["count"]
    for feature in close["features"]:
        assert len(feature["geometry"]["coordinates"]) >= 6


def test_no_thread_point_enters_a_footprint() -> None:
    height = _box(40, 40, 12, 28, 16, 24, 94.0)
    wind = np.full((40, 40), 3.0)
    picture = wind_picture(_Grid(), height, wind, "NE", 3.0)
    grid = _Grid()
    x0, y0, x1, y1 = grid.bounds
    for layer in picture["layers"].values():
        for feature in layer["features"]:
            for lon, lat, _z in feature["geometry"]["coordinates"]:
                row = min(int((y1 - lat) / (y1 - y0) * grid.rows), grid.rows - 1)
                col = min(int((lon - x0) / (x1 - x0) * grid.cols), grid.cols - 1)
                assert 0 <= row < grid.rows
                assert 0 <= col < grid.cols
                assert height[row, col] < 3.0


def test_a_thread_climbs_to_the_buildings_own_height() -> None:
    height = _box(40, 40, 12, 28, 16, 24, 94.0)
    wind = np.full((40, 40), 3.0)
    picture = wind_picture(_Grid(), height, wind, "NE", 3.0)
    zs: list[float] = []
    assert picture["layers"]["district"]["count"] >= 1
    assert picture["layers"]["street"]["count"] >= 1
    for layer in picture["layers"].values():
        for feature in layer["features"]:
            for _lon, _lat, z in feature["geometry"]["coordinates"]:
                zs.append(z)
                assert 8.0 <= z <= 100.0
    assert zs
    assert max(zs) > 70.0


def test_a_thread_does_not_jump_up_the_wall_between_two_points() -> None:
    eased = _ease_agl([6.0, 6.0, 80.0, 80.0], 1.5)
    assert eased[2] - eased[1] <= 1.5
    assert eased[-1] < 12.0
