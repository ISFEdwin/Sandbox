"""Green-versus-paved skin contrast. It does not tune the assumption card.

Exit 0 when a report was written, including a gap outside 1.1–2.8 °C and
including a refusal because the assumption card is empty. Exit 1 when the
solved green cells are warmer than the paved cells.

The site card ships with empty source lines, so a run today prints the
refusal and does not invent a gap. Filling the card does not by itself
solve the three Landsat scenes: shade and local wind still have to be passed
in. This script will not substitute a uniform wind and call it the check.
"""

from __future__ import annotations

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.surface_balance import (  # noqa: E402
    assumption_gaps,
    load_assumptions,
)


def main() -> int:
    card = load_assumptions()
    gaps = assumption_gaps(card)
    print("Skin contrast report")
    print("statistic: paved mean minus green mean, within the study window")
    print("measured band: 1.1 to 2.8 C on the three Landsat scenes")
    print("this band is a cell contrast, not a district mean and not an air temperature")
    if gaps:
        print("status: not solved")
        for gap in gaps:
            print(f"furtherInformation: {gap}")
        print("No gap is printed. Empty source lines are not filled.")
        return 0
    print("status: not solved")
    print(
        "furtherInformation: the assumption card has source lines, but shade "
        "and local wind were not passed to this script. A uniform wind would "
        "not be the Landsat check."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
