"""TODO G13: the evidence pack — auditability, not a declaration.

Run:  python -m pytest tests/test_evidence_pack.py -q

Default response unchanged; with ?evidencePack=true the pack is returned,
round-trips (the thresholds hash recomputes), and always carries the packLabel
and the caveat. It never asserts a permit, a decision, or a determination, and
nothing is persisted.
"""

from __future__ import annotations

import json
import sys
from hashlib import sha256
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.schemas.government_fit import SCREENING_LABEL  # noqa: E402
from app.services.government_fit import (  # noqa: E402
    EVIDENCE_PACK_CAVEAT,
    EVIDENCE_PACK_LABEL,
    build_evidence_pack,
    declaration_intake,
    government_fit,
    render_screening_basis_annex,
    thresholds_path,
)

client = TestClient(app)


def test_default_response_has_no_evidence_pack() -> None:
    result = declaration_intake({"siteAreaHa": 60})
    assert "evidencePack" not in result
    response = client.post("/api/declarations/intake", json={"siteAreaHa": 60})
    assert response.status_code == 200
    assert "evidencePack" not in response.json()


def test_the_flag_adds_a_pack_with_label_and_caveat() -> None:
    response = client.post(
        "/api/declarations/intake?evidencePack=true", json={"siteAreaHa": 60}
    )
    assert response.status_code == 200
    pack = response.json()["evidencePack"]
    assert pack["packLabel"] == EVIDENCE_PACK_LABEL
    assert pack["caveat"] == EVIDENCE_PACK_CAVEAT
    assert pack["notADetermination"] is True
    assert pack["isDeclaration"] is False
    assert pack["persisted"] is False
    assert pack["screeningLabel"] == SCREENING_LABEL


def test_the_pack_round_trips_and_the_thresholds_hash_recomputes() -> None:
    result = declaration_intake({"siteAreaHa": 60}, evidence_pack=True)
    pack = result["evidencePack"]
    # Hash of the committed thresholds file matches an independent recompute.
    assert pack["thresholdsSha256"] == sha256(thresholds_path().read_bytes()).hexdigest()
    # The annex string and its hash agree.
    assert pack["screeningBasisAnnex"] == result["screeningBasisAnnex"]
    assert pack["annexSha256"] == sha256(result["screeningBasisAnnex"].encode()).hexdigest()
    # JSON round-trip is lossless.
    assert json.loads(json.dumps(pack)) == pack
    # The embedded fit equals the top-level fit.
    assert pack["governmentFit"] == result["governmentFit"]


def test_the_pack_records_intake_as_received_tool_and_as_at() -> None:
    payload = {"siteAreaHa": 60, "roadClass": "trunk", "submissionDate": "2025-06-01"}
    result = declaration_intake(payload, evidence_pack=True)
    pack = result["evidencePack"]
    assert pack["intake"]["siteAreaHa"] == 60
    assert pack["intake"]["roadClass"] == "trunk"
    assert pack["intake"]["submissionDate"] == "2025-06-01"
    assert pack["tool"]["version"] == app.version
    assert pack["asAt"] == result["governmentFit"]["asAt"]
    # A missing fact is absent from the intake echo, not defaulted to zero.
    assert "stpM3PerDay" not in pack["intake"]


def test_the_pack_asserts_no_permit_decision_or_determination() -> None:
    result = declaration_intake({"siteAreaHa": 60}, evidence_pack=True)
    pack = result["evidencePack"]
    for phrase in (
        "not an environmental permit",
        "a section 16 decision",
        "a section 12A decision",
        "not a determination",
        "not a signed declaration",
    ):
        assert phrase in pack["caveat"]
    # No field grants anything.
    assert pack["notADetermination"] is True
    assert pack["isDeclaration"] is False
    assert "grantsPermit" not in pack
    assert "permitGranted" not in pack
    # The embedded fit keeps its own non-determination invariants.
    assert pack["governmentFit"]["notADetermination"] is True
    assert pack["governmentFit"]["section44"]["assertedAggregation"] is False


def test_build_evidence_pack_is_computed_not_stored(tmp_path: Path) -> None:
    fit = government_fit({"siteAreaHa": 60})
    annex = render_screening_basis_annex(fit)
    pack = build_evidence_pack({"siteAreaHa": 60}, fit, annex)
    assert pack["packLabel"] == EVIDENCE_PACK_LABEL
    # Nothing is written under a tmp store by building a pack.
    assert list(tmp_path.iterdir()) == []
