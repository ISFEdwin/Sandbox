"""Wind threads walk around a building. The close layer draws more of them."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.wind_layers import (  # noqa: E402
    STATUS,
    _steps,
    _trace,
    trace_layer,
    wind_picture,
)


def test_a_thread_steps_around_the_building() -> None:
    height = np.zeros((30, 30))
    height[12:18, 12:18] = 40.0
    wind = np.full((30, 30), 3.0)
    path, speeds = _trace((10, 14), _steps("N"), height > 0, wind, 24)
    assert len(path) >= 4
    assert all(height[r, c] == 0 for r, c in path)
    assert max(r for r, _c in path) > 18
    assert min(speeds) > 0


class _Grid:
    bounds = (113.99, 22.43, 114.00, 22.44)
    rows = 40
    cols = 40
    cell_area_m2 = 25.0


def test_the_close_layer_draws_more_threads_than_the_far_layer() -> None:
    height = np.zeros((40, 40))
    height[15:25, 15:25] = 40.0
    wind = np.full((40, 40), 3.0)
    grid = _Grid()
    far = trace_layer(grid, height, wind, "N", "district", 16, 40, 18.0, False, 40)
    close = trace_layer(grid, height, wind, "N", "building", 3, 16, 3.0, True, 520)
    picture = wind_picture(grid, height, wind, "N", 3.0)
    assert picture["status"] == STATUS
    assert far["count"] >= 1
    assert close["count"] > far["count"]
    for feature in close["features"]:
        assert len(feature["geometry"]["coordinates"]) >= 4
