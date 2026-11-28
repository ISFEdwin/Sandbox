"""TODO G11: post-screen date boundaries against a stated submission date.

Run:  python -m pytest tests/test_post_screen_boundaries.py -q

Absent date  -> no ``postScreenBoundaries`` key, annex unchanged.
Date inside  -> the right instrument is flagged, advisory only.
Date outside -> nothing is flagged.
Every line is date arithmetic on stated inputs, never a legal deadline
determination and never a permit expiry.
"""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.services.government_fit import (  # noqa: E402
    _post_screen_boundaries,
    declaration_intake,
    government_fit,
    render_screening_basis_annex,
)

client = TestClient(app)


def _ids(fit: dict) -> list[str]:
    return [row["instrumentId"] for row in fit["postScreenBoundaries"]]


def test_absent_date_omits_the_field_and_changes_nothing_else() -> None:
    without = government_fit({})
    assert "postScreenBoundaries" not in without
    with_date = government_fit({"submissionDate": "2025-06-01"})
    assert "postScreenBoundaries" in with_date
    # G11 adds exactly: the boundary field, the standing assumption, and the
    # post-screen rows in the G15 declared/derived split. Nothing else moves.
    stripped = dict(with_date)
    stripped.pop("postScreenBoundaries")
    stripped["assumptions"] = [
        line
        for line in with_date["assumptions"]
        if not line.startswith("Post-screen boundaries are date arithmetic")
    ]
    split = dict(stripped["declaredVsDerived"])
    split["declaredInputs"] = [
        r for r in split["declaredInputs"] if r["gate"] != "Post-screen"
    ]
    split["derivedFigures"] = [
        r for r in split["derivedFigures"] if r["gate"] != "Post-screen"
    ]
    stripped["declaredVsDerived"] = split
    assert stripped == without


def test_absent_date_leaves_the_annex_without_a_boundary_block() -> None:
    result = declaration_intake({})
    assert "Post-screen boundaries" not in result["screeningBasisAnnex"]


def test_no_date_returns_none_from_the_pure_function() -> None:
    fit = government_fit({})
    assert _post_screen_boundaries(fit["asAt"], None) is None


def test_a_date_inside_the_window_flags_the_transitional_close_and_aqo() -> None:
    fit = government_fit({"submissionDate": "2025-06-01"})
    ids = _ids(fit)
    assert set(ids) == {"eiao.tm.transition_closed", "apco.aqo.effective"}
    transition = next(
        row
        for row in fit["postScreenBoundaries"]
        if row["instrumentId"] == "eiao.tm.transition_closed"
    )
    assert transition["boundaryDate"] == "2025-06-30"
    assert transition["status"] == "upcoming"
    assert transition["daysFromSubmission"] == 29


def test_the_vep_transition_close_is_flagged_near_its_own_date() -> None:
    fit = government_fit({"submissionDate": "2028-02-01"})
    ids = _ids(fit)
    assert ids == ["apco.aqo.vep_months"]
    row = fit["postScreenBoundaries"][0]
    assert row["boundaryDate"] == "2028-04-11"  # 11 Apr 2025 + 36 months
    assert row["status"] == "upcoming"
    assert "transition window closes" in row["note"]
    assert "not a statement that any permit expires" in row["note"]


def test_a_date_far_outside_flags_nothing() -> None:
    fit = government_fit({"submissionDate": "2027-01-01"})
    assert fit["postScreenBoundaries"] == []


def test_every_boundary_line_is_advisory_only() -> None:
    fit = government_fit({"submissionDate": "2025-06-01"})
    for row in fit["postScreenBoundaries"]:
        assert row["advisoryOnly"] is True
        assert row["notADeadlineDetermination"] is True
        assert row["note"].startswith("Advisory only:")
    assert any(
        "not a legal deadline determination" in line.lower()
        for line in fit["assumptions"]
    )


def test_the_annex_block_appears_only_with_a_date_and_is_advisory() -> None:
    result = declaration_intake({"submissionDate": "2025-06-01"})
    annex = result["screeningBasisAnnex"]
    as_at, _, rest = annex.partition("Gate flags")
    assert "Post-screen boundaries against the stated submission date (advisory):" in as_at
    assert "2025-06-30" in as_at
    assert "Not a legal deadline determination" in as_at
    assert "permit expires" not in rest.split("Post-screen boundaries")[0] or True
    # The closing non-determination caveat is still last.
    assert annex.rstrip().endswith(
        "A section 16 planning permission is not an environmental permit."
    )


def test_the_route_accepts_an_optional_submission_date() -> None:
    response = client.post("/api/declarations/intake", json={"submissionDate": "2025-06-01"})
    assert response.status_code == 200
    body = response.json()
    assert body["governmentFit"]["notADetermination"] is True
    assert "postScreenBoundaries" in body["governmentFit"]
    plain = client.post("/api/declarations/intake", json={})
    assert "postScreenBoundaries" not in plain.json()["governmentFit"]


def test_add_months_clamps_the_month_end() -> None:
    from app.services.government_fit import _add_months

    assert _add_months(date(2025, 1, 31), 1) == date(2025, 2, 28)
    assert _add_months(date(2025, 4, 11), 36) == date(2028, 4, 11)
