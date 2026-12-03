"""Regenerate the committed receipt fixtures, through the real chat path.

Three receipts, captured with no key and no network:

  clean.json     a model card whose every number traces to the run
  revised.json   a card that was sent back once for an invented figure
  template.json  a card assembled by code because no model answered

The cards come from `chat_service.answer` with a scripted provider, so the
fixture exercises the same grounding, revision and classification the live chat
does. The receipts are then sealed with fixed turn ids so the filenames are
stable; only `created_at` (and therefore the hash) changes between runs.

    cd backend && ./.venv313/bin/python scripts/capture_receipt_fixtures.py

The output is committed. `tests/test_receipts_fixtures.py` verifies it and
tampers with a copy.
"""

from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.agent import chat_service, claims, llm  # noqa: E402
from app.agent.fake_provider import FakeProvider  # noqa: E402

OUT_DIR = BACKEND_DIR / "tests" / "corpus" / "receipts"

RUN = {
    "runId": "run-fixture",
    "inputs": {"rainfallMm": 50},
    "stats": {
        "scenario": {"unstoredM3": 1077749.54, "wetAreaHa": 12.5, "heatBlendedMean": 31.25},
        "baseline": {"unstoredM3": 1155243.83, "wetAreaHa": 12.9, "heatBlendedMean": 31.4},
        "delta": {"unstoredM3": -77494.29, "wetAreaHa": -0.4, "heatBlendedMean": -0.15},
        "ratios": {"unstoredOverRunoff": 0.952381},
    },
    "sources": {"terrain": "open3dhk-tiles", "landCover": "esa-worldcover", "lst": None},
    "interventionsApplied": [],
    "interventionsSkipped": [],
    "sanityChecks": [],
}

QUESTION = "How much runoff is unstored?"


def _card(sentence: str) -> dict:
    return {
        "title": "The buffer still overflows",
        "sentence": sentence,
        "intent": "question",
    }


def _capture(script: list, turn_id: str, name: str, tmp: Path) -> None:
    facts = chat_service.build_facts(RUN)
    # run_id=None: the chat writes no receipt of its own, so the fixture is the
    # only file this script produces.
    with llm.use_provider(FakeProvider(script)):
        answer = chat_service.answer(QUESTION, facts, run_id=None)
    receipt = claims.build_ledger(
        answer, facts, turn_id=turn_id, run_id=RUN["runId"],
        data_dir=BACKEND_DIR / "data",
        tool_versions={
            "app": "sandbox-api",
            "fixture": name,
            "card_source": answer.source,
            "revised": str(bool(answer.grounding and answer.grounding.revised)),
        },
    )
    sealed = claims.write_receipt(receipt, tmp)
    target = OUT_DIR / f"{name}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(sealed, target)
    print(f"{name:9s} {len(receipt.claims):2d} claims  {receipt.summary}  -> {target.relative_to(BACKEND_DIR)}")


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        _capture(
            [_card("At 50 mm of rain, 1.08 million m³ of runoff is not stored.")],
            "rcpt-fixture-clean", "clean", Path(tmp),
        )
        _capture(
            [
                _card("Runoff is about 999,999 m³."),
                _card("At 50 mm of rain, 1.08 million m³ of runoff is not stored."),
            ],
            "rcpt-fixture-revised", "revised", Path(tmp),
        )
        _capture(
            [llm.ProviderUnavailable("no language model is configured (fixture)")],
            "rcpt-fixture-template", "template", Path(tmp),
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
