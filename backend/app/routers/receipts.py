"""Receipt routes: read a turn's claim ledger, and re-check it without a model.

Two reads over a file store, deliberately:

* `GET /api/receipts/{id}`          -- the receipt, as written.
* `GET /api/receipts/{id}/verify`   -- the same check the CLI runs, named failures.

The verify route calls `claims.verify_receipt`, the function
`scripts/verify_receipt.py` calls, so the API and the offline script cannot
disagree about whether a receipt holds.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, status

from app.agent import claims
from app.config import settings
from app.schemas.receipts import VerifyResponse

router = APIRouter(prefix="/receipts", tags=["receipts"])


def _read(receipt_id: str):
    try:
        return claims.read_receipt(settings.data_dir, receipt_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"no receipt {receipt_id!r} in this store",
        ) from exc
    except OSError as exc:  # unreadable file, permissions, a broken store
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"receipt {receipt_id!r} could not be read: {exc}",
        ) from exc


@router.get("/{receipt_id}/verify", response_model=VerifyResponse,
            summary="Re-check a receipt with no model, no key and no network")
def verify(receipt_id: str) -> VerifyResponse:
    receipt = _read(receipt_id)
    failures = claims.verify_receipt(receipt)
    return VerifyResponse(ok=not failures, receiptId=receipt.turn_id, failures=failures)


@router.get("/{receipt_id}", response_model=claims.Receipt,
            summary="Read one turn's claim ledger")
def get_receipt(receipt_id: str) -> claims.Receipt:
    return _read(receipt_id)
