"""Wind threads at three drawing densities, computed when a run is asked for.

A streamline is advected through a deflection field built from the same
outlines the 2.5D boxes extrude. Every extruded box is solid: where the inlet
bearing heads into a wall, that inward part is removed and the line slides
along the facade, so it runs down the street rather than through the block.
The line rides the local roof, so it takes the height of the street it is in
and climbs toward a taller block. The box height is the model's, so the line
uses the same metre. Its speed is the inlet times one minus the upwind
building fraction. The far view seeds a few long threads. The close view seeds
many short ones along the building edge. Same rule, different spacing.

This is not a CFD solve, not OpenFOAM, and not a velocity ratio.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from app.services.design_metrics import _TRAVEL

STATUS = "SCREENING_WIND_THREADS_NOT_A_CFD_SOLVE"
NOTE = (
    "Threads follow the 2.5D outlines. Every extruded box turns the thread "
    "aside, and the line slides along the facade instead of crossing it. The "
    "line rides the local roof: street height in a low street, climbing to a "
    "taller block's own height, up to 100 m. A closer view draws a finer "
    "sheet. Not a CFD solve and not a velocity ratio."
)

# Any extruded box is solid. The 2.5D set starts at 3 m.
_BLOCK_M = 3.0
# Street floor. A line rides this high where the roof around it is lower, so
# a 6 m shed does not put the channel on the pavement.
_OPEN_M = 8.0
# How far the sideways push from a wall carries, in metres.
_DEFLECT_M = 12.0
# Most vertices one thread carries. Longer lines are thinned evenly.
_MAX_POINTS = 200
# Specs are written for a 5 m cell: spacing, longest walk, street floor,
# cap, only beside buildings, thread cap.
# A finer grid scales the cell counts so the metres stay the same.
# The floor is the street height. The line rides the local roof: a maximum of
# the box heights over about 15 m, smoothed over about 18 m, so it takes the
# height of the street it is in and ramps toward a taller block. The cap is
# the tallest city tile, 99.9 m (402material8_0), just above the sandbox
# towers at 94 m. Those sandbox heights are the 90th percentile of the same
# tiles: the two towers are 94 m against a 99 m peak (ratio 1.05) and the
# ordinary tall blocks are 40–45 m against a peak near 50 m (ratio about
# 1.15). The drawn box is already that height, so the line uses it directly.
_MODEL_CAP_M = 100.0
_SPECS = (
    ("district", 12, 180, _OPEN_M, _MODEL_CAP_M, False, 48),
    ("street", 6, 70, _OPEN_M, _MODEL_CAP_M, False, 180),
    ("building", 3, 28, _OPEN_M, _MODEL_CAP_M, True, 260),
    ("facade", 2, 32, _OPEN_M, _MODEL_CAP_M, True, 320),
)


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


def _ease_agl(values: list[float], step_m: float) -> list[float]:
    """Stop a thread jumping the height of a wall between two cells."""
    if len(values) < 2:
        return values
    eased = [values[0]]
    for height in values[1:]:
        previous = eased[-1]
        if height > previous + step_m:
            height = previous + step_m
        elif height < previous - step_m:
            height = previous - step_m
        eased.append(height)
    return eased


def _east_north(direction: str) -> tuple[float, float]:
    """The inlet bearing as a unit vector in the grid's east/north axes."""
    dr, dc = _TRAVEL[direction]
    east = float(dc)
    north = float(-dr)
    length = math.hypot(east, north)
    return east / length, north / length


def _deflection_field(
    blocked: np.ndarray, direction: str, cell_m: float,
) -> tuple[np.ndarray, np.ndarray]:
    """Unit flow per cell: the inlet bearing, slid along any wall it meets.

    The distance to the nearest box gives a normal pointing away from that
    wall. Near a wall the field blends from the free bearing to a tangent
    along the face, with a small outward share, so a thread runs down the
    street instead of into the block and does not stall head-on. The blend
    fades out over about 12 m, so open air is a straight bearing. This is a
    screening deflection, not a pressure solve.
    """
    from scipy.ndimage import distance_transform_edt

    spacing = max(float(cell_m), 0.25)
    distance = distance_transform_edt(~np.asarray(blocked, dtype=bool), sampling=spacing)
    grad_row, grad_col = np.gradient(distance)
    norm = np.hypot(grad_col, grad_row)
    safe = norm > 1e-9
    divisor = np.where(safe, norm, 1.0)
    # East is +col; north is -row.
    normal_east = np.where(safe, grad_col / divisor, 0.0)
    normal_north = np.where(safe, -grad_row / divisor, 0.0)

    east, north = _east_north(direction)
    u = np.full(distance.shape, east, dtype=np.float64)
    v = np.full(distance.shape, north, dtype=np.float64)
    weight = np.exp(-np.maximum(distance - spacing, 0.0) / _DEFLECT_M)
    # Rotate the normal by a quarter turn to get the two wall tangents. Take
    # the one the inlet is already heading down, so a thread never doubles
    # back on itself.
    tangent_east = -normal_north
    tangent_north = normal_east
    along = u * tangent_east + v * tangent_north
    sign = np.where(along >= 0.0, 1.0, -1.0)
    slide_east = tangent_east * sign
    slide_north = tangent_north * sign
    # Blend from the free bearing (weight 0) to a slide along the face
    # (weight 1). A head-on thread keeps moving instead of stalling, and the
    # outward share holds it a little off the wall.
    u = (1.0 - weight) * u + weight * (0.86 * slide_east + 0.30 * normal_east)
    v = (1.0 - weight) * v + weight * (0.86 * slide_north + 0.30 * normal_north)
    magnitude = np.hypot(u, v)
    magnitude = np.where(magnitude > 1e-9, magnitude, 1.0)
    u = u / magnitude
    v = v / magnitude
    u[blocked] = 0.0
    v[blocked] = 0.0
    return u, v


def _ceiling_field(height: np.ndarray, cell_m: float) -> np.ndarray:
    """Roof height to fly at: the local roof, decaying with distance.

    A maximum filter at a growing radius, scaled down as the radius grows,
    gives a field that is the height of the nearest roof and falls away from
    it over about 15 m. In a street the neighbouring roof therefore fills the
    gap, and a thread climbs toward a tower over 20–30 m instead of stepping
    at the wall. Open ground stays at zero and takes the street floor.
    """
    from scipy.ndimage import maximum_filter

    spacing = max(float(cell_m), 0.25)
    source = np.asarray(height, dtype=np.float32)
    ceiling = np.zeros(source.shape, dtype=np.float32)
    for radius_m in (0.0, 5.0, 10.0, 15.0, 20.0, 25.0, 30.0, 35.0, 40.0, 45.0):
        reach = max(0, int(round(radius_m / spacing)))
        top = maximum_filter(source, size=2 * reach + 1, mode="nearest")
        # Flat over the width of a street, then a falloff so a tower's lift
        # reaches the line gradually rather than at its footprint edge.
        past = max(radius_m - 12.0, 0.0)
        gain = math.exp(-(past * past) / (2.0 * 15.0 * 15.0))
        ceiling = np.maximum(ceiling, top * gain)
    return ceiling


def _sample(field: np.ndarray, u: float, v: float) -> float:
    """Sample a raster at a normalised position, clamped to the edge.

    Normalised rather than in cells so the one coarse ceiling field can be
    read while walking the fine grid.
    """
    rows, cols = field.shape
    c = min(max(u * cols - 0.5, 0.0), cols - 1.0001)
    r = min(max(v * rows - 0.5, 0.0), rows - 1.0001)
    c0 = int(math.floor(c))
    r0 = int(math.floor(r))
    c1 = min(c0 + 1, cols - 1)
    r1 = min(r0 + 1, rows - 1)
    fx = c - c0
    fy = r - r0
    return float(
        field[r0, c0] * (1 - fx) * (1 - fy)
        + field[r0, c1] * fx * (1 - fy)
        + field[r1, c0] * (1 - fx) * fy
        + field[r1, c1] * fx * fy
    )


def _advect(
    lon0: float,
    lat0: float,
    grids: Any,
    u: np.ndarray,
    v: np.ndarray,
    blocked: np.ndarray,
    step_m: float,
    max_m: float,
) -> list[tuple[float, float]]:
    """Walk one streamline through the deflection field.

    Second-order (midpoint) steps of about a third of a cell, so the drawn
    line is a curve, not a staircase. The walk stops at a wall or the edge.
    """
    x0, y0, x1, y1 = grids.bounds
    cols = float(grids.cols)
    rows = float(grids.rows)
    cell_m = max(float(getattr(grids, "cell_area_m2", 25.0)) ** 0.5, 0.25)
    step = step_m / cell_m
    col = (lon0 - x0) / (x1 - x0) * cols
    row = (y1 - lat0) / (y1 - y0) * rows

    def free(fc: float, fr: float) -> bool:
        c = int(fc)
        r = int(fr)
        if c < 0 or r < 0 or c >= grids.cols or r >= grids.rows:
            return False
        return not bool(blocked[r, c])

    path: list[tuple[float, float]] = []
    if not free(col, row):
        return path
    for _ in range(max(4, int(max_m / max(step_m, 0.1)))):
        path.append((
            x0 + col / cols * (x1 - x0),
            y1 - row / rows * (y1 - y0),
        ))
        # Midpoint of a step, then the full step from that direction.
        mid_col = col + _sample(u, col / cols, row / rows) * step * 0.5
        mid_row = row - _sample(v, col / cols, row / rows) * step * 0.5
        next_col = col + _sample(u, mid_col / cols, mid_row / rows) * step
        next_row = row - _sample(v, mid_col / cols, mid_row / rows) * step
        if not free(next_col, next_row):
            break
        col, row = next_col, next_row
    return path


def _features(
    grids: Any,
    height: np.ndarray,
    blocked: np.ndarray,
    wind: np.ndarray,
    direction: str,
    name: str,
    spacing: int,
    max_steps: int,
    floor: float,
    cap_m: float,
    near_only: bool,
    cap: int,
    flow: tuple[np.ndarray, np.ndarray] | None = None,
    roof: np.ndarray | None = None,
) -> list[dict[str, Any]]:
    lon, lat = _centres(grids)
    near = _near_open(blocked) if near_only else None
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
    cell_m = max(float(getattr(grids, "cell_area_m2", 25.0)) ** 0.5, 0.25)
    u, v = _deflection_field(blocked, direction, cell_m) if flow is None else flow
    ceiling = _ceiling_field(height, cell_m) if roof is None else roof
    step_m = 1.5
    features: list[dict[str, Any]] = []
    for seed in seeds:
        row, col = seed
        walked = _advect(
            float(lon[col]), float(lat[row]), grids, u, v, blocked,
            step_m, max_steps * cell_m,
        )
        if len(walked) < 6:
            continue
        x0, y0, x1, y1 = grids.bounds
        coords = []
        speeds = []
        for point_lon, point_lat in walked:
            nu = (point_lon - x0) / (x1 - x0)
            nv = (y1 - point_lat) / (y1 - y0)
            roof_m = _sample(ceiling, nu, nv)
            height_m = max(floor, min(cap_m, roof_m))
            coords.append([point_lon, point_lat, height_m])
            speeds.append(_sample(wind, nu, nv))
        # The ceiling is already smooth; this keeps a one-cell hut from
        # producing a vertical tick where the max filter steps.
        eased = _ease_agl([point[2] for point in coords], max(0.4, cell_m * 0.8))
        for point, z in zip(coords, eased):
            point[2] = round(z, 2)
        # A long district line does not need a vertex every metre and a half.
        # Keep the ends and thin the middle so the payload stays small.
        if len(coords) > _MAX_POINTS:
            stride = int(math.ceil(len(coords) / _MAX_POINTS))
            thinned = coords[::stride]
            if thinned[-1] != coords[-1]:
                thinned.append(coords[-1])
            coords = thinned
        features.append({
            "type": "Feature",
            "properties": {
                "layer": name,
                "speedMps": round(float(np.mean(speeds)), 2),
                "aglM": round(float(np.mean([point[2] for point in coords])), 2),
            },
            "geometry": {
                "type": "LineString",
                "coordinates": [
                    [round(point[0], 6), round(point[1], 6), point[2]]
                    for point in coords
                ],
            },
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
    floor: float,
    near_only: bool,
    cap: int,
    cap_m: float | None = None,
    flow: tuple[np.ndarray, np.ndarray] | None = None,
    roof: np.ndarray | None = None,
) -> dict[str, Any]:
    # Every extruded box is solid. The flight height is separate: a short box
    # still turns the thread, and the line then sits under that eave.
    blocked = np.asarray(height) >= _BLOCK_M
    features = _features(
        grids, np.asarray(height), blocked, np.asarray(wind, dtype=np.float64), direction,
        name, spacing, max_steps, float(floor),
        float(_MODEL_CAP_M if cap_m is None else cap_m), near_only, cap, flow, roof,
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
    """Outline massing at 5 m, and a 1.25 m sheet through the gaps."""
    from app.services.design_metrics import rasterise_outline_height
    from app.services.run_service import _SkinGrid, _skin_masses
    from app.services.surface_balance import local_wind_field

    masses = _skin_masses(scene_id, features)
    height = rasterise_outline_height(masses, grids)
    minimum = min(0.3, float(inlet_mps) * 0.5)
    local = local_wind_field(height, direction, float(inlet_mps), minimum)
    fine = _SkinGrid(grids, 4)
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
    """Four layers. Street and the two close layers may sit on a finer grid.

    Spacing and walk length are specified for a 5 m cell. A finer grid keeps
    the same metres, so the line follows the outline instead of a coarser stair.
    """
    if direction not in _TRAVEL:
        raise ValueError(f"wind direction {direction!r} is not an eight-point bearing")
    fields: dict[tuple[int, int], tuple[tuple[np.ndarray, np.ndarray], np.ndarray]] = {}

    def field_for(target: Any, target_height: np.ndarray) -> tuple[tuple[np.ndarray, np.ndarray], np.ndarray]:
        """One deflection field and one ceiling per grid, shared by its layers."""
        key = (int(target.rows), int(target.cols))
        if key not in fields:
            spacing = max(float(getattr(target, "cell_area_m2", 25.0)) ** 0.5, 0.25)
            blocked = np.asarray(target_height) >= _BLOCK_M
            fields[key] = _deflection_field(blocked, direction, spacing)
        return fields[key]

    # The roof field is smooth, so one pass on the working grid serves the
    # fine sheet as well. Sampling is normalised, so the two agree.
    coarse_cell = max(float(getattr(grids, "cell_area_m2", 25.0)) ** 0.5, 0.25)
    roof = _ceiling_field(np.asarray(height), coarse_cell)

    layers: dict[str, Any] = {}
    for name, spacing, max_steps, floor, cap_m, near_only, cap in _SPECS:
        fine = (
            name != "district"
            and close_grids is not None
            and close_height is not None
            and close_wind is not None
        )
        target = close_grids if fine else grids
        target_height = close_height if fine else height
        target_wind = close_wind if fine else wind
        cell = max(float(getattr(target, "cell_area_m2", 25.0)) ** 0.5, 0.5)
        scale = 5.0 / cell
        spacing_cells = max(2, int(round(spacing * scale)))
        walk_cells = max(8, int(round(max_steps * scale)))
        flow = field_for(target, target_height)
        layers[name] = trace_layer(
            target, target_height, target_wind, direction,
            name, spacing_cells, walk_cells, floor, near_only, cap, cap_m,
            flow, roof,
        )
    return {
        "status": STATUS,
        "note": NOTE,
        "direction": direction,
        "inletMps": round(float(inlet_mps), 3),
        "layers": layers,
    }
