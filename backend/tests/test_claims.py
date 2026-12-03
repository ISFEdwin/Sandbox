"""The claim ledger: bindings, verdicts, and a receipt that breaks when edited.

The load-bearing cases, in the order they matter:

* a cited claim is never labelled `computed` -- the distinction is the product;
* an unsupported number is kept in the receipt, not dropped;
* one changed digit fails verification and the failure names the claim;
* re-sealing the receipt (so the hash matches again) does not rescue a claim
  whose arithmetic no longer holds.

Run:  python tests/test_claims.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
for extra in (BACKEND_DIR, BACKEND_DIR / "scripts"):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

from app.agent import claims, grounding  # noqa: E402
from app.agent.answer import AnswerCard, StatItem, template_card  # noqa: E402

DATA_DIR = BACKEND_DIR / "data"
THRESHOLDS = "data/reference/hk_screening_thresholds.json"


def _card(**overrides) -> AnswerCard:
    base = dict(
        title="The buffer still overflows",
        sentence="Runoff exceeds storage.",
    )
    base.update(overrides)
    return AnswerCard(**base)


def _ledger(card: AnswerCard, facts: dict, **kwargs):
    return claims.build_ledger(
        card, facts, run_id="run-test", turn_id="rcpt-test", data_dir=DATA_DIR, **kwargs
    )


def _citation(record_id: str = "eiao.sch3.item1.area") -> dict:
    return {
        "id": record_id,
        "label": "EIAO Schedule 3 item 1",
        "kind": "threshold",
        "status": "current",
        "sourceUrl": "https://example.invalid/eiao",
        "sourcePath": THRESHOLDS,
        "note": "an area threshold",
    }


# --------------------------------------------------------------------------- #
# Canonical form
# --------------------------------------------------------------------------- #

def test_canonical_json_ignores_key_order_and_changes_on_one_character() -> None:
    a = claims.canonical_json({"b": 1, "a": [2, 3]})
    b = claims.canonical_json({"a": [2, 3], "b": 1})
    assert a == b, (a, b)
    assert claims.sha256_text(a) == claims.sha256_text(b)
    assert claims.sha256_text(a) != claims.sha256_text(a.replace("2", "9"))


# --------------------------------------------------------------------------- #
# Verdicts
# --------------------------------------------------------------------------- #

def test_a_free_integer_is_derived_and_says_which_rule_supports_it() -> None:
    receipt = _ledger(_card(sentence="2 projects were active in 2026."), {})
    verdicts = {(c.value, c.verdict) for c in receipt.claims}
    assert ("2", "derived") in verdicts, verdicts
    assert ("2026", "derived") in verdicts, verdicts
    assert all(c.artefact_id == claims.FREE_NUMBER_ARTEFACT for c in receipt.claims if c.verdict == "derived")
    assert claims.verify_receipt(receipt) == []


def test_a_run_number_is_computed_and_names_the_manifest_path() -> None:
    card = _card(sentence="Unstored runoff is 1.08 million m³.")
    receipt = _ledger(card, {"scenario": {"unstoredM3": 1077749.54}})
    number = next(c for c in receipt.claims if c.value == "1.08")
    assert number.verdict == "computed", number
    assert number.artefact_id == "manifest:run-test"
    assert number.span == "$.scenario.unstoredM3", number.span
    assert claims.verify_receipt(receipt) == []


def test_an_invented_number_is_kept_as_unsupported_not_dropped() -> None:
    card = _card(sentence="Runoff is about 999,999 m³.")
    receipt = _ledger(card, {"scenario": {"unstoredM3": 1077749.54}})
    bad = [c for c in receipt.claims if c.verdict == "unsupported"]
    assert len(bad) == 1, receipt.claims
    assert bad[0].value == "999,999"
    assert bad[0].artefact_id is None
    assert receipt.summary.get("unsupported") == 1
    # The live check still says the same thing, from the same claims.
    assert grounding.check_card(card, {"scenario": {"unstoredM3": 1077749.54}})
    assert claims.verify_receipt(receipt) == []


def test_a_cited_claim_is_never_labelled_computed() -> None:
    card = _card(citations=[_citation()])
    receipt = _ledger(card, {})
    cited = [c for c in receipt.claims if c.kind == "citation"]
    assert cited and all(c.verdict == "cited" for c in cited), cited
    assert not any(c.kind == "citation" and c.verdict == "computed" for c in receipt.claims)
    assert cited[0].artefact_id == f"doc:{THRESHOLDS}"
    assert claims.verify_receipt(receipt) == []


def test_a_citation_the_document_does_not_hold_is_contradicted() -> None:
    card = _card(citations=[_citation("eiao.sch3.item1.not-a-record")])
    receipt = _ledger(card, {})
    claim = next(c for c in receipt.claims if c.kind == "citation")
    assert claim.verdict == "contradicted", claim
    assert claims.verify_receipt(receipt) == []


def test_a_resolved_geometry_reference_is_cited_to_its_record() -> None:
    geometry = {
        "id": "project:park",
        "label": "HSK Park",
        "kind": "named_geometry",
        "status": "held",
        "sourceUrl": None,
        "sourcePath": "data/projects/park.json",
        "note": "Existing data geometry.",
    }
    card = _card(intent_reference="near:project:park", citations=[geometry])
    receipt = _ledger(card, {})
    claim = next(c for c in receipt.claims if c.field == "intent_reference")
    assert claim.verdict == "cited", claim
    assert claim.artefact_id == "geom:project:park", claim
    assert claims.verify_receipt(receipt) == []


def test_a_template_card_has_no_unsupported_claim() -> None:
    facts = {
        "inputs": {"rainfallMm": 50},
        "scenario": {"unstoredM3": 1077749.54, "wetAreaHa": 12.5, "heatBlendedMean": 31.25},
        "baseline": {"unstoredM3": 1077749.54, "wetAreaHa": 12.5, "heatBlendedMean": 31.25},
        "delta": {"unstoredM3": 0.0, "wetAreaHa": 0.0, "heatBlendedMean": 0.0},
        "ratios": {"unstoredOverRunoff": 0.95},
        "tide": {},
        "applied": [],
        "skipped": [],
        "data": {"reason": "no language model is configured"},
    }
    receipt = _ledger(template_card(facts), facts)
    verdicts = {c.verdict for c in receipt.claims}
    assert "unsupported" not in verdicts, [c for c in receipt.claims if c.verdict == "unsupported"]
    assert verdicts <= {"computed", "derived"}, verdicts
    assert claims.verify_receipt(receipt) == []


# --------------------------------------------------------------------------- #
# Adversarial: one edit, one named failure
# --------------------------------------------------------------------------- #

def test_one_changed_digit_in_a_claim_breaks_the_receipt_and_names_it() -> None:
    card = _card(sentence="Unstored runoff is 1.08 million m³.")
    receipt = _ledger(card, {"scenario": {"unstoredM3": 1077749.54}})
    receipt.claims[0].value = "1.09"
    failures = claims.verify_receipt(receipt)
    assert failures, "a tampered value must fail"
    joined = " | ".join(failures)
    assert "receipt_sha256 mismatch" in joined, joined
    assert "c1" in joined and "1.09" in joined, joined


def test_a_resealed_receipt_still_fails_on_arithmetic() -> None:
    """Recomputing the hash hides a structural edit from the hash check, not
    from the arithmetic. This is why the verifier re-evaluates claims."""
    card = _card(sentence="Unstored runoff is 1.08 million m³.")
    receipt = _ledger(card, {"scenario": {"unstoredM3": 1077749.54}})
    receipt.claims[0].value = "1.09"
    receipt.receipt_sha256 = claims.digest_of(receipt)
    failures = claims.verify_receipt(receipt)
    assert failures, "re-sealing must not launder a changed number"
    assert any("not supported by" in f and "1.09" in f for f in failures), failures


def test_a_changed_artefact_is_named() -> None:
    receipt = _ledger(_card(sentence="Unstored runoff is 1.08 million m³."),
                      {"scenario": {"unstoredM3": 1077749.54}})
    receipt.artefacts[0].content["scenario"]["unstoredM3"] = 1077749.55
    failures = claims.verify_receipt(receipt)
    assert any("artefact manifest:run-test: sha256 mismatch" in f for f in failures), failures


def test_a_citation_edited_in_place_is_caught_by_the_span() -> None:
    card = _card(citations=[_citation()])
    receipt = _ledger(card, {})
    doc = next(a for a in receipt.artefacts if a.id.startswith("doc:"))
    doc.content["records"]["eiao.sch3.item1.area"]["value"] = 51
    failures = claims.verify_receipt(receipt)
    joined = " | ".join(failures)
    assert "sha256 mismatch" in joined and doc.id in joined, joined


# --------------------------------------------------------------------------- #
# The file store
# --------------------------------------------------------------------------- #

def test_a_receipt_round_trips_through_the_file_store(tmp_path: Path) -> None:
    receipt = _ledger(_card(sentence="Unstored runoff is 1.08 million m³."),
                      {"scenario": {"unstoredM3": 1077749.54}})
    path = claims.write_receipt(receipt, tmp_path)
    assert path.name == "rcpt-test.json"
    loaded = claims.load_receipt(path)
    assert loaded.receipt_sha256 == receipt.receipt_sha256
    assert claims.verify_receipt(loaded) == []
    assert json.loads(path.read_text())["turn_id"] == "rcpt-test"


def test_an_unsafe_receipt_id_cannot_escape_the_store(tmp_path: Path) -> None:
    try:
        claims.receipt_path(tmp_path, "../../etc/passwd")
    except ValueError as exc:
        assert "unsafe" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("path traversal was accepted")


def _run() -> int:
    import tempfile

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
