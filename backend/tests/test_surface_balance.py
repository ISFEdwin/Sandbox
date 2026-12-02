"""The bulk skin balance. It is not on the scoring path.

A missing albedo, emissivity, or transfer coefficient refuses the grid.
The Landsat field and the 134 mm/h proxy are not inputs.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.clear_sky import (  # noqa: E402
    bright_sunshine_hours,
    clear_sky_radiation_mj,
    day_of_year,
    extraterrestrial_radiation_mj,
    sunshine_scaled_flux,
)
from app.services.sandbox_model import DRAINAGE_STANDARD_MM_H  # noqa: E402
from app.services.surface_balance import (  # noqa: E402
    LAND_CLASS_NAMES,
    SCREENING_STATUS,
    SurfaceBalanceError,
    aerodynamic_resistance,
    assumption_gaps,
    beta_from_store,
    cell_contrast,
    committed_inlet,
    humidity_from_relative,
    load_assumptions,
    local_wind_field,
    skin_rgba,
    solve_skin_hour,
    stated_longwave_down,
    step_skin,
    step_with_rain,
)
from scripts._overlay_common import LAND_CLASSES  # noqa: E402

LAT = 22.431
ELEVATION_M = 10.0
# A stated fixture coefficient. It is not a TEB or SLUCM value, and it is not
# written into the site assumption card.
C_H = 0.01
C_S = 2.0e5
HOUR = 3600.0


# 50% at the air temperature. The dew point stays below the skin the fixture
# reaches, so a wet surface evaporates instead of collecting dew.
AIR_HUMIDITY = humidity_from_relative(32.0, 50.0)


def _step(**overrides: float) -> float:
    args = dict(
        temperature_c=40.0,
        net_radiation_w_m2=50.0,
        air_temperature_c=32.0,
        specific_humidity_kg_kg=AIR_HUMIDITY,
        wind_mps=5.0,
        beta=0.0,
        albedo=0.2,
        emissivity=0.95,
        heat_capacity_j_m2_k=C_S,
        bulk_transfer=C_H,
        ground_flux_w_m2=0.0,
        duration_s=HOUR,
    )
    args.update(overrides)
    return step_skin(**args)


def test_the_published_drainage_standard_is_unchanged() -> None:
    assert DRAINAGE_STANDARD_MM_H == 134.0


def test_land_class_order_matches_the_committed_raster() -> None:
    assert LAND_CLASS_NAMES == LAND_CLASSES


def test_open_cell_ends_cooler_than_a_sheltered_cell() -> None:
    open_cell = _step(wind_mps=5.0)
    sheltered = _step(wind_mps=0.5)
    assert open_cell < sheltered


def test_a_wet_cell_ends_cooler_than_a_dry_cell() -> None:
    dry = _step(beta=0.0)
    wet = _step(beta=1.0)
    assert wet < dry


def test_the_wet_dry_gap_is_larger_in_the_open() -> None:
    open_gap = _step(wind_mps=5.0, beta=0.0) - _step(wind_mps=5.0, beta=1.0)
    sheltered_gap = _step(wind_mps=0.5, beta=0.0) - _step(wind_mps=0.5, beta=1.0)
    assert open_gap > sheltered_gap > 0.0


def test_a_missing_albedo_raises() -> None:
    with pytest.raises(SurfaceBalanceError, match="albedo"):
        _step(albedo=None)


def test_resistance_falls_as_wind_rises() -> None:
    slow = float(aerodynamic_resistance(1.0, C_H))
    fast = float(aerodynamic_resistance(4.0, C_H))
    assert fast < slow


def test_a_zero_wind_is_refused() -> None:
    with pytest.raises(SurfaceBalanceError, match="wind"):
        _step(wind_mps=0.0)


def test_wetness_fraction_tracks_the_store() -> None:
    assert float(beta_from_store(0.0, 2.0)) == 0.0
    assert float(beta_from_store(2.0, 2.0)) == 1.0
    assert float(beta_from_store(1.0, 2.0)) == pytest.approx(0.5)


def test_rain_on_a_wet_cell_cools_more_than_rain_on_a_dry_cell() -> None:
    shared = dict(
        temperature_c=40.0,
        net_radiation_w_m2=50.0,
        air_temperature_c=32.0,
        specific_humidity_kg_kg=AIR_HUMIDITY,
        wind_mps=5.0,
        capacity_mm=20.0,
        rain_mm=1.0,
        albedo=0.2,
        emissivity=0.95,
        heat_capacity_j_m2_k=C_S,
        bulk_transfer=C_H,
        ground_flux_w_m2=0.0,
        duration_s=HOUR,
    )
    wet = step_with_rain(store_mm=20.0, **shared)
    dry = step_with_rain(store_mm=0.0, **shared)
    assert wet["temperatureC"] < dry["temperatureC"]
    assert wet["beta"] > dry["beta"]


def test_clear_sky_matches_the_hand_calculation_for_3_september() -> None:
    # Independent evaluation, latitude 22.431 N, day 246, elevation 10 m.
    # dr = 0.984829, declination = 0.119655, sunset hour angle = 1.620448.
    # Ra = 36.6607 MJ m-2 day-1. Rso = (0.75 + 2e-5*10) * Ra = 27.5029.
    assert day_of_year("2022-09-03") == 246
    assert day_of_year("2024-07-07") == 189
    ra = extraterrestrial_radiation_mj(LAT, 246)
    rso = clear_sky_radiation_mj(LAT, 246, ELEVATION_M)
    assert ra == pytest.approx(36.6607, abs=0.001)
    assert rso == pytest.approx(27.5029, abs=0.001)


def test_sunshine_fraction_is_read_from_the_kings_park_file() -> None:
    row = bright_sunshine_hours("2022-09-03")
    assert row["hours"] == 11.1
    flux = sunshine_scaled_flux(day="2022-09-03", latitude_deg=LAT, elevation_m=ELEVATION_M)
    assert flux["sunshineHours"] == 11.1
    assert flux["capped"] is False
    assert 0.0 < flux["sunshineFraction"] < 1.0
    assert "King's Park" in flux["construction"] or "King" in flux["distanceNote"]


def test_rotating_the_bearing_moves_the_shelter() -> None:
    height = np.zeros((5, 5), dtype=np.float64)
    height[2, 2] = 40.0
    from_north = local_wind_field(height, "N", inlet_mps=3.0, minimum_mps=0.2)
    from_south = local_wind_field(height, "S", inlet_mps=3.0, minimum_mps=0.2)
    # Row 3 is downwind of the block when the wind comes from the north.
    assert from_north["shelter"][3, 2] > from_south["shelter"][3, 2]
    assert from_south["shelter"][1, 2] > from_north["shelter"][1, 2]


def test_a_faster_inlet_widens_the_open_sheltered_gap() -> None:
    # The sheltered cell stays near calm. Only the open cell takes the faster inlet.
    # Scaling both winds by the same factor would shrink the resistance gap.
    sheltered = _step(wind_mps=0.4)
    slow_gap = sheltered - _step(wind_mps=2.0)
    fast_gap = sheltered - _step(wind_mps=6.0)
    assert fast_gap > slow_gap > 0.0


def test_the_committed_inlet_is_a_climatology() -> None:
    inlet = committed_inlet("NE")
    assert inlet["inletMps"] > 0.0
    assert "climatology" in inlet["note"]


def test_an_empty_assumption_card_refuses_the_site_grid() -> None:
    card = {
        "bulkTransfer": {"cH": None, "source": ""},
        "skinHeatCapacityJm2k": None,
        "skinHeatCapacitySource": "",
        "classes": {},
    }
    assert assumption_gaps(card)
    land = np.array([[2, 4]])
    result = solve_skin_hour(
        land,
        {"date": "2022-09-03"},
        shade=np.zeros_like(land, dtype=np.float64),
        wind_mps=np.full(land.shape, 2.0),
        assumptions=card,
    )
    assert result["status"] == "refused"
    assert result["skinC"] is None
    assert result["furtherInformation"]


def _filled_card() -> dict:
    classes = {}
    for name in LAND_CLASS_NAMES:
        classes[name] = {
            "albedo": 0.15 if name != "paved" else 0.25,
            "emissivity": 0.95,
            "source": "fixture for the coupling test, not a Hong Kong measurement",
        }
    classes["green"] = {
        "albedo": 0.22,
        "emissivity": 0.95,
        "source": "fixture for the coupling test, not a Hong Kong measurement",
    }
    return {
        "status": "STATED_SCREENING_ASSUMPTION_NOT_A_HK_MEASUREMENT",
        "bulkTransfer": {
            "cH": C_H,
            "source": "fixture coefficient, not taken from TEB or SLUCM",
        },
        "skinHeatCapacityJm2k": C_S,
        "skinHeatCapacitySource": "fixture slab capacity for the test",
        "classes": classes,
    }


def _scenario(**overrides: float | str) -> dict:
    scenario = {
        "date": "2022-09-03",
        "latitudeDeg": LAT,
        "elevationM": ELEVATION_M,
        "airTemperatureC": 32.0,
        "relativeHumidityPct": 70.0,
        "rainfallMm": 0.0,
        "initialSkinC": 36.0,
        "initialStoreMm": 0.0,
        "wetCapacityMm": 1.0,
        "longwaveDownWm2": 380.0,
        "groundFluxWm2": 0.0,
    }
    scenario.update(overrides)
    return scenario


def test_a_stated_card_returns_a_labelled_field_and_a_lower_albedo_runs_hotter() -> None:
    land = np.array([[4, 4]])
    shade = np.zeros_like(land, dtype=np.float64)
    wind = np.full(land.shape, 3.0)
    dark = _filled_card()
    dark["classes"]["paved"] = {
        "albedo": 0.05,
        "emissivity": 0.95,
        "source": "fixture for the coupling test, not a Hong Kong measurement",
    }
    pale = _filled_card()
    pale["classes"]["paved"] = {
        "albedo": 0.5,
        "emissivity": 0.95,
        "source": "fixture for the coupling test, not a Hong Kong measurement",
    }
    hot = solve_skin_hour(land, _scenario(), shade=shade, wind_mps=wind, assumptions=dark)
    cool = solve_skin_hour(land, _scenario(), shade=shade, wind_mps=wind, assumptions=pale)
    assert hot["status"] == SCREENING_STATUS
    assert "Not a forecast" in hot["warning"]
    assert hot["meanSkinC"] > cool["meanSkinC"]
    assert DRAINAGE_STANDARD_MM_H == 134.0


def test_green_versus_paved_reports_the_sign_without_editing_the_card(tmp_path: Path) -> None:
    card_path = BACKEND_DIR / "data" / "reference" / "surface_assumptions.json"
    before = card_path.read_bytes()
    land = np.array([2, 2, 4, 4])
    cooler_green = cell_contrast(np.array([30.0, 31.0, 33.0, 34.0]), land)
    assert cooler_green["sign"] == "green_cooler"
    assert cooler_green["outsideMeasuredBand"] is True
    warmer_green = cell_contrast(np.array([36.0, 36.0, 33.0, 33.0]), land)
    assert warmer_green["sign"] == "green_warmer"
    assert card_path.read_bytes() == before
    assert tmp_path is not None


def test_one_hour_on_a_cut_of_the_real_land_class() -> None:
    path = BACKEND_DIR / "data" / "landclass_hsk.npy"
    if not path.exists():
        pytest.skip("landclass raster not present")
    land = np.load(path)[:4, :4]
    result = solve_skin_hour(
        land,
        _scenario(),
        shade=np.zeros(land.shape, dtype=np.float64),
        wind_mps=np.full(land.shape, 2.5),
        assumptions=_filled_card(),
    )
    assert result["status"] == SCREENING_STATUS
    assert result["skinC"].shape == land.shape
    assert np.all(np.isfinite(result["skinC"]))
    assert DRAINAGE_STANDARD_MM_H == 134.0


def test_the_committed_card_names_every_assumption() -> None:
    card = load_assumptions()
    assert assumption_gaps(card) == []
    assert "Not a Hong Kong measurement" in card["bulkTransfer"]["source"]
    for row in card["classes"].values():
        assert "Not a Hong Kong measurement" in row["source"]
        assert 0.0 <= row["albedo"] <= 1.0
        assert 0.0 <= row["emissivity"] <= 1.0


def test_the_skin_picture_has_no_dead_band() -> None:
    picture = skin_rgba(np.array([[30.0, 40.0, 48.0]]))
    assert picture.shape == (1, 3, 4)
    assert int(picture[0, 0, 3]) == 220
    assert int(picture[0, 1, 3]) == 220
    assert int(picture[0, 0, 0]) != int(picture[0, 2, 0])


def test_a_warmer_air_temperature_raises_skin_without_pinning_it() -> None:
    land = np.array([[4, 2]])
    shade = np.zeros(land.shape, dtype=np.float64)
    wind = np.array([[4.0, 0.4]])

    def once(air: float) -> dict:
        return solve_skin_hour(
            land,
            _scenario(airTemperatureC=air, initialSkinC=air + 6.0,
                      longwaveDownWm2=stated_longwave_down(air)),
            shade=shade,
            wind_mps=wind,
        )

    cool = once(28.0)
    warm = once(33.0)
    assert cool["status"] == SCREENING_STATUS
    assert warm["meanSkinC"] > cool["meanSkinC"]
    assert warm["meanSkinC"] != pytest.approx(33.0)
    assert abs(float(warm["skinC"][0, 0]) - float(warm["skinC"][0, 1])) > 0.2


def test_the_outline_is_the_building_and_the_wind_follows_it() -> None:
    """A rotated footprint occupies its polygon. The lee of that polygon is the sheltered skin."""
    import math

    from app.services.design_metrics import (
        HEAT_SUMMER_DAY_OF_YEAR,
        SITE_LAT_DEG,
        SITE_LON_DEG,
        rasterise_outline_height,
        shade_from_outline,
    )

    rows = cols = 24
    cell_m = 5.0
    lat0 = 22.43
    metres_lat = 111_320.0
    metres_lon = 111_320.0 * math.cos(math.radians(lat0))
    dlat = cell_m / metres_lat
    dlon = cell_m / metres_lon
    west, south = 113.99, 22.43
    east = west + cols * dlon
    north = south + rows * dlat

    def cell_of(lon: float, lat: float) -> tuple[int, int]:
        col = int((lon - west) / (east - west) * cols)
        row = int((north - lat) / (north - south) * rows)
        return (min(rows - 1, max(0, row)), min(cols - 1, max(0, col)))

    grid = type("Grid", (), {
        "bounds": (west, south, east, north),
        "rows": rows,
        "cols": cols,
        "cell_area_m2": cell_m * cell_m,
        "cell_of": staticmethod(cell_of),
    })()
    centre_lon = west + (cols / 2) * dlon
    centre_lat = south + (rows / 2) * dlat
    half = 6 * cell_m
    ring = []
    for east_m, north_m in ((0, half), (half, 0), (0, -half), (-half, 0), (0, half)):
        ring.append([
            centre_lon + east_m / metres_lon,
            centre_lat + north_m / metres_lat,
        ])
    height = rasterise_outline_height([{"ring": ring, "heightM": 40.0}], grid)
    occupied = height > 0
    assert int(occupied.sum()) > 0
    # The diamond's bounding square holds the four corners the polygon does not.
    xs = [p[0] for p in ring]
    ys = [p[1] for p in ring]
    r_n, c_w = grid.cell_of(min(xs), max(ys))
    r_s, c_e = grid.cell_of(max(xs), min(ys))
    box = np.zeros_like(occupied)
    box[min(r_n, r_s):max(r_n, r_s) + 1, min(c_w, c_e):max(c_w, c_e) + 1] = True
    assert int(occupied.sum()) < int(box.sum())
    assert int((box & ~occupied).sum()) > 0

    shade = shade_from_outline(
        height, grid, SITE_LAT_DEG, SITE_LON_DEG, HEAT_SUMMER_DAY_OF_YEAR, 14.0,
    )
    assert int(shade.sum()) > 0
    assert int(shade[occupied].sum()) == 0

    slow = local_wind_field(height, "N", 2.0, 0.3)
    fast = local_wind_field(height, "N", 8.0, 0.3)
    rows_i, cols_i = np.nonzero(occupied)
    south = int(rows_i.max())
    north = int(rows_i.min())
    mid = int(np.median(cols_i))
    lee = (min(south + 1, rows - 1), mid)
    opening = (max(north - 1, 0), mid)
    assert slow["windMps"][lee] < slow["windMps"][opening]
    assert fast["windMps"][opening] - fast["windMps"][lee] > (
        slow["windMps"][opening] - slow["windMps"][lee]
    )

    land = np.full(height.shape, LAND_CLASS_NAMES.index("green"), dtype=np.int64)
    land[occupied] = LAND_CLASS_NAMES.index("paved")
    solved = solve_skin_hour(
        land,
        _scenario(airTemperatureC=30.0, initialSkinC=36.0),
        shade=shade.astype(np.float64),
        wind_mps=slow["windMps"],
        assumptions=_filled_card(),
    )
    assert solved["status"] == SCREENING_STATUS
    assert solved["skinC"][lee] > solved["skinC"][opening]


def test_a_finer_grid_splits_the_building_edge() -> None:
    """Four times the cells follows the same polygon more closely than one 5 m stamp."""
    import math

    from app.services.design_metrics import rasterise_outline_height
    from app.services.run_service import _SKIN_FACTOR, _SkinGrid

    class Coarse:
        bounds = (113.99, 22.43, 113.992, 22.432)
        rows = 40
        cols = 40
        cell_area_m2 = 25.0

        def cell_of(self, lon: float, lat: float) -> tuple[int, int]:
            x0, y0, x1, y1 = self.bounds
            col = int((lon - x0) / (x1 - x0) * self.cols)
            row = int((y1 - lat) / (y1 - y0) * self.rows)
            return (min(self.rows - 1, max(0, row)), min(self.cols - 1, max(0, col)))

    coarse = Coarse()
    fine = _SkinGrid(coarse, _SKIN_FACTOR)
    assert fine.rows == coarse.rows * _SKIN_FACTOR
    assert fine.cols == coarse.cols * _SKIN_FACTOR
    assert fine.cell_m == pytest.approx(5.0 / _SKIN_FACTOR)

    x0, y0, x1, y1 = coarse.bounds
    centre_lon = (x0 + x1) / 2
    centre_lat = (y0 + y1) / 2
    metres_lon = 111_320.0 * math.cos(math.radians(centre_lat))
    metres_lat = 111_320.0
    half = 18.0
    ring = []
    for east_m, north_m in ((0, half), (half, 0), (0, -half), (-half, 0), (0, half)):
        ring.append([
            centre_lon + east_m / metres_lon,
            centre_lat + north_m / metres_lat,
        ])
    masses = [{"ring": ring, "heightM": 30.0}]
    coarse_cells = int((rasterise_outline_height(masses, coarse) > 0).sum())
    fine_cells = int((rasterise_outline_height(masses, fine) > 0).sum())
    assert coarse_cells > 0
    assert fine_cells > coarse_cells * _SKIN_FACTOR
    # Repeating each coarse cell would multiply the count by the factor squared.
    # The outline does not do that: the edge cells are decided again.
    assert fine_cells != coarse_cells * _SKIN_FACTOR * _SKIN_FACTOR


def test_a_missing_longwave_refuses() -> None:
    land = np.array([[2]])
    scenario = _scenario()
    scenario["longwaveDownWm2"] = None
    result = solve_skin_hour(
        land,
        scenario,
        shade=np.zeros_like(land, dtype=np.float64),
        wind_mps=np.full(land.shape, 2.0),
        assumptions=_filled_card(),
    )
    assert result["status"] == "refused"
    assert result["skinC"] is None
