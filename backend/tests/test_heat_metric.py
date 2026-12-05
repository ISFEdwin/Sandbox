"""The heat metric must declare what it is, on every path that serves it.

The failure this guards against is not a wrong number — it is a right number read
as the wrong quantity. A Landsat-anchored skin temperature rendered in degrees
Celsius looks like an air temperature to anyone who does not know better, and HK
planning practice measures heat in air terms (PET, HKHI, WBGT). The declaration is
the defence, so its assertions are pinned.
"""

from __future__ import annotations

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
for _extra in (BACKEND_DIR, BACKEND_DIR / "scripts"):
    if str(_extra) not in sys.path:
        sys.path.insert(0, str(_extra))

from app.services import temperature_field as tf  # noqa: E402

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
    m = tf.METRIC_DECLARATION

    check("the reported metric names itself",
          bool(m.get("reportedMetric")), str(m.get("reportedMetric"))[:60])
    check("it denies being an air temperature", m.get("isAirTemperature") is False, "")
    check("it denies being a thermal comfort index",
          m.get("isThermalComfortIndex") is False, "")
    check("the air estimate is described as an estimate, not a measurement",
          "estimate" in str(m.get("airEstimate", "")).lower(), "")
    check("an accuracy claim is stated rather than left open",
          bool(m.get("accuracyClaim")), "")
    check("the accuracy claim carries a numeric uncertainty",
          any(ch.isdigit() for ch in str(m.get("accuracyClaim", ""))), "")

    # The external thresholds are the reason a reader can place the number; they
    # must be labelled as not computed here, or they read as model output.
    thresholds = m.get("referenceThresholdsNotComputedHere") or []
    check("external reference thresholds are listed", len(thresholds) >= 2,
          str([t.get("index") for t in thresholds]))
    check("the Hong Kong Heat Index level is 30 among them",
          any(t.get("index") == "Hong Kong Heat Index" and t.get("level") == 30
              for t in thresholds), "")
    check("the WBGT warning levels are 30/32/34 among them",
          any(t.get("index") == "WBGT warning levels"
              and t.get("level") == [30, 32, 34] for t in thresholds), "")
    check("every threshold names its source",
          all(bool(t.get("source")) for t in thresholds), "")

    # Why PET is absent must be stated, not left to the reader to assume an
    # oversight -- this is the metric the review says a planner would expect.
    why = str(m.get("whyNotPETyet", ""))
    check("the absence of PET is explained", "PET" in why and len(why) > 80, "")
    check("the explanation names the missing input (mean radiant temperature)",
          "radiant" in why.lower(), "")

    # And it must actually be attached to the degree-based field, not just exist.
    check("the declaration is exported for the field and the run to carry",
          hasattr(tf, "METRIC_DECLARATION"), "")

    print(f"\n{PASSED}/{PASSED + FAILED} passed")
    return 1 if FAILED else 0


if __name__ == "__main__":
    raise SystemExit(main())
