"""TODO G15: declared vs. derived, line by line, in the annex.

Run:  python -m pytest tests/test_declared_derived_annex.py -q

The block is additive, driven by the fit object and the intake (never by
re-parsing prose), and the closing non-determination caveat stays last.
"""

from __future__ import annotations

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.government_fit import (  # noqa: E402
    declaration_intake,
    government_fit,
    render_screening_basis_annex,
)


def _derived_area(annex: str) -> float | None:
    for line in annex.splitlines():
        if "siteAreaHa:" in line and "coverageFraction" in line:
            token = line.split("siteAreaHa:")[1].strip().split(" ")[0]
            return None if token == "none" else float(token)
    return None


def test_the_block_exists_and_is_before_the_final_caveat() -> None:
    result = declaration_intake({"siteAreaHa": 60})
    annex = result["screeningBasisAnnex"]
    assert "Declared vs. derived" in annex
    assert "Declared inputs (supplied by the party; not independently verified):" in annex
    assert "Derived figures (computed by the tool or read from the reference file):" in annex
    assert annex.rstrip().endswith(
        "A section 16 planning permission is not an environmental permit."
    )
    # The block sits after the existing sections and before the caveat.
    assert annex.index("Further information") < annex.index("Declared vs. derived")
    assert annex.index("Declared vs. derived") < annex.index("This annex is not an environmental permit")


def test_existing_sections_are_intact_and_in_order() -> None:
    annex = declaration_intake({"siteAreaHa": 60})["screeningBasisAnnex"]
    for section in (
        "As at",
        "Gate flags",
        "Thresholds applied",
        "Advisory distances, not a pass or a fail",
        "Superseded tests not applied",
        "Assumption register",
        "Further information",
        "Declared vs. derived",
    ):
        assert section in annex, section
    order = [
        annex.index(s)
        for s in (
            "As at",
            "Gate flags",
            "Thresholds applied",
            "Advisory distances, not a pass or a fail",
            "Superseded tests not applied",
            "Assumption register",
            "Further information",
            "Declared vs. derived",
        )
    ]
    assert order == sorted(order)


def test_derived_area_matches_the_fits_site_area() -> None:
    payload = {"coverageFraction": 0.25, "districtAreaHa": 48}
    result = declaration_intake(payload)
    fit = result["governmentFit"]
    annex = result["screeningBasisAnnex"]
    assert fit["schedule3"]["siteAreaHa"] == 12.0
    assert _derived_area(annex) == fit["schedule3"]["siteAreaHa"]
    assert "coverageFraction 0.25 x districtAreaHa 48 ha = 12 ha" in annex
    # The same figure is in the fit's structured split.
    row = next(
        r for r in fit["declaredVsDerived"]["derivedFigures"] if r["name"] == "siteAreaHa"
    )
    assert row["value"] == fit["schedule3"]["siteAreaHa"]


def test_the_schedule3_threshold_is_derived_from_the_reference_file() -> None:
    result = declaration_intake({"siteAreaHa": 60})
    fit = result["governmentFit"]
    row = next(
        r
        for r in fit["declaredVsDerived"]["derivedFigures"]
        if r["gate"] == "Schedule 3" and r["name"] == "threshold"
    )
    assert row["value"] == fit["schedule3"]["threshold"]["value"]
    assert "eiao.sch3.item1.area" in row["basis"]
    assert "derived from reference entry" in row["basis"]


def test_declared_inputs_are_listed_and_marked_unverified() -> None:
    result = declaration_intake({"siteAreaHa": 60, "roadClass": "trunk"})
    fit = result["governmentFit"]
    names = {r["name"] for r in fit["declaredVsDerived"]["declaredInputs"]}
    assert {"siteAreaHa", "roadClass"} <= names
    annex = result["screeningBasisAnnex"]
    assert "Schedule 3 · siteAreaHa: 60 ha" in annex
    assert "A.1 · roadClass: trunk class" in annex


def test_an_empty_declaration_still_has_the_block_and_derived_reference() -> None:
    result = declaration_intake({})
    fit = result["governmentFit"]
    assert fit["declaredVsDerived"]["declaredInputs"] == []
    assert fit["declaredVsDerived"]["derivedFigures"]
    annex = result["screeningBasisAnnex"]
    assert "Declared vs. derived" in annex
    assert "none supplied; missing facts remain in Further information." in annex
    assert fit["furtherInformation"]


def test_the_annex_and_fit_cannot_disagree_on_a_derived_number() -> None:
    """A fit whose split and gate figures disagree fails validation, so the
    annex cannot be rendered from an internally inconsistent fit."""
    import copy

    import pytest
    from pydantic import ValidationError

    from app.schemas.government_fit import GovernmentFit

    fit = government_fit({"coverageFraction": 0.25, "districtAreaHa": 48})
    # Tamper the split's derived area; validation must reject it.
    bad = copy.deepcopy(fit)
    row = next(
        r for r in bad["declaredVsDerived"]["derivedFigures"] if r["name"] == "siteAreaHa"
    )
    row["value"] = 99.0
    with pytest.raises(ValidationError):
        GovernmentFit.model_validate(bad)
    with pytest.raises(ValidationError):
        render_screening_basis_annex(bad)
    # And the untampered fit renders fine.
    assert _derived_area(render_screening_basis_annex(fit)) == 12.0
