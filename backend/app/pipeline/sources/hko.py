"""Parse Hong Kong Observatory rainfall and name the tide feed.

Two feeds, kept apart on purpose:

* ``hourlyRainfall.php`` is rainfall in the past hour at an automatic station,
  in millimetres. That quantity can be used as an intensity for one hour. It
  is provisional, and the Observatory says the "Hong Kong Observatory" station
  in this feed is not the official climatological record.
* ``weather.php?dataType=rhrread`` is rainfall since midnight. That path stays
  in ``app.services.weather`` and is not an intensity. This module does not
  convert an accumulation into one.

The astronomical tide feed is named here so a later tailwater can cite it.
Nothing in this module applies a tide to the storm.
"""

from __future__ import annotations

from typing import Any

HOURLY_RAINFALL_URL = (
    "https://data.weather.gov.hk/weatherAPI/opendata/hourlyRainfall.php?lang=en"
)
# Deep Bay astronomical tide. Tsim Bei Tsui is the station on that shore.
# Year is part of the request; 2026 is the table published for this calendar year.
TSIM_BEI_TSUI_TIDE_URL = (
    "https://data.weather.gov.hk/weatherAPI/opendata/opendata.php"
    "?dataType=HHOT&station=TBT&year=2026&rformat=json"
)

# Stations in the northwest New Territories that a Hung Shui Kiu window can
# name. Neither is selected as the study-window gauge: that choice needs a
# distance, and this list does not invent one.
NORTHWEST_RAINFALL_STATIONS = (
    {"name": "Lau Fau Shan", "id": "RF001"},
    {"name": "Wetland Park", "id": "RF002"},
)

HOURLY_RAINFALL_NOTE = (
    "Provisional automatic-station rainfall for the one hour ending at obsTime, "
    "from HKO hourlyRainfall.php. Not the official climatological record, and "
    "not a design storm."
)


def parse_hourly_rainfall(payload: dict[str, Any], station_name: str) -> dict[str, Any]:
    """Read one station out of an ``hourlyRainfall.php`` payload.

    A missing station, a missing value, or a unit other than millimetres comes
    back with ``usableAsIntensity: false`` and no rainfall number. A reported
    zero is a real zero and stays usable.
    """
    rows = payload.get("hourlyRainfall")
    if not isinstance(rows, list):
        return _unusable(station_name, None, "The hourly rainfall payload has no station list.")

    match = next(
        (
            row for row in rows
            if isinstance(row, dict)
            and row.get("automaticWeatherStation") == station_name
        ),
        None,
    )
    observed = payload.get("obsTime")
    if match is None:
        return _unusable(
            station_name,
            observed if isinstance(observed, str) else None,
            f"No hourly rainfall row is named {station_name!r}.",
        )

    unit = match.get("unit")
    if unit != "mm":
        return _unusable(
            station_name,
            observed if isinstance(observed, str) else None,
            f"Hourly rainfall unit is {unit!r}, not mm, so the number is not used.",
        )
    raw = match.get("value")
    try:
        millimetres = float(raw)
    except (TypeError, ValueError):
        return _unusable(
            station_name,
            observed if isinstance(observed, str) else None,
            "The station row has no numeric rainfall, so none is invented.",
        )
    if millimetres < 0.0:
        return _unusable(
            station_name,
            observed if isinstance(observed, str) else None,
            "The station rainfall is negative, so it is not used.",
        )
    return {
        "status": "HOURLY_RAINFALL_PROVISIONAL",
        "usableAsIntensity": True,
        "station": station_name,
        "stationId": match.get("automaticWeatherStationID"),
        "observedAt": observed,
        "rainfallMmHr": millimetres,
        "unit": "mm",
        "source": HOURLY_RAINFALL_URL,
        "note": HOURLY_RAINFALL_NOTE,
        "reason": None,
    }


def _unusable(station: str, observed: str | None, reason: str) -> dict[str, Any]:
    return {
        "status": "HOURLY_RAINFALL_NOT_USABLE",
        "usableAsIntensity": False,
        "station": station,
        "stationId": None,
        "observedAt": observed,
        "rainfallMmHr": None,
        "unit": None,
        "source": HOURLY_RAINFALL_URL,
        "note": HOURLY_RAINFALL_NOTE,
        "reason": reason,
    }
