"""Wire models for the claim-ledger routes.

`Receipt` itself lives in `app.agent.claims` because the chat service writes it
and the verifier script reads it; duplicating the shape here would be a second
definition of the same contract.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

__all__ = ["VerifyResponse"]


class VerifyResponse(BaseModel):
    """The outcome of re-checking a stored receipt, with every mismatch named."""

    ok: bool = Field(description="True when the receipt is internally consistent.")
    receiptId: str = Field(description="The receipt that was checked.")
    failures: list[str] = Field(
        default_factory=list,
        description="One line per mismatch, each naming the artefact or claim at fault.",
    )
