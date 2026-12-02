"""Clear-sky shortwave from FAO-56, scaled by a measured sunshine fraction.

``Rso = (0.75 + 2e-5 · z) · Ra`` is the clear-sky form named in the 2 Dec 2026
research memo (FAO-56 Annex 3). ``Ra`` is the extraterrestrial daily total in
that paper: solar constant 0.0820 MJ m⁻² min⁻¹, inverse relative distance,
declination, and sunset hour angle, with the day count divided by 365.

The King's Park file supplies bright-sunshine hours ``n``. Day length ``N``
comes from the same sunset hour angle. The fraction ``n/N`` multiplies ``Rso``.
King's Park is not in the study window. The product is a constructed daily-mean
flux, not a measured watt-per-square-metre grid.
"""

from __future__ import annotations

import json
import math
from datetime import date
from typing import Any

from app.config import settings

SOLAR_CONSTANT_MJ = 0.0820
_FAO_CLEAR_SKY = "FAO-56 Annex 3: Rso = (0.75 + 2e-5*z) * Ra"


class ClearSkyError(ValueError):
    """A radiation input is missing or outside the formula's domain."""


def day_of_year(day: str) -> int:
    """Calendar day number. ``2022-09-03`` is 246."""
    try:
        parsed = date.fromisoformat(day)
    except ValueError as exc:
        raise ClearSkyError(f"date {day!r} is not YYYY-MM-DD") from exc
    return parsed.timetuple().tm_yday


def extraterrestrial_radiation_mj(latitude_deg: float, julian_day: int) -> float:
    """Daily extraterrestrial radiation ``Ra``, MJ m⁻² day⁻¹."""
    phi = math.radians(latitude_deg)
    if not -66.0 < latitude_deg < 66.0:
        raise ClearSkyError(
            "latitude must sit between -66 and 66 degrees; this formula is "
            "not the polar-day case"
        )
    if not 1 <= julian_day <= 366:
        raise ClearSkyError(f"day of year {julian_day} is outside 1..366")
    dr = 1.0 + 0.033 * math.cos(2.0 * math.pi * julian_day / 365.0)
    delta = 0.409 * math.sin(2.0 * math.pi * julian_day / 365.0 - 1.39)
    argument = -math.tan(phi) * math.tan(delta)
    if argument < -1.0 or argument > 1.0:
        raise ClearSkyError(
            "sunset hour angle is undefined for this latitude and day"
        )
    sunset = math.acos(argument)
    bracket = (
        sunset * math.sin(phi) * math.sin(delta)
        + math.cos(phi) * math.cos(delta) * math.sin(sunset)
    )
    return (24.0 * 60.0 / math.pi) * SOLAR_CONSTANT_MJ * dr * bracket


def daylight_hours(latitude_deg: float, julian_day: int) -> float:
    """Maximum day length ``N``, hours. ``N = 24/π · ωs``."""
    phi = math.radians(latitude_deg)
    if not -66.0 < latitude_deg < 66.0:
        raise ClearSkyError(
            "latitude must sit between -66 and 66 degrees; this formula is "
            "not the polar-day case"
        )
    delta = 0.409 * math.sin(2.0 * math.pi * julian_day / 365.0 - 1.39)
    argument = -math.tan(phi) * math.tan(delta)
    if argument < -1.0 or argument > 1.0:
        raise ClearSkyError(
            "sunset hour angle is undefined for this latitude and day"
        )
    return (24.0 / math.pi) * math.acos(argument)


def clear_sky_radiation_mj(
    latitude_deg: float, julian_day: int, elevation_m: float
) -> float:
    """Daily clear-sky radiation ``Rso``, MJ m⁻² day⁻¹."""
    if elevation_m < 0.0:
        raise ClearSkyError("elevation must be zero or positive")
    ra = extraterrestrial_radiation_mj(latitude_deg, julian_day)
    return (0.75 + 2.0e-5 * elevation_m) * ra


def mean_flux_w_m2(megajoules_per_day: float) -> float:
    """A daily total as a constant mean flux over 24 hours."""
    return megajoules_per_day * 1.0e6 / 86400.0


def load_sunshine_table() -> dict[str, Any]:
    path = settings.data_dir / "reference" / "kings_park_sunshine.json"
    try:
        table = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ClearSkyError(f"King's Park sunshine table is unreadable: {exc}") from exc
    if not isinstance(table, dict) or not isinstance(table.get("days"), list):
        raise ClearSkyError("King's Park sunshine table has no days list")
    return table


def bright_sunshine_hours(day: str) -> dict[str, Any]:
    """One cached King's Park day. A date that is not in the file raises."""
    table = load_sunshine_table()
    for row in table["days"]:
        if row.get("date") == day:
            hours = row.get("hours")
            if not isinstance(hours, (int, float)):
                raise ClearSkyError(f"{day} has no numeric sunshine hours")
            return {
                "date": day,
                "hours": float(hours),
                "completeness": row.get("completeness"),
                "scene": row.get("scene"),
                "retrieved": table.get("retrieved"),
                "licence": table.get("licence"),
                "distanceNote": table.get("distanceNote"),
                "source": table.get("sourceUrlPattern"),
            }
    raise ClearSkyError(
        f"no King's Park sunshine row for {day}; the cache holds only the "
        "three Landsat scene dates"
    )


def sunshine_scaled_flux(
    *, day: str, latitude_deg: float, elevation_m: float
) -> dict[str, Any]:
    """Daily-mean shortwave before the shade mask: ``Rso · n/N``, in W m⁻².

    If measured hours exceed the computed day length, the fraction is capped
    at 1 and ``capped`` is true. The cap is reported. It is not a silent edit
    of the Observatory number.
    """
    julian = day_of_year(day)
    observed = bright_sunshine_hours(day)
    day_length = daylight_hours(latitude_deg, julian)
    if day_length <= 0.0:
        raise ClearSkyError("computed day length is zero")
    raw = observed["hours"] / day_length
    capped = raw > 1.0
    fraction = 1.0 if capped else raw
    rso_mj = clear_sky_radiation_mj(latitude_deg, julian, elevation_m)
    mean_clear = mean_flux_w_m2(rso_mj)
    return {
        "date": day,
        "julianDay": julian,
        "sunshineHours": observed["hours"],
        "dayLengthHours": day_length,
        "sunshineFraction": fraction,
        "capped": capped,
        "rsoMj": rso_mj,
        "clearSkyMeanWm2": mean_clear,
        "scaledMeanWm2": mean_clear * fraction,
        "formula": _FAO_CLEAR_SKY,
        "licence": observed["licence"],
        "distanceNote": observed["distanceNote"],
        "construction": (
            "Daily-mean flux. FAO-56 clear-sky Rso, times King's Park "
            "bright-sunshine hours over the computed day length. Not a "
            "per-cell measured grid. Shade is applied by the caller."
        ),
    }
