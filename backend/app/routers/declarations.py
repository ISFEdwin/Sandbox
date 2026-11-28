"""Declaration intake: a broad-brush fit against the published gates.

``POST /api/declarations/intake`` does not store a declaration and does not
decide an environmental permit or a section 16 application. It returns the
fit object and a one-page annex filled from the reference file.
"""

from __future__ import annotations

from fastapi import APIRouter, Query
from fastapi.responses import Response

from app.schemas.government_fit import DeclarationIntake, DeclarationIntakeResult
from app.services.annex_export import DOCX_MEDIA_TYPE, MARKDOWN_MEDIA_TYPE, export_annex
from app.services.government_fit import declaration_intake, government_fit

router = APIRouter(tags=["declarations"])


@router.post("/declarations/intake", response_model=DeclarationIntakeResult)
def intake(
    body: DeclarationIntake,
    evidence_pack: bool = Query(
        default=False,
        alias="evidencePack",
        description=(
            "When true, add an on-demand evidence pack (inputs, tool version, as-at "
            "block, thresholds-file hash, rendered annex). Not a declaration and not a "
            "determination. Nothing is stored."
        ),
    ),
) -> DeclarationIntakeResult:
    """Fit the declared facts. Missing facts are listed, not guessed."""
    result = declaration_intake(body, evidence_pack=evidence_pack)
    return DeclarationIntakeResult.model_validate(result)


@router.post(
    "/declarations/intake/export",
    summary="Export the screening-basis annex as Markdown or DOCX",
    description=(
        "Compute the annex from the declared facts and stream it as Markdown or DOCX. "
        "The text is the exact annex string the intake returns; no figure is retyped or "
        "reformatted. Read-only: nothing is stored server-side. The annex is a "
        "broad-brush fit read, not a determination."
    ),
)
def intake_export(
    body: DeclarationIntake,
    format: str = Query(default="markdown", pattern="^(markdown|docx)$"),
) -> Response:
    """Stream the annex in the requested format. No persistence."""
    payload, media_type, filename = export_annex(government_fit(body), format)
    return Response(
        content=payload,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
