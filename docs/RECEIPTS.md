# The claim ledger

A chat card is a set of sentences and numbers. This document describes the record
that says why each of them should be believed, and how a third party can check
that record without a model, an API key, or a network connection.

It is additive. The existing number check (`grounding.check_card`), the screening
label, and the assumption register are unchanged. A receipt is **not** a
determination, a signature, or a declaration: it records what supports a sentence.

---

## 1. Shape

```
claim  ->  binding  ->  verdict  ->  receipt  ->  independent re-check
```

- **Claim**: one atomic assertion from the card. A number, a project name, a cited
  record, or the resolved geometry a request named.
- **Binding**: the exact support, held inside the receipt. A value in the run
  manifest, a record in a committed reference document, or a geometry record the
  retriever resolved. Every artefact carries the support blob itself, so the
  receipt does not depend on a file still existing at that version.
- **Verdict**: a category, not a score. See §2.
- **Receipt**: one JSON file per turn, sealed with a sha256 over its own canonical
  form, stored at `DATA_DIR/receipts/<turn_id>.json`.
- **Re-check**: `backend/scripts/verify_receipt.py`, or
  `GET /api/receipts/{id}/verify`. Both call the same function.

## 2. The verdicts

| Verdict | Means | Support |
|---|---|---|
| `computed` | The run's own arithmetic produced this value. | A numeric leaf of the run manifest, at a stated scale and rounding. |
| `derived` | A stated rule produced this value from the run. | The grounding free-number rule (integers 0–12, years 1900–2100), or a name carried by the run's applied/skipped lists. |
| `cited` | A committed document holds this record. | The record itself, quoted canonically in the receipt. |
| `unsupported` | No support was found. | None. The claim is kept, not dropped — a receipt that hides the bad line hides the one thing a reader needs. |
| `contradicted` | An artefact speaks against the claim. | The artefact that contradicts it: a citation whose record the document does not hold, or a project the catalogue knows but this run did not apply. |

**A cited claim is never labelled `computed`.** That distinction is the product:
`computed` says the pipeline produced the value, `cited` says a document says it.
A reader who cannot tell those apart cannot tell an arithmetic result from a quoted
statute.

## 3. Store

```
backend/data/receipts/<turn_id>.json
```

- One file per chat turn, written atomically (temp file, then rename).
- File store only. No database, no migration.
- `turn_id` is server-generated (`rcpt-` + 16 hex characters) and is also the
  route id. Unsafe ids are refused before they can become a path.
- Receipts are runtime artefacts and are git-ignored, like the rasters. The
  committed fixtures under `backend/tests/corpus/receipts/` are the test corpus.

A turn with no run gets `receipt_id: null`: there is no manifest to bind a number
to, and a receipt whose every figure had to be called unsupported would be worse
than none.

## 4. Routes

| Route | Returns |
|---|---|
| `GET /api/receipts/{id}` | The receipt, as written. |
| `GET /api/receipts/{id}/verify` | `{ok, receiptId, failures[]}`. Re-runs every hash and every claim check. |

The chat response carries `answer.receipt_id` (also `receiptId` at the top level
of the non-streaming response). The UI draws a chip beside each stat and caveat
once that receipt is fetched, and the drawer lists claim, verdict, artefact and
span.

## 5. Verification

```bash
cd backend
./.venv313/bin/python scripts/verify_receipt.py data/receipts/rcpt-….json
```

Exit 0 means:

1. `receipt_sha256` matches a re-hash of the receipt without that field;
2. every artefact's `sha256` matches a re-hash of its stored `content`;
3. every `computed`/`derived` number is still derivable from its artefact by the
   same scale-and-rounding rule the live check uses;
4. every `cited` span is still present in its artefact;
5. every `contradicted` claim is still contradicted;
6. `summary` matches the claims.

Exit 1 names each mismatch by claim id and field, or by artefact id.

Re-sealing a tampered receipt (recomputing `receipt_sha256`) does not launder it:
step 3 re-evaluates the arithmetic. That case is a test.

## 6. What this does not do

- It does not sign anything, and it is not a declaration. Signing is B3/B4.
- It does not attribute effects (A2b).
- It does not bind every kind of claim. Project names and citations are bound;
  district names, intervention types and generic prose are not. Cited claims
  appear when the deterministic retriever resolves a reference, which is behind
  `LLM_RETRIEVAL_ENABLED` and off by default; with it off, a receipt is
  computed/derived only, and the distinction is still enforced by the binder. Those remain
  unsupported where the splitter cannot see them, and the gap is named here
  rather than papered over.
- It does not change `check_card`'s verdict for any existing card. The prose
  strings are a contract; the ledger renders the same claims into them.
