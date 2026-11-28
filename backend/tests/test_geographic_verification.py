"""TODO G12: site-specific distance verification, or the honest gap.

Run:  python -m pytest tests/test_geographic_verification.py -q

No Deep Bay / specified-area / receiver designation layer is committed, and the
intake holds no site coordinates, so no computed distance exists. These tests
pin the honest behaviour: cannot-verify with the declared figure named and an
unknowns entry, never a fabricated pass. The agree/disagree comparison is
unit-tested on supplied figures only -- not as a claim that a layer exists.
"""

from __future__ import annotations

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.schemas.government_fit import SCREENING_LABEL  # noqa: E402
from app.services.government_fit import (  # noqa: E402
    _geographic_unknowns,
    _geographic_verification,
    government_fit,
)


def test_no_designation_layer_is_committed() -> None:
    """The audit is a fact about the repo, not an assumption."""
    data = BACKEND_DIR / "data"
    names = " ".join(p.name.lower() for p in data.rglob("*.json"))
    for token in ("deep_bay_buffer", "deep_bay_zone", "nef_contour", "receiver_points"):
        assert token not in names
    # Nothing in the intake locates the site either.
    from app.schemas.government_fit import DeclarationIntake

    assert "site_point" not in DeclarationIntake.model_fields
    assert "geometry" not in DeclarationIntake.model_fields


def test_cannot_verify_when_no_layer_supplies_a_computed_distance() -> None:
    result = _geographic_verification("stpReceiverM", 150.0, None)
    assert result is not None
    assert result["status"] == "cannot_verify"
    assert result["declaredM"] == 150.0
    assert result["computedM"] is None
    assert result["screeningGrade"] is True
    assert result["notASurvey"] is True
    assert result["notADesignationDetermination"] is True
    assert "cannot verify" in result["note"]
    assert "150" in result["note"]


def test_agree_is_arithmetic_agreement_not_a_pass() -> None:
    result = _geographic_verification("stpReceiverM", 150.0, 150.0)
    assert result is not None
    assert result["status"] == "agree"
    assert "not a pass" in result["note"]
    assert result["notADesignationDetermination"] is True


def test_disagree_reports_both_figures_and_picks_no_winner() -> None:
    result = _geographic_verification("stpReceiverM", 150.0, 175.0)
    assert result is not None
    assert result["status"] == "disagree"
    assert result["declaredM"] == 150.0
    assert result["computedM"] == 175.0
    assert "150" in result["note"] and "175" in result["note"]
    assert "Neither figure is preferred" in result["note"]
    assert result["notASurvey"] is True


def test_no_declared_distance_produces_no_verification_row() -> None:
    assert _geographic_verification("stpReceiverM", None, None) is None


def test_a_declared_distance_stays_further_information_with_no_layer() -> None:
    fit = government_fit({"stpM3PerDay": 6000, "stpReceiverM": 150})
    unknowns = " ".join(fit["furtherInformation"])
    assert "stpReceiverM" in unknowns
    assert "cannot verify" in unknowns
    assert "no committed public designation layer" in unknowns
    # The declared-distance flag still fires on the declaration alone; the
    # verification gap does not silently clear it or confirm it.
    assert fit["screeningLabel"] == SCREENING_LABEL
    assert fit["notADetermination"] is True
    assert fit["furtherInformation"]


def test_a_declared_deep_bay_zone_cannot_be_verified() -> None:
    fit = government_fit({"use": "residential", "deepBayBufferZone": "1", "nteh": False})
    unknowns = " ".join(fit["furtherInformation"])
    assert "deepBayBufferZone" in unknowns
    assert "no committed Deep Bay Buffer Zone 1/2 polygon layer" in unknowns
    assert "not a designation determination" in unknowns


def test_an_empty_declaration_adds_no_geographic_verification_line() -> None:
    fit = government_fit({})
    assert not any("cannot verify because no committed" in s for s in fit["furtherInformation"])
    assert _geographic_unknowns(__import__("app.schemas.government_fit", fromlist=["DeclarationIntake"]).DeclarationIntake()) == []
