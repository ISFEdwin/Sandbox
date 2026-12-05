"""Tests for the published design rainfall and the two rules that were missing.

Three properties matter, and each is a way the model could quietly mislead:

1. The intensity table is read from DSD's published figures, not re-derived, and
   the 50-year value the model already used is unchanged at 134 mm/h.
2. The climate allowance is applied as an allowance on the published intensity,
   and a misspelled basis raises rather than silently returning present-day.
3. A run below the conservative tide ceiling is *reported* as below it. The
   manual's combined rule cannot be solved without T-year sea levels, and a tool
   that quietly ran low tide as if it were the design case would be wrong in the
   direction that matters.
"""

from __future__ import annotations

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
for _extra in (BACKEND_DIR, BACKEND_DIR / "scripts"):
    if str(_extra) not in sys.path:
        sys.path.insert(0, str(_extra))

from app.services import design_standard as ds  # noqa: E402

PASSED = 0
FAILED = 0


def check(label: str, ok: bool, detail: str = "") -> None:
    global PASSED, FAILED
    if ok:
        PASSED += 1
        print(f"  PASS  {label}{f' -- {detail}' if detail else ''}")
    else:
        FAILED += 1
        print(f"  FAIL  {label}{f' -- {detail}' if detail else ''}")


def main() -> int:
    ref = ds.reference()

    # --- the table is the published one ---------------------------------- #
    check("the 50-year 60-minute intensity is 134 mm/h (the figure the model used)",
          ds.intensity_mm_h(50) == 134.0, str(ds.intensity_mm_h(50)))
    check("every tabulated return period reads back its published value",
          all(ds.intensity_mm_h(t) == float(ref["intensity60MinMmPerHour"][str(t)])
              for t in ds.RETURN_PERIODS),
          str([ds.intensity_mm_h(t) for t in ds.RETURN_PERIODS]))
    check("intensity rises monotonically with return period",
          all(ds.intensity_mm_h(a) < ds.intensity_mm_h(b)
              for a, b in zip(ds.RETURN_PERIODS, ds.RETURN_PERIODS[1:])), "")
    check("the 24-hour depth at 100 years is 558 mm", ds.depth_24h_mm(100) == 558.0, "")

    # The site is in the HKO Headquarters zone, not the North District zone.
    check("the rainfall zone is HKO Headquarters",
          ref["rainfallZone"]["applied"] == "HKO Headquarters", "")
    check("North District is named as a separate zone so it cannot be substituted",
          "North District" in ref["rainfallZone"]["separateZones"], "")

    # --- the climate allowance ------------------------------------------- #
    check("present basis carries no allowance", ds.climate_factor("present") == 1.0, "")
    check("end-century factor is 1.16 (+16.0%)",
          abs(ds.climate_factor("end_century") - 1.16) < 1e-9,
          str(ds.climate_factor("end_century")))
    check("mid-century factor is 1.111 (+11.1%)",
          abs(ds.climate_factor("mid_century") - 1.111) < 1e-9,
          str(ds.climate_factor("mid_century")))
    check("end-century 50-year intensity is 155.44 mm/h",
          abs(ds.intensity_mm_h(50, "end_century") - 155.44) < 0.01,
          str(ds.intensity_mm_h(50, "end_century")))
    check("the allowance raises the design case, never lowers it",
          ds.intensity_mm_h(50, "end_century") > ds.intensity_mm_h(50, "present"), "")

    # A misspelled basis must raise, not silently return the present-day number.
    try:
        ds.climate_factor("end century")
        raised = False
    except ValueError:
        raised = True
    check("a misspelled climate basis raises", raised, "")

    try:
        ds.intensity_mm_h(25)
        raised = False
    except ValueError:
        raised = True
    check("an untabulated return period raises", raised, "")

    # --- the 7 Sep 2023 storm, measured ---------------------------------- #
    peak = 158.1
    present = ds.exceedance(peak, 50, "present")
    end = ds.exceedance(peak, 50, "end_century")
    check("the 7 Sep 2023 peak exceeds the 50-year design intensity",
          present["exceedsDesign"] is True, str(present["percentOfDesign"]))
    check("and it exceeds it by about 18%",
          abs(present["percentOfDesign"] - 118.0) < 0.5,
          str(present["percentOfDesign"]))
    check("it still exceeds the end-century allowance",
          end["exceedsDesign"] is True, str(end["percentOfDesign"]))

    # --- the combined fluvial-tidal rule --------------------------------- #
    low = ds.tailwater_report(0.0)
    high = ds.tailwater_report(2.2)
    check("a low-tide run is reported as below the conservative ceiling",
          low["belowConservativeCeiling"] is True, str(low["shortfallM"]))
    check("the shortfall is the gap to the highest committed tide state",
          abs(low["shortfallM"] - 2.2) < 1e-9, str(low["shortfallM"]))
    check("a run at the highest committed state is not below it",
          high["belowConservativeCeiling"] is False, "")
    check("the unresolved status is stated, not hidden",
          low["status"] == "SDM_6_4_CANNOT_BE_SOLVED_NO_T_YEAR_SEA_LEVELS_COMMITTED",
          low["status"])
    check("the rule and its X value are carried through",
          low["xYears"] == 10 and 50 in low["appliesToYears"], "")

    # --- the report as a whole ------------------------------------------- #
    report = ds.design_report(peak)
    check("the report compares the storm under all three climate bases",
          len(report["comparisons"]) == 3, str(len(report["comparisons"])))
    check("the report is not a determination", report["notADetermination"] is True, "")
    check("the report cites the manual and its corrigendum",
          bool(report["sourceUrl"]) and bool(report["corrigendumUrl"]), "")

    print(f"\n{PASSED}/{PASSED + FAILED} passed")
    return 1 if FAILED else 0


if __name__ == "__main__":
    raise SystemExit(main())
