"""The receipt routes, end to end: chat -> id -> read -> verify -> tamper.

This is the wiring test. `test_claims` proves the ledger arithmetic; this proves
the app actually seals a turn, returns the id the UI needs, and that the verify
route fails on a file someone edited by hand.

Run:  python tests/test_receipts_api.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
for extra in (BACKEND_DIR, BACKEND_DIR / "scripts"):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

from tests._tmpstore import isolate_store  # noqa: E402

isolate_store()

from fastapi.testclient import TestClient  # noqa: E402

from app.config import settings  # noqa: E402
from app.main import app  # noqa: E402

client = TestClient(app)


def _run() -> dict:
    return {
        "runId": "run-api-test",
        "inputs": {"rainfallMm": 50},
        "stats": {
            "scenario": {"unstoredM3": 1077749.54, "wetAreaHa": 12.5, "heatBlendedMean": 31.25},
            "baseline": {"unstoredM3": 1077749.54, "wetAreaHa": 12.5, "heatBlendedMean": 31.25},
            "delta": {"unstoredM3": 0.0, "wetAreaHa": 0.0, "heatBlendedMean": 0.0},
            "ratios": {"unstoredOverRunoff": 0.95},
        },
        "sources": {"terrain": "open3dhk-tiles", "landCover": "esa-worldcover", "lst": None},
        "interventionsApplied": [],
        "interventionsSkipped": [],
        "sanityChecks": [],
    }


def _ask() -> dict:
    response = client.post(
        "/api/scenes/hsk/chat",
        json={"question": "How much runoff is unstored?", "run": _run()},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_the_chat_response_carries_a_receipt_the_routes_can_read() -> None:
    body = _ask()
    receipt_id = body.get("receiptId") or body["answer"].get("receipt_id")
    assert receipt_id, body
    assert body["answer"]["receipt_id"] == receipt_id

    got = client.get(f"/api/receipts/{receipt_id}")
    assert got.status_code == 200, got.text
    receipt = got.json()
    assert receipt["turn_id"] == receipt_id
    assert receipt["run_id"] == "run-api-test"
    assert receipt["claims"], "a card with numbers must produce claims"

    checked = client.get(f"/api/receipts/{receipt_id}/verify")
    assert checked.status_code == 200, checked.text
    assert checked.json() == {"ok": True, "receiptId": receipt_id, "failures": []}


def test_the_stream_answer_carries_the_same_receipt_id() -> None:
    with client.stream(
        "POST", "/api/scenes/hsk/chat/stream",
        json={"question": "How much runoff is unstored?", "run": _run()},
    ) as response:
        text = "".join(response.iter_text())
    events = [
        json.loads(line[len("data: "):])
        for line in text.splitlines() if line.startswith("data: ")
    ]
    answer = next(e for e in events if e.get("event") == "answer")
    receipt_id = answer["answer"].get("receipt_id")
    assert receipt_id, answer
    assert client.get(f"/api/receipts/{receipt_id}").status_code == 200


def test_a_statute_reference_is_cited_and_never_computed() -> None:
    """The distinction the product rests on, end to end.

    Retrieval is off by default, so this turns it on for the turn in the same
    way an operator would, asks a question that names a Schedule, and checks the
    receipt binds the record as `cited`.
    """
    from app.config import settings

    old = settings.llm_retrieval_enabled
    settings.llm_retrieval_enabled = True
    try:
        # The seeded scene id: retrieval refuses an unknown area rather than
        # mapping it onto HSK, so a made-up id resolves nothing by design.
        response = client.post(
            "/api/scenes/51e03c37-5360-43b0-a094-fbaca38cd70b/chat",
            json={"question": "Does this trigger Schedule 3 of the EIAO?", "run": _run()},
        )
    finally:
        settings.llm_retrieval_enabled = old
    assert response.status_code == 200, response.text
    receipt_id = response.json()["receiptId"]
    receipt = client.get(f"/api/receipts/{receipt_id}").json()
    cited = [c for c in receipt["claims"] if c["verdict"] == "cited"]
    assert cited, receipt["claims"]
    assert all(c["kind"] == "citation" for c in cited), cited
    assert cited[0]["artefact_id"].startswith("doc:"), cited[0]
    assert not any(c["kind"] == "citation" and c["verdict"] == "computed" for c in receipt["claims"])
    assert client.get(f"/api/receipts/{receipt_id}/verify").json()["ok"] is True


def test_an_unknown_receipt_is_a_404() -> None:
    response = client.get("/api/receipts/rcpt-doesnotexist")
    assert response.status_code == 404, response.text


def test_a_tampered_file_makes_the_route_fail_and_names_the_claim() -> None:
    receipt_id = _ask()["receiptId"]
    path = settings.data_dir / "receipts" / f"{receipt_id}.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    claim = next(c for c in document["claims"] if c["verdict"] == "computed" and c["value"])
    claim["value"] = "59" if claim["value"] != "59" else "58"
    path.write_text(json.dumps(document), encoding="utf-8")

    checked = client.get(f"/api/receipts/{receipt_id}/verify")
    assert checked.status_code == 200, checked.text
    body = checked.json()
    assert body["ok"] is False, body
    joined = " | ".join(body["failures"])
    assert "receipt_sha256 mismatch" in joined, joined
    assert claim["id"] in joined and claim["value"] in joined, joined


def _run_tests() -> int:
    tests = [(n, o) for n, o in sorted(globals().items()) if n.startswith("test_")]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print(f"  PASS  {name}")
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print(f"  FAIL  {name}: {exc}")
    print(f"\n{len(tests) - failed}/{len(tests)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(_run_tests())
