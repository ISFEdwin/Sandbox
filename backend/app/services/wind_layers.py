"""Wind threads at three drawing densities, computed when a run is asked for.

A thread walks downstream and steps sideways when the next cell is a building.
Its speed is the inlet times one minus the upwind building fraction. The far
view seeds a few long threads. The close view seeds many short ones along the
building edge. Same rule, different spacing.

This is not a CFD solve, not OpenFOAM, and not a velocity ratio.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from app.services.design_metrics import _TRAVEL

STATUS = "SCREENING_WIND_THREADS_NOT_A_CFD_SOLVE"
NOTE = (
    "Threads walk around the building outline in the selected wind. "
    "A closer view draws more of them. Not a CFD solve and not a velocity ratio."
)

# spacing in cells, longest walk, metres above ground, only beside buildings, cap
_SPECS = (
    ("district", 16, 180, 18.0, False, 40),
    ("street", 6, 56, 8.0, False, 240),
    ("building", 3, 16, 3.0, True, 520),
)


def _steps(direction: str) -> list[tuple[int, int]]:
    """Downstream first, then the two forward-sideways steps, then the sides."""
    dr, dc = _TRAVEL[direction]
    ordered = [(dr, dc), (dr, 0), (0, dc), (dr, -dc), (-dr, dc), (0, 1), (0, -1), (1, 0), (-1, 0)]
    out: list[tuple[int, int]] = []
    for step in ordered:
        if step == (0, 0) or step in out:
            continue
        # Never step back into the wind.
        if dr and step[0] == -dr and step[1] == 0:
            continue
        if dc and step[1] == -dc and step[0] == 0:
            continue
        out.append(step)
    return out


def _centres(grids: Any) -> tuple[np.ndarray, np.ndarray]:
    x0, y0, x1, y1 = grids.bounds
    cols = np.arange(grids.cols, dtype=np.float64) + 0.5
    rows = np.arange(grids.rows, dtype=np.float64) + 0.5
    lon = x0 + cols / grids.cols * (x1 - x0)
    lat = y1 - rows / grids.rows * (y1 - y0)
    return lon, lat


def _near_open(blocked: np.ndarray) -> np.ndarray:
    near = np.zeros(blocked.shape, dtype=bool)
    near[1:, :] |= blocked[:-1, :]
    near[:-1, :] |= blocked[1:, :]
    near[:, 1:] |= blocked[:, :-1]
    near[:, :-1] |= blocked[:, 1:]
    return near & ~blocked


def _trace(
    start: tuple[int, int],
    steps: list[tuple[int, int]],
    blocked: np.ndarray,
    wind: np.ndarray,
    max_steps: int,
) -> tuple[list[tuple[int, int]], list[float]]:
    rows, cols = blocked.shape
    r, c = start
    path = [(r, c)]
    seen = {(r, c)}
    speeds = [float(wind[r, c])]
    for _ in range(max_steps):
        moved = False
        for dr, dc in steps:
            nr, nc = r + dr, c + dc
            if nr < 0 or nc < 0 or nr >= rows or nc >= cols:
                continue
            if blocked[nr, nc] or (nr, nc) in seen:
                continue
            r, c = nr, nc
            seen.add((r, c))
            path.append((r, c))
            speeds.append(float(wind[r, c]))
            moved = True
            break
        if not moved:
            break
    return path, speeds


def _features(
    grids: Any,
    blocked: np.ndarray,
    wind: np.ndarray,
    direction: str,
    name: str,
    spacing: int,
    max_steps: int,
    agl: float,
    near_only: bool,
    cap: int,
) -> list[dict[str, Any]]:
    lon, lat = _centres(grids)
    near = _near_open(blocked) if near_only else None
    steps = _steps(direction)
    seeds: list[tuple[int, int]] = []
    for r in range(spacing // 2, grids.rows, spacing):
        for c in range(spacing // 2, grids.cols, spacing):
            if blocked[r, c]:
                continue
            if near is not None and not near[r, c]:
                continue
            seeds.append((r, c))
    if len(seeds) > cap:
        stride = max(1, len(seeds) // cap)
        seeds = seeds[::stride][:cap]
    features: list[dict[str, Any]] = []
    for seed in seeds:
        path, speeds = _trace(seed, steps, blocked, wind, max_steps)
        if len(path) < 4:
            continue
        coords = [
            [round(float(lon[c]), 6), round(float(lat[r]), 6), agl]
            for r, c in path
        ]
        features.append({
            "type": "Feature",
            "properties": {
                "layer": name,
                "speedMps": round(float(np.mean(speeds)), 2),
                "aglM": agl,
            },
            "geometry": {"type": "LineString", "coordinates": coords},
        })
    return features


def trace_layer(
    grids: Any,
    height: np.ndarray,
    wind: np.ndarray,
    direction: str,
    name: str,
    spacing: int,
    max_steps: int,
    agl: float,
    near_only: bool,
    cap: int,
) -> dict[str, Any]:
    blocked = np.asarray(height) > 0
    features = _features(
        grids, blocked, np.asarray(wind, dtype=np.float64), direction,
        name, spacing, max_steps, agl, near_only, cap,
    )
    return {
        "spacingCells": spacing,
        "count": len(features),
        "features": features,
    }


def picture_for_scene(
    scene_id: str,
    features: list[dict[str, Any]],
    grids: Any,
    direction: str,
    inlet_mps: float,
) -> dict[str, Any]:
    """Outline massing at 5 m, and a 2.5 m close layer beside the buildings."""
    from app.services.design_metrics import rasterise_outline_height
    from app.services.run_service import _SkinGrid, _skin_masses
    from app.services.surface_balance import local_wind_field

    masses = _skin_masses(scene_id, features)
    height = rasterise_outline_height(masses, grids)
    minimum = min(0.3, float(inlet_mps) * 0.5)
    local = local_wind_field(height, direction, float(inlet_mps), minimum)
    fine = _SkinGrid(grids, 2)
    fine_height = rasterise_outline_height(masses, fine)
    fine_local = local_wind_field(fine_height, direction, float(inlet_mps), minimum)
    picture = wind_picture(
        grids, height, local["windMps"], direction, float(inlet_mps),
        close_grids=fine,
        close_height=fine_height,
        close_wind=fine_local["windMps"],
    )
    picture["cellM"] = round((float(grids.cell_area_m2) ** 0.5), 2)
    picture["closeCellM"] = round(fine.cell_m, 2)
    return picture


def wind_picture(
    grids: Any,
    height: np.ndarray,
    wind: np.ndarray,
    direction: str,
    inlet_mps: float,
    *,
    close_grids: Any | None = None,
    close_height: np.ndarray | None = None,
    close_wind: np.ndarray | None = None,
) -> dict[str, Any]:
    """Three layers. The close layer may sit on a finer grid."""
    if direction not in _TRAVEL:
        raise ValueError(f"wind direction {direction!r} is not an eight-point bearing")
    layers: dict[str, Any] = {}
    for name, spacing, max_steps, agl, near_only, cap in _SPECS:
        if name == "building" and close_grids is not None and close_height is not None and close_wind is not None:
            layers[name] = trace_layer(
                close_grids, close_height, close_wind, direction,
                name, spacing, max_steps, agl, near_only, cap,
            )
        else:
            layers[name] = trace_layer(
                grids, height, wind, direction,
                name, spacing, max_steps, agl, near_only, cap,
            )
    return {
        "status": STATUS,
        "note": NOTE,
        "direction": direction,
        "inletMps": round(float(inlet_mps), 3),
        "layers": layers,
    }
