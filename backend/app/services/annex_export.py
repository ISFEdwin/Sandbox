"""G14: structured export of the screening-basis annex (Markdown + DOCX).

The annex is the line-structured string ``render_screening_basis_annex``
returns. Its value is that the figures are not retyped, so both exporters carry
the *exact* string: Markdown is the string verbatim; DOCX writes it one
paragraph per source line with no reformatting of any number, unit or date.
"""

from __future__ import annotations

from io import BytesIO

from app.schemas.government_fit import SCREENING_LABEL
from app.services.government_fit import render_screening_basis_annex

DOCX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
MARKDOWN_MEDIA_TYPE = "text/markdown; charset=utf-8"

#: The closing non-determination caveat, as the annex's final line.
CLOSING_CAVEAT = (
    "This annex is not an environmental permit, a section 16 decision, or a "
    "determination under the EIAO or the Town Planning Ordinance. "
    "A section 16 planning permission is not an environmental permit."
)


def annex_markdown(annex: str) -> bytes:
    """The annex as Markdown bytes, verbatim (UTF-8)."""
    return annex.encode("utf-8")


def annex_docx(annex: str) -> bytes:
    """The annex as DOCX bytes, one paragraph per source line.

    Every figure is byte-identical to the API string: the text of each line is
    copied unchanged into its own paragraph, so no number, unit or date is
    reformatted. The screening label and the closing caveat are carried through
    unaltered.
    """
    from docx import Document

    if SCREENING_LABEL not in annex or CLOSING_CAVEAT not in annex:
        raise ValueError("refusing to export an annex missing the label or the caveat")

    document = Document()
    # No title/auto text is added: the document body is exactly the annex.
    for line in annex.split("\n"):
        document.add_paragraph(line)
    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def annex_docx_text(data: bytes) -> str:
    """Read a DOCX export back to its text, for the figure-equality check."""
    from docx import Document

    document = Document(BytesIO(data))
    return "\n".join(paragraph.text for paragraph in document.paragraphs)


def export_annex(fit: dict, fmt: str) -> tuple[bytes, str, str]:
    """(payload, media type, filename) for the given fit and format."""
    annex = render_screening_basis_annex(fit)
    if fmt == "markdown":
        return annex_markdown(annex), MARKDOWN_MEDIA_TYPE, "screening-basis-annex.md"
    if fmt == "docx":
        return annex_docx(annex), DOCX_MEDIA_TYPE, "screening-basis-annex.docx"
    raise ValueError(f"unsupported export format: {fmt}")
