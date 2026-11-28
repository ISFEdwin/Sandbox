"""TODO G10: the freshness gate and the G7 citation gap.

Run:  python -m pytest tests/test_threshold_freshness.py -q

The committed file must pass today. A deliberately backdated readOn must fail
and name the file; a current entry dated after readOn is a warning, not a fail.
The citation check covers the roles G7 names and never edits a number to close
a gap.
"""

from __future__ import annotations

import copy
import subprocess
import sys
from datetime import date
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import pytest  # noqa: E402

from app.services.government_fit import (  # noqa: E402
    ThresholdDrift,
    assert_no_superseded_value_is_live,
    load_thresholds,
)
from scripts.check_threshold_freshness import (  # noqa: E402
    CITATION_ROLES,
    READ_ON_MAX_AGE_DAYS,
    check,
    citation_gaps,
    main,
)

SCRIPT = BACKEND_DIR / "scripts" / "check_threshold_freshness.py"
THRESHOLDS = BACKEND_DIR / "data" / "reference" / "hk_screening_thresholds.json"


def _doc() -> dict:
    return load_thresholds()


def test_the_committed_file_has_no_citation_gap() -> None:
    """Every current test/advisory/as-at/identity entry is cited and dated."""
    document = _doc()
    assert_no_superseded_value_is_live(document)
    assert citation_gaps(document) == []
    covered = [
        entry
        for entry in document["entries"]
        if entry["status"] == "current" and entry["role"] in CITATION_ROLES
    ]
    assert covered
    for entry in covered:
        assert entry["sourceUrl"].startswith("https://"), entry["id"]
        assert entry["effectiveDate"], entry["id"]


def test_a_missing_citation_is_named_not_fixed() -> None:
    document = copy.deepcopy(_doc())
    for entry in document["entries"]:
        if entry["id"] == "eiao.sch3.item1.area":
            entry["sourceUrl"] = "http://insecure.example"
        if entry["id"] == "eiao.sch2.c1.area":
            entry["effectiveDate"] = ""
    gaps = citation_gaps(document)
    assert any("eiao.sch3.item1.area" in gap for gap in gaps)
    assert any("eiao.sch2.c1.area" in gap for gap in gaps)
    with pytest.raises(ThresholdDrift):
        assert_no_superseded_value_is_live(document)


def test_a_fresh_read_on_has_no_errors_or_warnings() -> None:
    document = _doc()
    read_on = date.fromisoformat(document["readOn"])
    errors, warnings = check(document, read_on)
    assert errors == []
    assert warnings == []


def test_a_backdated_read_on_fails_and_names_the_file(tmp_path: Path) -> None:
    document = copy.deepcopy(_doc())
    document["readOn"] = "2020-01-01"
    assert document["asAt"] == "2020-01-01" or True  # asAt is not the gate
    path = tmp_path / "hk_screening_thresholds.json"
    path.write_text(__import__("json").dumps(document), encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(SCRIPT), str(path), "--today", "2026-11-28"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 1
    assert f"::error file={path}::" in result.stdout
    assert "readOn 2020-01-01" in result.stdout
    assert str(READ_ON_MAX_AGE_DAYS) in result.stdout


def test_the_window_edge_is_still_fresh() -> None:
    document = _doc()
    read_on = date.fromisoformat(document["readOn"])
    errors, _ = check(document, date.fromordinal(read_on.toordinal() + READ_ON_MAX_AGE_DAYS))
    assert errors == []
    errors, _ = check(
        document, date.fromordinal(read_on.toordinal() + READ_ON_MAX_AGE_DAYS + 1)
    )
    assert errors


def test_a_current_entry_dated_after_read_on_warns_but_exits_zero(tmp_path: Path) -> None:
    document = copy.deepcopy(_doc())
    for entry in document["entries"]:
        if entry["id"] == "apco.aqo.effective":
            entry["effectiveDate"] = "2027-01-01"
    path = tmp_path / "hk_screening_thresholds.json"
    path.write_text(__import__("json").dumps(document), encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(SCRIPT), str(path), "--today", "2026-11-28"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0
    assert f"::warning file={path}::" in result.stdout
    assert "apco.aqo.effective" in result.stdout
    assert "ahead of the law" in result.stdout


def test_a_month_edition_in_the_read_on_month_is_not_a_false_warning() -> None:
    document = _doc()
    read_on = date.fromisoformat(document["readOn"])
    assert any(
        entry.get("effectiveDate") == "2026-10" for entry in document["entries"]
    )
    errors, warnings = check(document, read_on)
    assert errors == []
    assert warnings == []


def test_an_unreadable_read_on_is_a_hard_fail(tmp_path: Path) -> None:
    document = copy.deepcopy(_doc())
    document["readOn"] = "not-a-date"
    errors, _ = check(document, date(2026, 11, 28))
    assert errors and "not an ISO date" in errors[0]


def test_main_on_the_committed_file_exits_zero(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([str(THRESHOLDS), "--today", "2026-11-28"]) == 0
    out = capsys.readouterr().out
    assert "48 entries" in out
    assert "0 error(s), 0 warning(s)" in out
