"""Frozen planner-turn evaluation: the yardstick every agent change is measured against.

The corpus lives in ``tests/corpus/agent_eval.json``. Every sentence carries a
``baseline`` route that the keyless R1 path must produce. Later steps may add a
``retrieval`` route for the same sentence; that expectation is asserted only
with ``--retrieval`` (or ``AGENT_EVAL_RETRIEVAL=1``) and the settings flag on.
Labels are never edited to make a change look better.

Two surfaces are checked for every sentence:

1. ``classify_turn`` with a code-assembled question card (no model involved);
2. ``stream_events`` with the provider forced to raise ``ProviderUnavailable``,
   the exact public-demo R1 path. The template is stubbed so routing, not run
   prose, is what is measured.

``massing`` is deliberately not a new AnswerCard intent. A massing case expects
the existing ``question`` route plus a non-empty ``parse_massing_intent`` result.

Run:
  cd backend && python tests/test_agent_eval.py
  cd backend && python tests/test_agent_eval.py --output ../docs/measurements/agent_eval_baseline.json
  cd backend && python tests/test_agent_eval.py --retrieval --output ../docs/measurements/agent_eval_retrieval.json

The same file runs under pytest: every ``test_*`` is independent and restores
all global state. The standalone ``_run()`` prints a versioned JSON summary.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

BACKEND_DIR = Path(__file__).resolve().parents[1]
for extra in (BACKEND_DIR, BACKEND_DIR / "scripts"):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

from app.agent import chat_service as cs  # noqa: E402
from app.agent import intent as intent_mod  # noqa: E402
from app.agent import llm  # noqa: E402
from app.agent.answer import AnswerCard, Confidence  # noqa: E402
from app.config import settings  # noqa: E402
from app.services.ai_plan import parse_massing_intent  # noqa: E402

CORPUS_PATH = Path(__file__).resolve().parent / "corpus" / "agent_eval.json"
RETRIEVAL_REQUESTED = "--retrieval" in sys.argv or bool(
    __import__("os").environ.get("AGENT_EVAL_RETRIEVAL"))


def _load() -> dict[str, Any]:
    return json.loads(CORPUS_PATH.read_text(encoding="utf-8"))


def _cases() -> list[dict[str, Any]]:
    return list(_load()["cases"])


def _card() -> AnswerCard:
    return AnswerCard(
        title="Evaluation placeholder",
        sentence="No model wrote this card.",
        confidence=Confidence(level="Low", pct=30, note="evaluation"),
        source="template",
        intent="question",
    )


def _expected(case: dict[str, Any]) -> str:
    if RETRIEVAL_REQUESTED:
        return str(case.get("retrieval") or case["baseline"])
    return str(case["baseline"])


@contextmanager
def _keyless() -> Iterator[None]:
    """Force the provider-unavailable path, restoring every patched global."""
    original_draft = cs._draft
    original_template = cs.template_card
    original_retrieval = getattr(settings, "llm_retrieval_enabled", None)

    def _unavailable(*_args: Any, **_kwargs: Any) -> None:
        raise llm.ProviderUnavailable("evaluation: provider forced unavailable")

    if original_retrieval is None and RETRIEVAL_REQUESTED:
        raise RuntimeError("--retrieval requires Settings.llm_retrieval_enabled")

    cs._draft = _unavailable  # type: ignore[assignment]
    cs.template_card = lambda _facts: _card()  # type: ignore[assignment]
    # Both modes set the flag. A developer's .env or a persisted override must
    # not make `mode: baseline` run the retrieval router.
    setattr(settings, "llm_retrieval_enabled", bool(RETRIEVAL_REQUESTED))
    try:
        yield
    finally:
        cs._draft = original_draft  # type: ignore[assignment]
        cs.template_card = original_template  # type: ignore[assignment]
        setattr(settings, "llm_retrieval_enabled",
                False if original_retrieval is None else original_retrieval)


def _classify(case: dict[str, Any]) -> AnswerCard:
    return intent_mod.classify_turn(str(case["text"]), _card())


def _stream(case: dict[str, Any]) -> dict[str, Any]:
    events = list(cs.stream_events(str(case["text"]), {"scenario": {}}))
    answers = [e["answer"] for e in events if e["event"] == "answer"]
    assert len(answers) == 1, (case["id"], "expected one answer", len(answers))
    assert events[-1]["event"] == "done", (case["id"], "stream did not finish")
    return dict(answers[0])


def _routing_failures(surface: str) -> list[dict[str, Any]]:
    failures: list[dict[str, Any]] = []
    with _keyless():
        for case in _cases():
            expected = _expected(case)
            try:
                routed = _classify(case) if surface == "classify_turn" else _stream(case)
                actual = str(routed.intent if surface == "classify_turn" else routed["intent"])
                assert actual == expected, (case["id"], expected, actual)
                if case.get("massing"):
                    assert parse_massing_intent(str(case["text"])), case["id"]
                hint = str(routed.intent_hint if surface == "classify_turn"
                           else (routed.get("intent_hint") or ""))
                if RETRIEVAL_REQUESTED and case.get("hintContains"):
                    assert case["hintContains"] in hint, (case["id"], case["hintContains"], hint)
                if RETRIEVAL_REQUESTED and case.get("referenceContains"):
                    reference = (getattr(routed, "intent_reference", None)
                                 if surface == "classify_turn" else routed.get("intent_reference"))
                    assert case["referenceContains"] in str(reference), (
                        case["id"], case["referenceContains"], reference)
                if RETRIEVAL_REQUESTED and case.get("citationIds"):
                    refs = getattr(routed, "citations", None) if surface == "classify_turn" \
                        else routed.get("citations")
                    actual_ids = {str(r.get("id")) for r in (refs or [])}
                    missing = set(case["citationIds"]) - actual_ids
                    assert not missing, (case["id"], "missing citations", sorted(missing))
            except Exception as exc:  # noqa: BLE001 - reported per case in the summary
                failures.append({"id": case["id"], "surface": surface, "error": str(exc)})
    return failures


# --------------------------------------------------------------------------- #
# Corpus integrity and regulatory calibration
# --------------------------------------------------------------------------- #

def test_corpus_has_at_least_40_unique_cases_across_all_routes() -> None:
    cases = _cases()
    assert len(cases) >= 40, len(cases)
    ids = [c["id"] for c in cases]
    assert len(ids) == len(set(ids)), "duplicate corpus id"
    labels = {c["baseline"] for c in cases}
    assert {"intervention", "question", "ambiguous"} <= labels, labels
    assert any(c.get("massing") for c in cases), "no massing sub-corpus"
    for case in cases:
        assert case["baseline"] in ("intervention", "question", "ambiguous"), case
        assert str(case["text"]).strip(), case["id"]


def test_regulatory_citations_resolve_to_committed_reference_records() -> None:
    """UrbanPlanBench's regulatory axis, grounded in our own thresholds/duties."""
    reference = BACKEND_DIR / "data" / "reference"
    thresholds = json.loads((reference / "hk_screening_thresholds.json").read_text())
    duties = json.loads((reference / "regulatory_duties.json").read_text())
    known = {str(e["id"]) for e in thresholds["entries"] + duties["entries"]}
    regulatory = [c for c in _cases() if c["category"] == "regulatory"]
    assert len(regulatory) >= 12, len(regulatory)
    for case in regulatory:
        ids = case.get("citationIds") or []
        assert ids, (case["id"], "regulatory case has no calibration target")
        assert set(ids) <= known, (case["id"], sorted(set(ids) - known))


def test_named_geometry_cases_never_claim_an_unheld_anchor() -> None:
    """The trunk-road example remains an absent anchor, not invented geometry."""
    scene = json.loads((BACKEND_DIR / "data" / "scene_hsk.json").read_text())
    combined = json.dumps(scene).lower()
    assert "trunk road" not in combined, "record the new source before treating it as held"
    marked = [c for c in _cases() if c.get("requiresAbsentAnchors")]
    assert marked, "the corpus must pin the absent-anchor boundary"
    for case in marked:
        assert case["baseline"] == "intervention", case["id"]


# --------------------------------------------------------------------------- #
# The two keyless routing surfaces
# --------------------------------------------------------------------------- #

def test_classify_turn_matches_the_frozen_baseline_labels() -> None:
    failures = _routing_failures("classify_turn")
    assert not failures, failures


def test_stream_events_matches_the_frozen_baseline_labels() -> None:
    failures = _routing_failures("stream_events")
    assert not failures, failures


def test_every_intervention_keeps_a_gate_hint() -> None:
    with _keyless():
        for case in _cases():
            if _expected(case) != "intervention":
                continue
            routed = _classify(case)
            assert routed.intent_hint, (case["id"], "no confirm-gate hint")
            assert routed.intent_source in ("parser", "both"), (case["id"], routed.intent_source)


def test_identical_sentences_route_identically() -> None:
    with _keyless():
        for case in _cases():
            first = _classify(case)
            second = _classify(case)
            assert (first.intent, first.intent_hint, first.intent_source) == (
                second.intent, second.intent_hint, second.intent_source), case["id"]


def test_keyless_stream_emits_one_answer_and_finishes() -> None:
    with _keyless():
        result = _stream({"id": "stream-shape", "text": "What changed?"})
    assert result["source"] == "template", result
    assert result["intent"] == "question", result


def test_an_ungrounded_number_still_fails_with_a_citation_present() -> None:
    """Citations are provenance, never a licence to introduce a measurement."""
    from app.agent.grounding import check_card
    card = AnswerCard(
        title="A screening answer",
        sentence="The runoff is 999,999 m³.",
        citations=[{"id": "eiao.sch3.item1.area", "label": "Schedule 3"}],
    )
    problems = check_card(card, {})
    assert len(problems) == 1 and "999,999" in problems[0], problems


# --------------------------------------------------------------------------- #
# Trendable machine-readable summary
# --------------------------------------------------------------------------- #

def evaluate() -> dict[str, Any]:
    cases = _cases()
    direct = _routing_failures("classify_turn")
    streamed = _routing_failures("stream_events")
    failures = direct + streamed
    failed_ids = {f["id"] for f in failures}
    by_category: dict[str, dict[str, Any]] = {}
    for category in sorted({str(c["category"]) for c in cases}):
        subset = [c for c in cases if c["category"] == category]
        passed = sum(1 for c in subset if c["id"] not in failed_ids)
        by_category[category] = {
            "cases": len(subset), "passed": passed,
            "passRate": round(passed / len(subset), 6),
        }
    with _keyless():
        routes = Counter(_classify(c).intent for c in cases)
    passed_cases = len(cases) - len(failed_ids)
    return {
        "schemaVersion": 1,
        "mode": "retrieval" if RETRIEVAL_REQUESTED else "baseline",
        "provider": "unavailable",
        "corpus": str(CORPUS_PATH.relative_to(BACKEND_DIR.parent)),
        "corpusSha256": hashlib.sha256(CORPUS_PATH.read_bytes()).hexdigest(),
        "cases": len(cases),
        "passedCases": passed_cases,
        "passRate": round(passed_cases / len(cases), 6),
        "assertions": len(cases) * 2,
        "failures": failures,
        "byCategory": by_category,
        "routes": {key: routes.get(key, 0) for key in ("intervention", "question", "ambiguous")},
        "ambiguousRate": round(routes.get("ambiguous", 0) / len(cases), 6),
    }


def _run() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Write the JSON summary here")
    # Parsed only so standalone invocation accepts the same switch the module read.
    parser.add_argument("--retrieval", action="store_true")
    args = parser.parse_args()
    tests = [(n, o) for n, o in sorted(globals().items())
             if n.startswith("test_") and callable(o)]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print(f"  PASS  {name}")
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print(f"  FAIL  {name}: {type(exc).__name__}: {exc}")
    summary = evaluate()
    summary["suite"] = {"tests": len(tests), "passed": len(tests) - failed, "failed": failed}
    rendered = json.dumps(summary, ensure_ascii=False, indent=2)
    print("\nAGENT_EVAL_SUMMARY\n" + rendered)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
        print(f"Wrote {args.output}")
    return 1 if failed or summary["failures"] else 0


if __name__ == "__main__":
    raise SystemExit(_run())
