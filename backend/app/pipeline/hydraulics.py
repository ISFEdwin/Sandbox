"""Full-flow Manning capacity for one conduit.

This is the first piece of Increment B in ``docs/PIPELINE.md``. It is not on
the scoring path. ``hourly_storm_simulation`` still compares the district with
the published 134 mm/h rural design standard, and this module must not be used
to replace that figure until a stated roughness and a licence decision exist.

The equation is Manning's, for a section that is full and flowing under its
own slope:

    Q = (1 / n) * A * R^(2/3) * S^(1/2)

It is a screening arithmetic check on the attributes of one DSD conduit. It is
not a pipe network, not inlet control, not tailwater, not a partial-flow
curve, and not a Stormwater Drainage Manual design verification.
"""

from __future__ import annotations

import math
from typing import Any

FULL_FLOW_LABEL = "FULL_FLOW_MANNING_NOT_A_PIPE_NETWORK"

# Roughness is never invented here. The live stormwater-pipe layer (read 2 Dec
# 2026) has no MATERIAL field, so n has to be supplied as a stated assumption.
_N_MIN = 0.009
_N_MAX = 0.05


def full_flow_discharge(
    *,
    shape: str | None,
    width_mm: float | None,
    height_mm: float | None,
    length_m: float | None,
    upstream_invert_mpd: float | None,
    downstream_invert_mpd: float | None,
    manning_n: float | None,
) -> dict[str, Any]:
    """Return one conduit's full-flow discharge, or a refusal that names the gap.

    Width and height are millimetres, as in the DSD drainage-records
    dictionary. Length is metres. Invert levels are metres above the Hong Kong
    Principal Datum. A missing fact stays missing: this function does not
    substitute a typical diameter, a zero slope, or a default roughness.
    """
    refused = _refuse
    if manning_n is None:
        return refused("Manning n was not supplied, and the DSD record does not carry a material.")
    try:
        n = float(manning_n)
    except (TypeError, ValueError):
        return refused("Manning n is not a number.")
    if not _N_MIN <= n <= _N_MAX:
        return refused(
            f"Manning n {n} is outside the stated screening range {_N_MIN}–{_N_MAX}."
        )

    section = _section(shape, width_mm, height_mm)
    if section.get("status") == "refused":
        return section
    slope = _slope(length_m, upstream_invert_mpd, downstream_invert_mpd)
    if slope.get("status") == "refused":
        return slope

    area = float(section["areaM2"])
    hydraulic_radius = float(section["hydraulicRadiusM"])
    s = float(slope["slope"])
    discharge = (1.0 / n) * area * (hydraulic_radius ** (2.0 / 3.0)) * math.sqrt(s)
    return {
        "status": "computed",
        "label": FULL_FLOW_LABEL,
        "notANetworkModel": True,
        "notADesignCheck": True,
        "dischargeM3s": discharge,
        "areaM2": area,
        "hydraulicRadiusM": hydraulic_radius,
        "slope": s,
        "manningN": n,
        "shape": section["shape"],
        "assumptions": [
            "Full bore. No surcharge, no inlet control, no tailwater, no partial-flow reduction.",
            "Slope is the invert drop divided by the service length, not a surveyed energy grade.",
            "Roughness is the caller's stated Manning n. The stormwater-pipe layer does not carry a material.",
            "This discharge is one conduit in isolation. It is not an outfall capacity and not a network bottleneck.",
        ],
        "reason": None,
    }


def _section(
    shape: str | None,
    width_mm: float | None,
    height_mm: float | None,
) -> dict[str, Any]:
    kind = (shape or "").strip().lower()
    width = _positive_mm(width_mm, "width")
    if width.get("status") == "refused":
        return width
    width_m = float(width["metres"])

    if "circular" in kind:
        if height_mm not in (None, ""):
            height = _positive_mm(height_mm, "height")
            if height.get("status") == "refused":
                return height
            if abs(float(height["metres"]) - width_m) > 1e-6:
                return _refuse(
                    "A circular conduit has a width and a different height; the diameter is ambiguous."
                )
        area = math.pi * width_m * width_m / 4.0
        return {
            "status": "ok",
            "shape": "circular",
            "areaM2": area,
            "hydraulicRadiusM": width_m / 4.0,
        }

    if "rect" in kind or "box" in kind:
        height = _positive_mm(height_mm, "height")
        if height.get("status") == "refused":
            return height
        height_m = float(height["metres"])
        area = width_m * height_m
        wetted = 2.0 * (width_m + height_m)
        return {
            "status": "ok",
            "shape": "rectangular",
            "areaM2": area,
            "hydraulicRadiusM": area / wetted,
        }

    if not kind:
        return _refuse("Shape description is missing, so the section is not assumed.")
    return _refuse(f"Shape {shape!r} is not a circular or rectangular section this check can read.")


def _slope(
    length_m: float | None,
    upstream: float | None,
    downstream: float | None,
) -> dict[str, Any]:
    try:
        length = float(length_m)  # type: ignore[arg-type]
        up = float(upstream)  # type: ignore[arg-type]
        down = float(downstream)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return _refuse("Length or an invert level is missing, so the slope is not assumed.")
    if length <= 0.0:
        return _refuse("Length is not a positive number of metres.")
    drop = up - down
    if drop <= 0.0:
        return _refuse(
            "The downstream invert is not below the upstream invert, so there is no positive slope to apply."
        )
    return {"status": "ok", "slope": drop / length}


def _positive_mm(value: float | None, name: str) -> dict[str, Any]:
    try:
        mm = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return _refuse(f"{name} is missing, so the section is not assumed.")
    if mm <= 0.0:
        return _refuse(f"{name} is not a positive width in millimetres.")
    return {"status": "ok", "metres": mm / 1000.0}


def _refuse(reason: str) -> dict[str, Any]:
    return {
        "status": "refused",
        "label": FULL_FLOW_LABEL,
        "notANetworkModel": True,
        "notADesignCheck": True,
        "dischargeM3s": None,
        "reason": reason,
        "assumptions": [
            "A missing dimension, slope or roughness is left missing. It is not replaced by zero or by a typical pipe.",
        ],
    }
