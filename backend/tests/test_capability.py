"""Tests for the per-axis capability report.

The report is the honest answer to "is the data there yet", so the tests pin
the three properties that make it honest rather than decorative:

1. A level is a function of the artefact's own record, not a hand-written list.
2. An axis with no readable evidence is L0, never an optimistic default.
3. No axis claims event calibration (L3) that has not happened.

A test that asserted "terrain is L2" by reading the same constant the code reads
would prove nothing, so the assertions go through the real committed sidecars.
"""

from __future__ import annotations

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
for _extra in (BACKEND_DIR, BACKEND_DIR / "scripts"):
    if str(_extra) not in sys.path:
        sys.path.insert(0, str(_extra))

from app.pipeline.manifest import CapabilityLevel  # noqa: E402
from app.services import capability, scene_service  # noqa: E402

SCENE_ID = "51e03c37-5360-43b0-a094-fbaca38cd70b"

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


def _by_axis(report: dict) -> dict[str, dict]:
    return {a["axis"]: a for a in report["axes"]}


def main() -> int:
    report = capability.capability_report(SCENE_ID)
    axes = _by_axis(report)

    check("every declared axis is present",
          set(axes) == set(capability.AXES), str(sorted(axes)))

    valid = {level.value for level in CapabilityLevel}
    check("every level is one of L0..L3",
          all(a["level"] in valid for a in report["axes"]),
          str([a["level"] for a in report["axes"]]))

    # The committed artefacts say REAL_/DERIVED_ in their own sidecars, so these
    # axes must come back asset-derived. If a sidecar is deleted the level has to
    # fall to L0 -- that is the point of reading it rather than hard-coding.
    for axis in ("terrain", "land_cover", "buildings", "runoff_flood", "wind"):
        check(f"{axis} is asset-derived (L2) from its committed sidecar",
              axes[axis]["level"] == CapabilityLevel.ASSET_DERIVED.value,
              f"{axes[axis]['level']} / {axes[axis]['basis']}")

    # Heat is anchored to a published station record, not a measurement here.
    check("heat is a published-standard proxy (L1), not L2",
          axes["heat"]["level"] == CapabilityLevel.STANDARD_PROXY.value,
          f"{axes['heat']['level']} / {axes['heat']['basis']}")

    # Nothing is calibrated against an observed event yet. If this ever flips,
    # it needs a committed evidence set -- not a silent edit.
    check("no axis claims event calibration",
          report["eventCalibrated"] == 0,
          str(report["eventCalibrated"]))

    # Drainage and tide have no committed artefact: they must report L0 with a
    # reason, not borrow another axis's evidence.
    for axis in ("drainage", "tide"):
        check(f"{axis} is L0 with a stated reason",
              axes[axis]["level"] == CapabilityLevel.UNAVAILABLE.value
              and bool(axes[axis]["basis"]),
              f"{axes[axis]['level']} / {axes[axis]['basis'][:60]}")

    # A source, when present, names something. A level without a source is
    # allowed only at L0.
    bad = [a["axis"] for a in report["axes"]
           if a["level"] != CapabilityLevel.UNAVAILABLE.value
           and not a.get("source")]
    check("every scored axis names a source", not bad, str(bad))

    check("counts reconcile to the axis list",
          sum(report["counts"].values()) == len(report["axes"]),
          f"{report['counts']} vs {len(report['axes'])}")

    check("the highest level equals the best axis",
          report["highestLevel"] == max(
              (a["level"] for a in report["axes"]),
              key=lambda v: CapabilityLevel(v).rank),
          report["highestLevel"])

    check("the report is explicitly not a determination",
          report["notADetermination"] is True, "")

    check("the next step names the gap (no L3) rather than a new dataset",
          "event" in report["nextStep"].lower()
          and "L3" in report["nextStep"], "")

    # An unknown scene must 404 rather than return a plausible empty report.
    try:
        capability.capability_report("00000000-0000-0000-0000-000000000000")
        raised = False
    except scene_service.SceneNotFound:
        raised = True
    check("an unknown scene raises SceneNotFound (404)", raised, "")

    print(f"\n{PASSED}/{PASSED + FAILED} passed")
    return 1 if FAILED else 0


if __name__ == "__main__":
    raise SystemExit(main())
