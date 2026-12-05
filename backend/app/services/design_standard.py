"""Hong Kong's published design rainfall, and the two rules we were missing.

The Stormwater Drainage Manual is the instrument DSD assesses a Drainage Impact
Assessment against, and it carries three things this model previously lacked:

1. **The full intensity-duration-frequency table.** The model used a single
   number, 134 mm/h, which is the HKO Headquarters 60-minute *50-year* value.
   That is correct for the 50-year case and wrong for every other return period,
   so a run at any other return period had no design figure to compare against.
   The whole table now lives in ``data/reference/dsd_design_rainfall.json``.

2. **A climate change design allowance.** The manual, as amended in 2024, carries
   an allowance to be applied on top of the published intensities. Every depth and
   volume the model produced was a present-day figure with no allowance applied.

3. **The combined fluvial-tidal rule.** At a coastal outfall the design flood
   level is the higher of a T-year sea level combined with X-year rainfall, or an
   X-year sea level combined with T-year rainfall, with X = 10 for T = 50, 100 and
   200. The model's tide input is a single committed screening state, not a
   T-year return level, so the rule cannot be *solved* here -- but it can be
   *reported*: which ceiling the run used, and how far below the conservative
   ceiling it sat.

What this module deliberately does not do is invent the missing inputs. There is
no committed T-year sea-level table and no level model that would produce a flood
level, so :func:`tailwater_report` states the shortfall rather than filling it.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.config import settings

#: The three climate bases a caller can ask for.
CLIMATE_BASES: tuple[str, ...] = ("present", "mid_century", "end_century")

#: The return periods the published table carries, in years.
RETURN_PERIODS: tuple[int, ...] = (2, 10, 50, 100, 200)

#: The return period the project treats as the design case for this catchment.
#: 50 years is the manual's figure for main rural catchment drainage channels and
#: urban branch systems, which is what HSK/HT's drainage is.
DESIGN_RETURN_PERIOD_YEARS = 50


@lru_cache(maxsize=1)
def reference() -> dict[str, Any]:
    """The published design rainfall, loaded once."""
    path = Path(settings.data_dir) / "reference" / "dsd_design_rainfall.json"
    return json.loads(path.read_text(encoding="utf-8"))


def climate_factor(basis: str = "present") -> float:
    """The multiplier applied to a published intensity, e.g. 1.16 at end-century.

    ``present`` is 1.0 — no allowance. Anything else must be one of
    :data:`CLIMATE_BASES`, because a silently-misspelled basis returning a
    present-day number would understate the design case in exactly the way this
    module exists to prevent.
    """
    if basis not in CLIMATE_BASES:
        raise ValueError(
            f"climate basis must be one of {list(CLIMATE_BASES)}, got {basis!r}"
        )
    if basis == "present":
        return 1.0
    allowance = reference()["climateAllowance"]
    return 1.0 + float(allowance[basis])


def intensity_mm_h(t_years: int = DESIGN_RETURN_PERIOD_YEARS,
                   basis: str = "present") -> float:
    """Published 60-minute design intensity, optionally climate-adjusted.

    The climate allowance is applied as a multiplier on the published intensity,
    which is how the manual frames it — an allowance on the design rainfall, not a
    re-derivation of the frequency curve.
    """
    table = reference()["intensity60MinMmPerHour"]
    key = str(int(t_years))
    if key not in table:
        raise ValueError(
            f"return period must be one of {sorted(int(k) for k in table)}, "
            f"got {t_years}"
        )
    return round(float(table[key]) * climate_factor(basis), 2)


def depth_24h_mm(t_years: int) -> float:
    """Published 24-hour design depth. Only 50, 100 and 200 years are tabulated."""
    table = reference()["depth24HourMm"]
    key = str(int(t_years))
    if key not in table:
        raise ValueError(
            f"24-hour depth is tabulated only for {sorted(int(k) for k in table)}, "
            f"got {t_years}"
        )
    return float(table[key])


def design_return_period(kind: str = "rural_main_channel") -> int:
    """The manual's design return period for a drainage system type."""
    table = reference()["designReturnPeriodsYears"]
    if kind not in table:
        raise ValueError(
            f"system type must be one of {sorted(table)}, got {kind!r}"
        )
    return int(table[kind])


def climate_scenarios(t_years: int = DESIGN_RETURN_PERIOD_YEARS) -> list[dict[str, Any]]:
    """The same design intensity under each climate basis, for a report."""
    return [
        {
            "basis": basis,
            "allowance": round(climate_factor(basis) - 1.0, 3),
            "intensityMmPerHour": intensity_mm_h(t_years, basis),
        }
        for basis in CLIMATE_BASES
    ]


def exceedance(peak_mm_h: float,
               t_years: int = DESIGN_RETURN_PERIOD_YEARS,
               basis: str = "present") -> dict[str, Any]:
    """How a storm's peak hour compares with the design intensity.

    This is the statement a drainage engineer asks for first: is the storm the
    model just ran inside or outside the standard the system is designed to? It
    reports a ratio and a percentage, not a verdict — exceeding the design
    intensity is a statement about the storm, not proof that a particular site
    floods.
    """
    design = intensity_mm_h(t_years, basis)
    ratio = round(peak_mm_h / design, 4) if design else None
    return {
        "peakMmPerHour": round(float(peak_mm_h), 2),
        "designMmPerHour": design,
        "returnPeriodYears": int(t_years),
        "climateBasis": basis,
        "ratio": ratio,
        "percentOfDesign": round(ratio * 100, 1) if ratio is not None else None,
        "exceedsDesign": bool(ratio is not None and ratio > 1.0),
    }


def design_report(peak_mm_h: float | None = None,
                  t_years: int = DESIGN_RETURN_PERIOD_YEARS) -> dict[str, Any]:
    """Everything a run should say about the design standard it is measured against."""
    ref = reference()
    report: dict[str, Any] = {
        "instrument": ref["instrument"],
        "sourceUrl": ref["source"]["url"],
        "corrigendumUrl": ref["source"].get("corrigendumUrl"),
        "rainfallZone": ref["rainfallZone"]["applied"],
        "rainfallZoneWhy": ref["rainfallZone"]["why"],
        "returnPeriodYears": int(t_years),
        "scenarios": climate_scenarios(t_years),
        "designReturnPeriodsYears": ref["designReturnPeriodsYears"],
        "combinedFluvialTidal": ref["combinedFluvialTidal"],
        "caveats": list(ref.get("caveats", [])),
        "notADetermination": True,
    }
    if peak_mm_h is not None:
        report["comparisons"] = [
            exceedance(peak_mm_h, t_years, basis) for basis in CLIMATE_BASES
        ]
        # The headline: does the storm exceed the standard, and does it still
        # exceed it once the climate allowance is applied?
        report["exceedsDesignPresent"] = report["comparisons"][0]["exceedsDesign"]
        report["exceedsDesignEndCentury"] = report["comparisons"][-1]["exceedsDesign"]
    return report


def tailwater_report(applied_tailwater_m: float) -> dict[str, Any]:
    """Report the combined fluvial-tidal rule against the tide state actually used.

    The manual's rule needs T-year and X-year sea levels. No such table is
    committed, so this cannot be solved — but the *conservative direction* is
    knowable: the design tailwater must not be lower than the higher of the two
    sea-level terms, and the highest committed tide state is the closest available
    stand-in for that ceiling. A run below it is a sensitivity case, and this
    report says so rather than letting a low-tide run read as the design case.
    """
    from app.services.sandbox_model import TIDE_STATES

    ceiling = max(float(v["tailwaterM"]) for v in TIDE_STATES.values())
    applied = float(applied_tailwater_m)
    shortfall = round(ceiling - applied, 3)
    rule = reference()["combinedFluvialTidal"]
    return {
        "rule": rule["rule"],
        "xYears": rule["xYears"],
        "appliesToYears": rule["appliesToYears"],
        "committedTideStates": {
            name: float(v["tailwaterM"]) for name, v in TIDE_STATES.items()
        },
        "appliedTailwaterM": applied,
        "conservativeCeilingM": ceiling,
        "shortfallM": shortfall,
        "belowConservativeCeiling": shortfall > 1e-9,
        "status": "SDM_6_4_CANNOT_BE_SOLVED_NO_T_YEAR_SEA_LEVELS_COMMITTED",
        "note": (
            "No T-year sea-level table is committed, so the manual's combined "
            "rule cannot be solved to a design flood level here. The highest "
            "committed tide state is reported as the conservative ceiling; a run "
            "below it is a sensitivity case, not the design case."
        ),
    }
