"""Bulk skin-temperature step on one cell, then on a grid.

The balance is the structure named in the 2 Dec 2026 research memo, not a
copy of a Town Energy Balance or SLUCM coefficient set (those papers were
not readable):

    C_s · dT_s/dt = R_net − QH − QE − QG

Wind enters only through ``r_a = 1 / (C_h · U_local)``. Rain enters only
through a wetness fraction that scales latent heat. ``C_h``, albedo, and
emissivity are arguments. This module does not contain a site value for any
of them.

The solved field is a new screening output. It does not write the Landsat
heat picture and it does not read the 134 mm/h drainage proxy.

Air density, the specific heat of dry air, the latent heat of vaporisation,
the Stefan–Boltzmann constant, and 101.325 kPa are physical constants. They
are not fitted to Hung Shui Kiu.
"""

from __future__ import annotations

import json
from typing import Any

import numpy as np

from app.config import settings
from app.services.clear_sky import ClearSkyError, sunshine_scaled_flux

# Sea-level dry air. Stated constants, not a site measurement and not a tune.
AIR_DENSITY_KG_M3 = 1.2
DRY_AIR_CP_J_KG_K = 1004.0
LATENT_HEAT_J_KG = 2.45e6
STEFAN_BOLTZMANN = 5.670374419e-8
STANDARD_PRESSURE_KPA = 101.325

# Numerical step. Not a physical coefficient. Aerodynamic resistance is stiff
# at a high wind, so an hour is integrated in one-minute pieces.
SUBSTEP_S = 60.0

SCREENING_STATUS = "SCREENING_SURFACE_BALANCE_NOT_A_FORECAST"
SCREENING_WARNING = (
    "Solved skin temperature from a bulk surface energy balance. Screening "
    "only. Not a forecast, not air temperature, not mean radiant temperature. "
    "Albedo, emissivity, and the bulk transfer coefficient are stated "
    "assumptions when a run is allowed to proceed."
)

# Index order is the committed land-class raster. tests/test_surface_balance.py
# checks it against scripts/_overlay_common.LAND_CLASSES.
LAND_CLASS_NAMES = (
    "water", "wetland", "green", "bare", "paved", "floodable", "tank",
)


class SurfaceBalanceError(ValueError):
    """A required input is missing, or a resistance would be undefined."""


def saturation_vapour_pressure_kpa(temperature_c: Any) -> Any:
    """FAO-56 saturation vapour pressure, kPa. Temperature in Celsius."""
    t = np.asarray(temperature_c, dtype=np.float64)
    return 0.6108 * np.exp(17.27 * t / (t + 237.3))


def specific_humidity(vapour_pressure_kpa: Any, pressure_kpa: float = STANDARD_PRESSURE_KPA) -> Any:
    """Specific humidity, kg kg⁻¹, from vapour pressure."""
    e = np.asarray(vapour_pressure_kpa, dtype=np.float64)
    if np.any(e < 0.0) or np.any(e >= pressure_kpa):
        raise SurfaceBalanceError(
            "vapour pressure must sit between 0 and the air pressure"
        )
    return 0.622 * e / (pressure_kpa - e)


def humidity_from_relative(
    temperature_c: float, relative_humidity_pct: float
) -> float:
    if not 0.0 <= relative_humidity_pct <= 100.0:
        raise SurfaceBalanceError("relative humidity must be between 0 and 100")
    es = float(saturation_vapour_pressure_kpa(temperature_c))
    return float(specific_humidity(es * relative_humidity_pct / 100.0))


def aerodynamic_resistance(wind_mps: Any, bulk_transfer: float) -> Any:
    """``r_a = 1 / (C_h · U)``. ``C_h`` is the caller's stated coefficient."""
    if bulk_transfer is None or not np.isfinite(bulk_transfer) or bulk_transfer <= 0.0:
        raise SurfaceBalanceError("bulk transfer coefficient C_h is missing")
    wind = np.asarray(wind_mps, dtype=np.float64)
    if np.any(~np.isfinite(wind)) or np.any(wind <= 0.0):
        raise SurfaceBalanceError(
            "local wind must be positive; aerodynamic resistance is undefined at zero"
        )
    return 1.0 / (bulk_transfer * wind)


def beta_from_store(store_mm: Any, capacity_mm: float) -> Any:
    """Wetness fraction. Zero is dry, one is the stated capacity."""
    if capacity_mm is None or not np.isfinite(capacity_mm) or capacity_mm <= 0.0:
        raise SurfaceBalanceError("wetness capacity is missing")
    store = np.asarray(store_mm, dtype=np.float64)
    if np.any(~np.isfinite(store)) or np.any(store < 0.0):
        raise SurfaceBalanceError("wetness store must be zero or positive")
    return np.clip(store / capacity_mm, 0.0, 1.0)


def net_radiation(
    temperature_c: Any,
    shortwave_down_w_m2: Any,
    longwave_down_w_m2: Any,
    albedo: Any,
    emissivity: Any,
) -> Any:
    """``(1 − α) · R_s↓ + ε · R_l↓ − ε · σ · T⁴``. Temperatures in Celsius."""
    _require_surface(albedo, emissivity)
    ts_k = np.asarray(temperature_c, dtype=np.float64) + 273.15
    short_in = np.asarray(shortwave_down_w_m2, dtype=np.float64)
    long_in = np.asarray(longwave_down_w_m2, dtype=np.float64)
    alpha = np.asarray(albedo, dtype=np.float64)
    epsilon = np.asarray(emissivity, dtype=np.float64)
    return (1.0 - alpha) * short_in + epsilon * long_in - epsilon * STEFAN_BOLTZMANN * ts_k**4


def step_skin(
    *,
    temperature_c: float,
    net_radiation_w_m2: float,
    air_temperature_c: float,
    specific_humidity_kg_kg: float,
    wind_mps: float,
    beta: float,
    albedo: float,
    emissivity: float,
    heat_capacity_j_m2_k: float,
    bulk_transfer: float,
    ground_flux_w_m2: float,
    duration_s: float,
) -> float:
    """Advance one cell. The supplied net radiation is held for the whole step.

    Albedo and emissivity are required even though this function does not
    rebuild ``R_net``. A caller that omits them is refused. ``net_radiation``
    is where they enter the flux, and the grid solver calls it every substep.
    """
    _require_number("net radiation", net_radiation_w_m2)
    _require_number("air temperature", air_temperature_c)
    _require_number("specific humidity", specific_humidity_kg_kg)
    _require_number("skin temperature", temperature_c)
    _require_number("ground flux", ground_flux_w_m2)
    _require_surface(albedo, emissivity)
    _require_beta(beta)
    _require_capacity(heat_capacity_j_m2_k)
    if duration_s <= 0.0 or duration_s % SUBSTEP_S != 0.0:
        raise SurfaceBalanceError("duration must be a positive multiple of 60 seconds")
    updated, _store = _integrate(
        temperature_c=np.asarray(temperature_c, dtype=np.float64),
        shortwave=None,
        longwave=None,
        albedo=np.asarray(albedo, dtype=np.float64),
        emissivity=np.asarray(emissivity, dtype=np.float64),
        fixed_net=np.asarray(net_radiation_w_m2, dtype=np.float64),
        air_temperature_c=air_temperature_c,
        specific_humidity_kg_kg=specific_humidity_kg_kg,
        wind_mps=np.asarray(wind_mps, dtype=np.float64),
        bulk_transfer=bulk_transfer,
        heat_capacity_j_m2_k=heat_capacity_j_m2_k,
        ground_flux_w_m2=ground_flux_w_m2,
        store_mm=np.asarray(beta, dtype=np.float64),
        capacity_mm=1.0,
        rain_mm=0.0,
        duration_s=duration_s,
        hold_beta=True,
    )
    out = float(np.asarray(updated))
    if not np.isfinite(out):
        raise SurfaceBalanceError("skin temperature left the finite range")
    return out


def step_with_rain(
    *,
    temperature_c: float,
    net_radiation_w_m2: float,
    air_temperature_c: float,
    specific_humidity_kg_kg: float,
    wind_mps: float,
    store_mm: float,
    capacity_mm: float,
    rain_mm: float,
    albedo: float,
    emissivity: float,
    heat_capacity_j_m2_k: float,
    bulk_transfer: float,
    ground_flux_w_m2: float,
    duration_s: float,
) -> dict[str, float]:
    """One cell whose wetness store takes rain and loses evaporation.

    ``rain_mm`` is water added over ``duration_s``, spread evenly across the
    substeps. It is the same millimetre quantity the drainage ledger uses.
    """
    _require_number("net radiation", net_radiation_w_m2)
    _require_number("air temperature", air_temperature_c)
    _require_number("specific humidity", specific_humidity_kg_kg)
    _require_number("skin temperature", temperature_c)
    _require_number("ground flux", ground_flux_w_m2)
    _require_number("store", store_mm)
    _require_surface(albedo, emissivity)
    _require_capacity(heat_capacity_j_m2_k)
    _require_number("rain", rain_mm)
    if rain_mm < 0.0:
        raise SurfaceBalanceError("rain must be zero or positive")
    updated, store = _integrate(
        temperature_c=np.asarray(temperature_c, dtype=np.float64),
        shortwave=None,
        longwave=None,
        albedo=np.asarray(albedo, dtype=np.float64),
        emissivity=np.asarray(emissivity, dtype=np.float64),
        fixed_net=np.asarray(net_radiation_w_m2, dtype=np.float64),
        air_temperature_c=air_temperature_c,
        specific_humidity_kg_kg=specific_humidity_kg_kg,
        wind_mps=np.asarray(wind_mps, dtype=np.float64),
        bulk_transfer=bulk_transfer,
        heat_capacity_j_m2_k=heat_capacity_j_m2_k,
        ground_flux_w_m2=ground_flux_w_m2,
        store_mm=np.asarray(store_mm, dtype=np.float64),
        capacity_mm=capacity_mm,
        rain_mm=rain_mm,
        duration_s=duration_s,
        hold_beta=False,
    )
    beta = beta_from_store(store, capacity_mm)
    return {
        "temperatureC": float(np.asarray(updated)),
        "storeMm": float(np.asarray(store)),
        "beta": float(np.asarray(beta)),
    }


def local_wind_field(
    height_m: Any,
    direction: str,
    inlet_mps: float,
    minimum_mps: float,
) -> dict[str, Any]:
    """``U_local = inlet × (1 − shelter)``, floored at a stated minimum.

    Shelter is the existing upwind building fraction. It is not a wind speed.
    The floor exists because resistance is undefined at zero. It is an argument,
    not a measured calm.
    """
    from app.services.wind_diagnostic import _shelter_field

    if inlet_mps is None or inlet_mps <= 0.0:
        raise SurfaceBalanceError("inlet wind must be positive")
    if minimum_mps is None or minimum_mps <= 0.0:
        raise SurfaceBalanceError("minimum wind must be positive")
    if minimum_mps > inlet_mps:
        raise SurfaceBalanceError("minimum wind cannot exceed the inlet")
    shelter = np.asarray(_shelter_field(np.asarray(height_m), direction), dtype=np.float64)
    raw = float(inlet_mps) * (1.0 - shelter)
    floored = raw < float(minimum_mps)
    wind = np.maximum(raw, float(minimum_mps))
    return {
        "windMps": wind,
        "shelter": shelter,
        "cellsFloored": int(floored.sum()),
        "note": (
            "Local wind is the inlet times one minus the upwind building "
            "fraction. Cells below the stated minimum are raised to it so "
            "aerodynamic resistance stays defined. The fraction is not a "
            "velocity ratio."
        ),
    }


def committed_inlet(direction: str, season: str = "annual", height_m: int = 500) -> dict[str, Any]:
    """The Planning Department inlet already stored for this site.

    ``inletSpeedMps`` in that table is the speed the ventilation path already
    uses. This function does not re-derive the power law. The table is a
    climatology, not today's wind.
    """
    from app.services.wind_presets import pland_inlet

    speed = pland_inlet(direction, season, height_m)
    if speed is None:
        raise SurfaceBalanceError(
            f"no committed inlet for {direction} / {season} / {height_m} m"
        )
    return {
        "inletMps": speed,
        "direction": direction,
        "season": season,
        "tableHeightM": height_m,
        "note": (
            "Planning Department site-wind table committed in this repository. "
            "A 2000–2009 climatology reduced to the stored inlet, not a live "
            "observation."
        ),
    }


def load_assumptions() -> dict[str, Any]:
    path = settings.data_dir / "reference" / "surface_assumptions.json"
    try:
        card = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SurfaceBalanceError(f"assumption card is unreadable: {exc}") from exc
    if not isinstance(card, dict):
        raise SurfaceBalanceError("assumption card is not an object")
    return card


def assumption_gaps(card: dict[str, Any], classes_used: set[str] | None = None) -> list[str]:
    """Source lines that are still empty. An empty line is a refusal, not a zero."""
    gaps: list[str] = []
    transfer = card.get("bulkTransfer") or {}
    if transfer.get("cH") is None or not str(transfer.get("source") or "").strip():
        gaps.append("bulk transfer coefficient C_h has no value or no source line")
    if card.get("skinHeatCapacityJm2k") is None or not str(card.get("skinHeatCapacitySource") or "").strip():
        gaps.append("skin heat capacity has no value or no source line")
    classes = card.get("classes") or {}
    names = classes_used if classes_used is not None else set(LAND_CLASS_NAMES)
    for name in sorted(names):
        row = classes.get(name) or {}
        if row.get("albedo") is None or row.get("emissivity") is None or not str(row.get("source") or "").strip():
            gaps.append(f"{name} has no albedo, emissivity, or source line")
    return gaps


def stated_longwave_down(air_temperature_c: float) -> float:
    """``0.85 · σ · T_air⁴``. The 0.85 is a stated air emissivity, not a reading."""
    if not np.isfinite(air_temperature_c):
        raise SurfaceBalanceError("air temperature is missing")
    kelvin = air_temperature_c + 273.15
    return 0.85 * STEFAN_BOLTZMANN * kelvin**4


def skin_rgba(skin_c: Any) -> np.ndarray:
    """Absolute skin on a fixed 16–48 °C scale. No transparent dead-band.

    A fixed scale is what makes a warmer air temperature look warmer. Scaling
    each picture to its own min and max would hide the slider. The cool end
    is low enough that the default slider, read as air = slider − 12 °C, is
    not painted as one flat colour.
    """
    field = np.asarray(skin_c, dtype=np.float64)
    stops = np.array([16.0, 22.0, 28.0, 34.0, 40.0, 48.0])
    colours = np.array([
        [40, 90, 180],
        [40, 170, 150],
        [230, 210, 70],
        [230, 140, 40],
        [200, 50, 40],
        [120, 20, 30],
    ], dtype=np.float64)
    clipped = np.clip(field, stops[0], stops[-1])
    out = np.empty(field.shape + (4,), dtype=np.uint8)
    for channel in range(3):
        out[..., channel] = np.interp(clipped, stops, colours[:, channel]).astype(np.uint8)
    out[..., 3] = 220
    return out


def solve_skin_hour(
    land_class: Any,
    scenario: dict[str, Any],
    *,
    shade: Any,
    wind_mps: Any,
    assumptions: dict[str, Any] | None = None,
    store_mm: Any = None,
) -> dict[str, Any]:
    """One hour on a land-class grid. A missing assumption refuses the field.

    ``shade`` is 1 where the existing shade mask says the cell is in shadow.
    ``wind_mps`` is already the local wind. This function does not call the
    network and does not touch the drainage standard.
    """
    card = load_assumptions() if assumptions is None else assumptions
    land = np.asarray(land_class, dtype=np.int64)
    shade_a = np.asarray(shade, dtype=np.float64)
    wind = np.asarray(wind_mps, dtype=np.float64)
    if shade_a.shape != land.shape or wind.shape != land.shape:
        raise SurfaceBalanceError("shade, wind, and land class must share a shape")
    used: set[str] = set()
    unknown: list[int] = []
    for index in sorted(set(int(v) for v in land.ravel())):
        if index < 0 or index >= len(LAND_CLASS_NAMES):
            unknown.append(index)
        else:
            used.add(LAND_CLASS_NAMES[index])
    gaps = assumption_gaps(card, used)
    further = list(gaps)
    if unknown:
        further.append(f"land-class index outside the named list: {unknown}")
    required_scenario = (
        "date", "latitudeDeg", "elevationM", "airTemperatureC",
        "relativeHumidityPct", "rainfallMm", "initialSkinC",
        "initialStoreMm", "wetCapacityMm", "longwaveDownWm2", "groundFluxWm2",
    )
    for key in required_scenario:
        if scenario.get(key) is None:
            further.append(f"scenario has no {key}")
    if further:
        return _refused(further)

    try:
        flux = sunshine_scaled_flux(
            day=str(scenario["date"]),
            latitude_deg=float(scenario["latitudeDeg"]),
            elevation_m=float(scenario["elevationM"]),
        )
        q_air = humidity_from_relative(
            float(scenario["airTemperatureC"]),
            float(scenario["relativeHumidityPct"]),
        )
    except (ClearSkyError, SurfaceBalanceError, TypeError, ValueError) as exc:
        return _refused([str(exc)])

    albedo, emissivity, surface_gaps = _class_rasters(land, card)
    if surface_gaps:
        return _refused(surface_gaps)

    shortwave = flux["scaledMeanWm2"] * (1.0 - shade_a)
    if store_mm is not None and np.asarray(store_mm).shape != land.shape:
        return _refused(["wetness store shape does not match the land class"])
    transfer = card["bulkTransfer"]
    try:
        temperature, store = _integrate(
            temperature_c=np.full(land.shape, float(scenario["initialSkinC"])),
            shortwave=shortwave,
            longwave=np.full(land.shape, float(scenario["longwaveDownWm2"])),
            albedo=albedo,
            emissivity=emissivity,
            fixed_net=None,
            air_temperature_c=float(scenario["airTemperatureC"]),
            specific_humidity_kg_kg=q_air,
            wind_mps=wind,
            bulk_transfer=float(transfer["cH"]),
            heat_capacity_j_m2_k=float(card["skinHeatCapacityJm2k"]),
            ground_flux_w_m2=float(scenario["groundFluxWm2"]),
            store_mm=(
                np.asarray(store_mm, dtype=np.float64)
                if store_mm is not None
                else np.full(land.shape, float(scenario["initialStoreMm"]))
            ),
            capacity_mm=float(scenario["wetCapacityMm"]),
            rain_mm=float(scenario["rainfallMm"]),
            duration_s=3600.0,
            hold_beta=False,
        )
    except SurfaceBalanceError as exc:
        return _refused([str(exc)])

    if not np.all(np.isfinite(temperature)):
        return _refused(["skin temperature left the finite range"])

    mean = float(temperature.mean())
    return {
        "status": SCREENING_STATUS,
        "warning": SCREENING_WARNING,
        "skinC": temperature,
        "anomalyC": temperature - mean,
        "wetness": beta_from_store(store, float(scenario["wetCapacityMm"])),
        "meanSkinC": mean,
        "shortwave": flux,
        "assumptionRegister": _register(card, flux, scenario),
        "furtherInformation": [
            "No Hong Kong study tying a design storm to a measured skin-temperature drop was found. Rain cools only through latent heat.",
            "Hydrologic soil group is not an input to this balance.",
            "Downward longwave is the scenario value. It is not an Observatory radiation measurement.",
        ],
    }


def cell_contrast(skin_c: Any, land_class: Any) -> dict[str, Any]:
    """Paved mean minus green mean, the within-window contrast.

    The measured band 1.1–2.8 °C is the three-scene Landsat contrast. Being
    outside it is a result. This function does not change albedo or anything
    else to land inside the band.
    """
    skin = np.asarray(skin_c, dtype=np.float64)
    land = np.asarray(land_class)
    green = skin[land == LAND_CLASS_NAMES.index("green")]
    paved = skin[land == LAND_CLASS_NAMES.index("paved")]
    if green.size == 0 or paved.size == 0:
        raise SurfaceBalanceError("the contrast needs both green and paved cells")
    if not np.all(np.isfinite(green)) or not np.all(np.isfinite(paved)):
        raise SurfaceBalanceError("green or paved skin temperature is not finite")
    green_mean = float(green.mean())
    paved_mean = float(paved.mean())
    gap = paved_mean - green_mean
    if gap > 0.0:
        sign = "green_cooler"
    elif gap < 0.0:
        sign = "green_warmer"
    else:
        sign = "equal"
    return {
        "greenMeanC": green_mean,
        "pavedMeanC": paved_mean,
        "gapC": gap,
        "sign": sign,
        "measuredBandC": [1.1, 2.8],
        "outsideMeasuredBand": gap < 1.1 or gap > 2.8,
        "statistic": (
            "Within-window cell contrast: paved mean minus green mean. "
            "Not a district areal mean, not an air temperature, and not a "
            "mean radiant temperature."
        ),
    }


def _integrate(
    *,
    temperature_c: np.ndarray,
    shortwave: np.ndarray | None,
    longwave: np.ndarray | None,
    albedo: np.ndarray,
    emissivity: np.ndarray,
    fixed_net: np.ndarray | None,
    air_temperature_c: float,
    specific_humidity_kg_kg: float,
    wind_mps: np.ndarray,
    bulk_transfer: float,
    heat_capacity_j_m2_k: float,
    ground_flux_w_m2: float,
    store_mm: np.ndarray,
    capacity_mm: float,
    rain_mm: float,
    duration_s: float,
    hold_beta: bool,
) -> tuple[np.ndarray, np.ndarray]:
    _require_capacity(heat_capacity_j_m2_k)
    if duration_s <= 0.0 or duration_s % SUBSTEP_S != 0.0:
        raise SurfaceBalanceError("duration must be a positive multiple of 60 seconds")
    resistance = aerodynamic_resistance(wind_mps, bulk_transfer)
    steps = int(duration_s / SUBSTEP_S)
    rain_each = 0.0 if hold_beta else rain_mm / steps
    ts = np.array(temperature_c, dtype=np.float64, copy=True)
    store = np.array(store_mm, dtype=np.float64, copy=True)
    beta = np.full(ts.shape, float(store_mm)) if hold_beta else None
    if hold_beta:
        _require_beta(float(np.asarray(beta).reshape(-1)[0]) if beta.size == 1 else None)
        if beta.size != 1 and np.any((beta < 0.0) | (beta > 1.0)):
            raise SurfaceBalanceError("wetness fraction must be between 0 and 1")
    for _ in range(steps):
        if not hold_beta:
            store = np.minimum(capacity_mm, store + rain_each)
            beta = beta_from_store(store, capacity_mm)
        if fixed_net is None:
            r_net = net_radiation(ts, shortwave, longwave, albedo, emissivity)
        else:
            r_net = fixed_net
        sensible = (
            AIR_DENSITY_KG_M3 * DRY_AIR_CP_J_KG_K * (ts - air_temperature_c) / resistance
        )
        q_sat = specific_humidity(saturation_vapour_pressure_kpa(ts))
        latent = (
            beta * AIR_DENSITY_KG_M3 * LATENT_HEAT_J_KG
            * (q_sat - specific_humidity_kg_kg) / resistance
        )
        ts = ts + SUBSTEP_S * (r_net - sensible - latent - ground_flux_w_m2) / heat_capacity_j_m2_k
        if not hold_beta:
            evaporated_mm = latent / LATENT_HEAT_J_KG * SUBSTEP_S
            store = np.maximum(0.0, store - evaporated_mm)
    return ts, store


def _class_rasters(
    land: np.ndarray, card: dict[str, Any]
) -> tuple[np.ndarray, np.ndarray, list[str]]:
    albedo = np.full(land.shape, np.nan, dtype=np.float64)
    emissivity = np.full(land.shape, np.nan, dtype=np.float64)
    gaps: list[str] = []
    classes = card.get("classes") or {}
    for index, name in enumerate(LAND_CLASS_NAMES):
        mask = land == index
        if not np.any(mask):
            continue
        row = classes.get(name) or {}
        if row.get("albedo") is None or row.get("emissivity") is None or not str(row.get("source") or "").strip():
            gaps.append(f"{name} has no albedo, emissivity, or source line")
            continue
        albedo[mask] = float(row["albedo"])
        emissivity[mask] = float(row["emissivity"])
    return albedo, emissivity, gaps


def _register(card: dict[str, Any], flux: dict[str, Any], scenario: dict[str, Any]) -> list[str]:
    transfer = card["bulkTransfer"]
    return [
        card.get("status") or SCREENING_STATUS,
        f"C_h = {transfer['cH']} ({transfer['source']})",
        f"skin heat capacity = {card['skinHeatCapacityJm2k']} J m⁻² K⁻¹ ({card['skinHeatCapacitySource']})",
        flux["construction"],
        flux["formula"],
        str(flux.get("distanceNote") or ""),
        str(flux.get("licence") or ""),
        (
            f"Ground flux is the scenario value {scenario['groundFluxWm2']} W m⁻². "
            "It is not a soil-moisture model."
        ),
        (
            "Air density 1.2 kg m⁻³, dry-air specific heat 1004 J kg⁻¹ K⁻¹, "
            "latent heat 2.45 MJ kg⁻¹, and 101.325 kPa are standard constants, "
            "not Hung Shui Kiu measurements."
        ),
    ]


def _refused(further: list[str]) -> dict[str, Any]:
    return {
        "status": "refused",
        "warning": SCREENING_WARNING,
        "skinC": None,
        "anomalyC": None,
        "wetness": None,
        "meanSkinC": None,
        "shortwave": None,
        "assumptionRegister": [],
        "furtherInformation": further,
    }


def _require_number(name: str, value: Any) -> None:
    if value is None or isinstance(value, bool) or not isinstance(value, (int, float)):
        raise SurfaceBalanceError(f"{name} is missing")
    if not np.isfinite(value):
        raise SurfaceBalanceError(f"{name} is missing")


def _require_surface(albedo: Any, emissivity: Any) -> None:
    for name, value in (("albedo", albedo), ("emissivity", emissivity)):
        array = np.asarray(value, dtype=np.float64)
        if array.size == 0 or np.any(~np.isfinite(array)):
            raise SurfaceBalanceError(f"{name} is missing")
        if np.any((array < 0.0) | (array > 1.0)):
            raise SurfaceBalanceError(f"{name} must be between 0 and 1")


def _require_beta(beta: Any) -> None:
    if beta is None or not isinstance(beta, (int, float)) or isinstance(beta, bool):
        raise SurfaceBalanceError("wetness fraction is missing")
    if not 0.0 <= float(beta) <= 1.0:
        raise SurfaceBalanceError("wetness fraction must be between 0 and 1")


def _require_capacity(heat_capacity: Any) -> None:
    if (
        heat_capacity is None
        or isinstance(heat_capacity, bool)
        or not isinstance(heat_capacity, (int, float))
        or not np.isfinite(heat_capacity)
        or heat_capacity <= 0.0
    ):
        raise SurfaceBalanceError("skin heat capacity is missing")
