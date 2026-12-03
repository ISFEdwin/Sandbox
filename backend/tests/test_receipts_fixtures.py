"""The committed receipts are real, verifiable, and break when edited.

The corpus is three turns captured through the chat path by
`scripts/capture_receipt_fixtures.py`. This suite is the acceptance check the
plan names: each fixture verifies offline, the template receipt calls every
claim computed, and one changed digit in a copy is rejected with the claim named.

Run:  python tests/test_receipts_fixtures.py
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
for extra in (BACKEND_DIR, BACKEND_DIR / "scripts"):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

from app.agent import claims  # noqa: E402

CORPUS = BACKEND_DIR / "tests" / "corpus" / "receipts"


def _load(name: str) -> claims.Receipt:
    return claims.load_receipt(CORPUS / f"{name}.json")


def test_every_fixture_verifies_offline() -> None:
    paths = sorted(CORPUS.glob("*.json"))
    assert {p.stem for p in paths} >= {"clean", "revised", "template"}, paths
    for path in paths:
        receipt = claims.load_receipt(path)
        assert claims.verify_receipt(receipt) == [], (path.name, claims.verify_receipt(receipt))


def test_the_template_receipt_calls_every_claim_computed() -> None:
    receipt = _load("template")
    verdicts = {claim.verdict for claim in receipt.claims}
    assert verdicts <= {"computed", "derived"}, verdicts
    assert receipt.summary.get("unsupported") is None, receipt.summary
    # The signed-delta magnitude is the case that made this necessary.
    magnitudes = [c for c in receipt.claims if c.rule == "abs-at-scale"]
    assert magnitudes, [c.model_dump() for c in receipt.claims]


def test_the_revised_fixture_records_that_a_revision_happened() -> None:
    receipt = _load("revised")
    assert receipt.tool_versions.get("revised") == "True", receipt.tool_versions
    assert receipt.summary.get("unsupported") is None, receipt.summary


def test_one_changed_digit_in_a_fixture_is_rejected_by_name() -> None:
    receipt = _load("clean")
    claim = next(c for c in receipt.claims if c.verdict == "computed" and c.value)
    claim.value = "9.99"
    failures = claims.verify_receipt(receipt)
    joined = " | ".join(failures)
    assert failures, "tampering must fail"
    assert "receipt_sha256 mismatch" in joined, joined
    assert claim.id in joined and "9.99" in joined, joined


def test_a_committed_fixture_survives_the_file_store(tmp_path: Path) -> None:
    receipt = _load("clean")
    written = claims.write_receipt(receipt, tmp_path)
    again = claims.load_receipt(written)
    assert again.receipt_sha256 == receipt.receipt_sha256
    assert claims.verify_receipt(again) == []
    assert json.loads(written.read_text())["run_id"] == "run-fixture"


def _run() -> int:
    tests = [(n, o) for n, o in sorted(globals().items()) if n.startswith("test_")]
    failed = 0
    for name, fn in tests:
        try:
            if "tmp_path" in fn.__code__.co_varnames:
                with tempfile.TemporaryDirectory() as tmp:
                    fn(Path(tmp))
            else:
                fn()
            print(f"  PASS  {name}")
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print(f"  FAIL  {name}: {exc}")
    print(f"\n{len(tests) - failed}/{len(tests)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(_run())
