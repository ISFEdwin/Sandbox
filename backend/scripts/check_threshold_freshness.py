#!/usr/bin/env python
"""Freshness gate for the screening reference file (TODO G10).

    python scripts/check_threshold_freshness.py [--today YYYY-MM-DD] [path]

``readOn`` is a static string; nothing else in the app notices when the cited
law moves. This check is the monitor, and CI runs it so the same failure a
developer sees locally is the one the backend job reports.

Exit codes
    1  hard fail: ``readOn`` is older than ``READ_ON_MAX_AGE_DAYS``, a date is
       unreadable, or a current citation-bearing entry has no https sourceUrl
       or no effectiveDate (the G7 citation gap, named entry by entry).
    0  clean, or soft drift only: a ``current`` entry whose effectiveDate is
       later than ``readOn`` -- the file was edited ahead of the law. That is a
       warning, not a fail, because a future commencement is legitimate data.

Annotations use the workflow's own style (``::error file=...::`` /
``::warning file=...::``) and name the entry, so the CI log points at the row
rather than at the file in general.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Mapping

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.government_fit import (  # noqa: E402
    ThresholdDrift,
    assert_no_superseded_value_is_live,
)

#: Tunable window. One constant, so the policy is a one-line change.
READ_ON_MAX_AGE_DAYS = 90

#: The roles G7 requires a primary-source citation and an effective date for.
#: ``statement`` entries are legal prose the read quotes, not thresholds, and
#: some have no separate e-Legislation point-in-time stamp; they stay outside
#: this list deliberately rather than being given a guessed date.
CITATION_ROLES = frozenset({"test", "advisory", "as-at", "identity"})

DEFAULT_PATH = BACKEND_DIR / "data" / "reference" / "hk_screening_thresholds.json"


def _month_span(value: str) -> tuple[date, date] | None:
    """(first, last) day of an ISO date or year-month; None when unreadable.

    Several entries are dated by edition month (``2026-10``). A month is a
    span, not a day: it only counts as "after readOn" when its first day is
    later than readOn, so an edition in the same month is not a false warning.
    """
    text = str(value).strip()
    try:
        if len(text) == 7:
            year, month = (int(part) for part in text.split("-"))
            first = date(year, month, 1)
            last = date(year + (month == 12), month % 12 + 1, 1) - timedelta(days=1)
            return first, last
        day = date.fromisoformat(text)
    except (ValueError, TypeError):
        return None
    return day, day


def citation_gaps(document: Mapping[str, Any]) -> list[str]:
    """Named list of G7 gaps. No number is edited to make a gap go away."""
    gaps: list[str] = []
    for entry in document.get("entries", []):
        if entry.get("status") != "current" or entry.get("role") not in CITATION_ROLES:
            continue
        entry_id = entry.get("id")
        source = entry.get("sourceUrl")
        if not isinstance(source, str) or not source.startswith("https://"):
            gaps.append(f"{entry_id}: sourceUrl is not an https:// primary-source URL")
        if not entry.get("effectiveDate"):
            gaps.append(f"{entry_id}: effectiveDate is empty")
    return gaps


def check(document: Mapping[str, Any], today: date) -> tuple[list[str], list[str]]:
    """(errors, warnings). Pure, so tests and CI see the same verdict."""
    errors: list[str] = []
    warnings: list[str] = []
    read_on = _month_span(str(document.get("readOn", "")))
    if read_on is None:
        errors.append(f"readOn {document.get('readOn')!r} is not an ISO date")
        return errors, warnings
    read_on_day = read_on[0]
    if read_on_day > today:
        errors.append(f"readOn {read_on_day} is in the future relative to {today}")
    age = (today - read_on_day).days
    if age > READ_ON_MAX_AGE_DAYS:
        errors.append(
            f"readOn {read_on_day} is {age} days old, past the "
            f"{READ_ON_MAX_AGE_DAYS}-day freshness window. Re-read the cited "
            "sources and move readOn only on that evidence."
        )
    errors.extend(citation_gaps(document))
    for entry in document.get("entries", []):
        if entry.get("status") != "current":
            continue
        effective = entry.get("effectiveDate")
        if not effective:
            continue  # already a named citation gap where G7 requires one
        span = _month_span(str(effective))
        if span is None:
            errors.append(f"{entry.get('id')}: effectiveDate {effective!r} is not readable")
        elif span[0] > read_on_day:
            warnings.append(
                f"{entry.get('id')}: status is current but effectiveDate "
                f"{effective} is after readOn {read_on_day} -- the file was "
                "edited ahead of the law. Confirm the entry is not live yet."
            )
    return errors, warnings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("path", nargs="?", type=Path, default=DEFAULT_PATH)
    parser.add_argument(
        "--today",
        type=date.fromisoformat,
        default=None,
        help="override today's date (deterministic local/CI reproduction)",
    )
    args = parser.parse_args(argv)
    path: Path = args.path
    today: date = args.today or date.today()
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
        assert_no_superseded_value_is_live(document)
    except (OSError, json.JSONDecodeError, ThresholdDrift) as exc:
        print(f"::error file={path}::{exc}")
        return 1
    errors, warnings = check(document, today)
    for message in warnings:
        print(f"::warning file={path}::{message}")
    for message in errors:
        print(f"::error file={path}::{message}")
    entries = document.get("entries", [])
    cited = sum(
        entry.get("status") == "current" and entry.get("role") in CITATION_ROLES
        for entry in entries
    )
    print(
        f"{path}: readOn {document.get('readOn')}, checked {today}; "
        f"{len(entries)} entries, {cited} current citation-bearing entries, "
        f"{len(errors)} error(s), {len(warnings)} warning(s)."
    )
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
