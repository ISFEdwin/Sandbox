#!/usr/bin/env python
"""Re-check a stored receipt without a model, an API key, or a network.

    python scripts/verify_receipt.py data/receipts/rcpt-….json
    python scripts/verify_receipt.py fixtures/*.json

Exit 0 means the receipt is internally consistent: its own hash matches, every
artefact hash matches, and every claim still follows from the artefact it names.
Exit 1 means at least one check failed, and each failure is printed with the
claim or artefact id that produced it.

This is deliberately the same `claims.verify_receipt` the API route calls.
There is one definition of "verified", not two that can drift.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.agent import claims  # noqa: E402


def _check(path: Path) -> list[str]:
    try:
        receipt = claims.load_receipt(path)
    except Exception as exc:  # noqa: BLE001 -- a malformed file is a failed check
        return [f"{path}: not a readable receipt ({type(exc).__name__}: {exc})"]
    failures = claims.verify_receipt(receipt)
    if failures:
        return [f"FAIL {path} ({receipt.turn_id}): {len(failures)} mismatch(es)"] + [
            f"  - {failure}" for failure in failures
        ]
    print(
        f"OK   {path} ({receipt.turn_id}): "
        f"{len(receipt.claims)} claims, {len(receipt.artefacts)} artefacts, "
        f"sha256 {receipt.receipt_sha256[:16]}…"
    )
    return []


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Verify Sandbox claim-ledger receipts offline.",
    )
    parser.add_argument("receipt", nargs="+", type=Path, help="receipt JSON file(s) to check")
    args = parser.parse_args(argv)

    problems: list[str] = []
    for path in args.receipt:
        problems.extend(_check(path))
    for line in problems:
        print(line)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
