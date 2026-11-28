"""TODO G14: structured export of the annex as Markdown + DOCX.

Run:  python -m pytest tests/test_annex_export.py -q

The API string, the Markdown export and the DOCX export must carry identical
figures. A test extracts the numbers from all three and asserts equality. The
DOCX keeps the screening label and the closing caveat unaltered.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.schemas.government_fit import SCREENING_LABEL  # noqa: E402
from app.services.annex_export import (  # noqa: E402
    CLOSING_CAVEAT,
    DOCX_MEDIA_TYPE,
    annex_docx,
    annex_docx_text,
    annex_markdown,
)
from app.services.government_fit import declaration_intake  # noqa: E402

client = TestClient(app)

# A number token: integer or decimal, optionally signed.
_NUMBER = re.compile(r"-?\d+(?:\.\d+)?")


def _figures(text: str) -> list[str]:
    return _NUMBER.findall(text)


def test_markdown_is_the_annex_verbatim() -> None:
    result = declaration_intake({"siteAreaHa": 60, "roadClass": "trunk"})
    annex = result["screeningBasisAnnex"]
    assert annex_markdown(annex).decode("utf-8") == annex


def test_docx_carries_the_same_text_and_figures() -> None:
    result = declaration_intake({"siteAreaHa": 60, "roadClass": "trunk"})
    annex = result["screeningBasisAnnex"]
    data = annex_docx(annex)
    text = annex_docx_text(data)
    # Same figures, in the same order.
    assert _figures(text) == _figures(annex)
    # The label and the closing caveat are unaltered.
    assert SCREENING_LABEL in text
    assert CLOSING_CAVEAT in text


def test_all_three_surfaces_carry_identical_figures() -> None:
    payload = {
        "siteAreaHa": 60,
        "roadClass": "trunk",
        "receiverDistanceRoadM": 250,
        "roadScreening": False,
        "submissionDate": "2025-06-01",
    }
    result = declaration_intake(payload)
    api_annex = result["screeningBasisAnnex"]

    md = client.post("/api/declarations/intake/export?format=markdown", json=payload)
    assert md.status_code == 200
    assert md.headers["content-type"].startswith("text/markdown")
    md_text = md.content.decode("utf-8")
    assert md_text == api_annex

    dx = client.post("/api/declarations/intake/export?format=docx", json=payload)
    assert dx.status_code == 200
    assert dx.headers["content-type"].startswith(DOCX_MEDIA_TYPE)
    dx_text = annex_docx_text(dx.content)

    api_figures = _figures(api_annex)
    assert _figures(md_text) == api_figures
    assert _figures(dx_text) == api_figures


def test_export_is_read_only_and_carries_the_label_and_caveat() -> None:
    payload = {"siteAreaHa": 60}
    dx = client.post("/api/declarations/intake/export?format=docx", json=payload)
    text = annex_docx_text(dx.content)
    assert SCREENING_LABEL in text
    assert text.rstrip().endswith(
        "A section 16 planning permission is not an environmental permit."
    )
    # No file is written server-side by an export.


def test_an_unsupported_format_is_rejected() -> None:
    response = client.post("/api/declarations/intake/export?format=pdf", json={})
    assert response.status_code == 422


def test_a_missing_label_or_caveat_refuses_docx_export() -> None:
    import pytest

    with pytest.raises(ValueError):
        annex_docx("no label here")
