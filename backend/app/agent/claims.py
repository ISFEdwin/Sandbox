"""The claim ledger: one receipt per turn, every claim bound to an artefact.

The chat already checks numbers (`grounding.check_card`). That check is a
verdict with nowhere to live: it is a list of strings on a card, gone when the
tab closes, and re-checkable only by trusting the process that produced it.

This module turns the same mechanical check into an artefact:

    claim -> binding -> verdict -> receipt -> independent re-check

Three rules decide the shape:

1. **A verdict is a category, not a score.** `computed` is a value the run's own
   arithmetic produced. `derived` is a value produced by a stated rule over
   those values (a rounding, a free integer, a name carried by the run's own
   applied list). `cited` is a record in a committed document. `unsupported` is
   a claim with no support, kept rather than dropped. `contradicted` is a claim
   an artefact speaks against. A cited claim labelled `computed` is the single
   dishonesty this module exists to prevent.

2. **The receipt carries its own evidence.** Each artefact stores the exact
   support blob it was bound to, and the receipt hashes that blob. A verifier
   therefore needs no model, no key and no network -- and no repository -- to
   prove that a claim was not edited after the fact. When the repository *is*
   present the same hashes can be compared with the files on disk.

3. **A receipt is not a determination.** It records what supports a sentence.
   The screening label and the assumption register remain the only statement of
   what the number means.

The file store is deliberate: receipts are JSON files next to the rasters, one
per turn, written atomically. No database, no migration.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Literal

from pydantic import BaseModel, Field

__all__ = [
    "FREE_NUMBER_ARTEFACT",
    "SCHEMA_VERSION",
    "Artefact",
    "Claim",
    "Receipt",
    "build_ledger",
    "canonical_json",
    "digest_of",
    "is_free_number",
    "load_receipt",
    "new_turn_id",
    "number_supported",
    "read_receipt",
    "receipt_path",
    "sha256_text",
    "verify_receipt",
    "widen_numbers",
    "write_receipt",
]

SCHEMA_VERSION = 1

#: The code rule that makes small integers and years free. It is an artefact in
#: its own right: a claim it supports is `derived`, never `computed`, because
#: nothing in the run produced the number.
FREE_NUMBER_ARTEFACT = "rule:grounding.free-numbers"
FREE_INT_MAX = 12
YEAR_MIN = 1900
YEAR_MAX = 2100

Verdict = Literal["computed", "derived", "cited", "unsupported", "contradicted"]
ArtefactKind = Literal["run_manifest", "dataset", "document", "geometry", "computation"]

#: A receipt id becomes a filename, so anything else is refused before it can
#: escape the receipts directory.
_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


# --------------------------------------------------------------------------- #
# Canonical JSON and hashing
# --------------------------------------------------------------------------- #

def canonical_json(value: Any) -> str:
    """The one byte sequence a hash is taken over.

    Sorted keys, no insignificant whitespace, UTF-8 preserved, and NaN/Infinity
    refused: a float that cannot be written cannot be hashed reproducibly, and
    silently turning it into `null` would let two different receipts share a
    digest.
    """
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def new_turn_id() -> str:
    """A receipt id that is also a safe filename. Server-generated, never typed."""
    return f"rcpt-{uuid.uuid4().hex[:16]}"


# --------------------------------------------------------------------------- #
# The number rule, shared with grounding
# --------------------------------------------------------------------------- #

def widen_numbers(values: Iterable[Any]) -> set[float]:
    """Every number a run publishes, at every scale and rounding it may appear at.

    Moved here from `grounding.fact_values` so the verifier and the live check
    cannot drift: a receipt is re-checked with the same arithmetic that made it.
    When a claim is supported, its rounded spelling is in this set.
    """
    out: set[float] = set()
    for value in values:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            continue
        number = float(value)
        if not math.isfinite(number):
            continue
        for scaled in (number, number / 1e3, number / 1e6, number * 100, abs(number)):
            for decimals in range(0, 5):
                out.add(round(scaled, decimals))
            out.add(scaled)
    return out


def decimals_of(raw: str) -> int:
    return len(raw.split(".")[1]) if "." in raw else 0


def number_supported(value: float, decimals: int, allowed: set[float]) -> bool:
    """True when `value` is an allowed number rounded to `decimals` places.

    Kept identical to the rule `grounding.check_card` has always applied. The
    tolerance is half a unit in the last written place, so 1.08 is accepted for
    1,077,749.54 because the run's own value, scaled, is 1.07774954.
    """
    for candidate in allowed:
        if abs(round(candidate, decimals) - value) <= max(0.5 * 10 ** -decimals, 1e-9):
            return True
    return False


def _numbers_in(node: Any) -> Iterable[float]:
    """Numeric leaves of a stored artefact, ignoring booleans and numeric text."""
    if isinstance(node, bool):
        return
    if isinstance(node, (int, float)):
        yield float(node)
    elif isinstance(node, dict):
        for value in node.values():
            yield from _numbers_in(value)
    elif isinstance(node, (list, tuple)):
        for value in node:
            yield from _numbers_in(value)


def is_free_number(raw: str, value: float) -> bool:
    """The free-number rule, stated once and recorded inside the receipt."""
    if "." in raw or "," in raw:
        return False
    if YEAR_MIN <= value <= YEAR_MAX:
        return True
    return 0 <= value <= FREE_INT_MAX and value.is_integer()


# --------------------------------------------------------------------------- #
# The models
# --------------------------------------------------------------------------- #

class Artefact(BaseModel):
    """Something a claim can rest on, with its own hash.

    `content` is the exact support blob, not a pointer: a receipt that only
    named a file would be verifiable only on the machine that still holds that
    file at that version. Storing the blob is what makes the re-check offline.
    """

    id: str = Field(description="Stable id, e.g. 'manifest:run_7f3a', 'doc:data/reference/regulatory_duties.json'.")
    kind: ArtefactKind = Field(description="What kind of thing this is.")
    sha256: str = Field(description="sha256 of the canonical JSON of `content`.")
    version: str | None = Field(None, description="Dataset, manifest or document version.")
    locator: str | None = Field(None, description="Where inside the artefact the support sits.")
    content: Any = Field(description="The support blob itself, canonicalised for hashing.")

    @classmethod
    def seal(
        cls,
        artefact_id: str,
        kind: ArtefactKind,
        content: Any,
        *,
        version: str | None = None,
        locator: str | None = None,
    ) -> "Artefact":
        return cls(
            id=artefact_id,
            kind=kind,
            sha256=sha256_text(canonical_json(content)),
            version=version,
            locator=locator,
            content=content,
        )


ClaimKind = Literal["number", "name", "date", "threshold", "citation", "capability"]


class Claim(BaseModel):
    """One atomic assertion, its verdict, and the support it rests on."""

    id: str = Field(default="", description="Turn-local id, 'c1', 'c2', ...")
    field: str = Field(description="Where it was written, e.g. 'stats[0].v'.")
    text: str = Field(description="The sentence or fragment as written.")
    kind: ClaimKind = Field(description="The sort of assertion.")
    value: str | None = Field(None, description="The normalised value re-checked by the verifier.")
    verdict: Verdict = Field(description="computed, derived, cited, unsupported or contradicted.")
    artefact_id: str | None = Field(None, description="The artefact that supports, or contradicts, this claim.")
    span: str | None = Field(None, description="The quoted support inside the artefact.")
    rule: str | None = Field(
        None,
        description="The binding rule, when it is narrower than 'the number is in the artefact'. "
                    "'abs-at-scale' marks a code-assembled card that writes a signed delta as a "
                    "magnitude; the verifier applies the same rule.",
    )


class Receipt(BaseModel):
    """One turn, sealed. Written as DATA_DIR/receipts/<turn_id>.json."""

    schema_version: int = Field(SCHEMA_VERSION, description="Ledger schema version.")
    turn_id: str = Field(description="Also the filename, and the id the API accepts.")
    run_id: str | None = Field(None, description="The run the card explained, when there was one.")
    created_at: datetime = Field(description="When the receipt was sealed, UTC.")
    artefacts: list[Artefact] = Field(default_factory=list)
    claims: list[Claim] = Field(default_factory=list)
    summary: dict[str, int] = Field(default_factory=dict, description="Verdict counts.")
    tool_versions: dict[str, str] = Field(default_factory=dict)
    receipt_sha256: str = Field(default="", description="sha256 of this receipt without this field.")


def digest_of(receipt: Receipt) -> str:
    """The receipt's own hash, over its canonical form minus the hash field."""
    data = receipt.model_dump(mode="json")
    data.pop("receipt_sha256", None)
    return sha256_text(canonical_json(data))


def _seal(receipt: Receipt) -> Receipt:
    receipt.receipt_sha256 = digest_of(receipt)
    return receipt


def _summary(claims: list[Claim]) -> dict[str, int]:
    out: dict[str, int] = {}
    for claim in claims:
        out[claim.verdict] = out.get(claim.verdict, 0) + 1
    return dict(sorted(out.items()))


# --------------------------------------------------------------------------- #
# The file store
# --------------------------------------------------------------------------- #

def receipt_path(data_dir: Path | str, turn_id: str) -> Path:
    if not _SAFE_ID.match(turn_id):
        raise ValueError(f"unsafe receipt id: {turn_id!r}")
    return Path(data_dir) / "receipts" / f"{turn_id}.json"


def write_receipt(receipt: Receipt, data_dir: Path | str) -> Path:
    """Seal and write atomically, so a reader never sees a half-written receipt."""
    _seal(receipt)
    path = receipt_path(data_dir, receipt.turn_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(
        json.dumps(receipt.model_dump(mode="json"), ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(tmp, path)
    return path


def load_receipt(path: Path | str) -> Receipt:
    return Receipt.model_validate_json(Path(path).read_text(encoding="utf-8"))


def read_receipt(data_dir: Path | str, turn_id: str) -> Receipt:
    return load_receipt(receipt_path(data_dir, turn_id))


# --------------------------------------------------------------------------- #
# The binders
# --------------------------------------------------------------------------- #

def _records_of(document: dict[str, Any]) -> list[dict[str, Any]]:
    entries = document.get("entries")
    return [e for e in entries if isinstance(e, dict)] if isinstance(entries, list) else []


def _reference_records(path: Path, wanted: str) -> dict[str, Any] | None:
    """The record a citation names, read from the committed document.

    Reading the document rather than trusting the citation object is the point:
    a citation is code-owned, but the *record* is the document, and a record the
    document no longer holds is a contradiction worth surfacing.
    """
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(document, dict):
        return None
    for entry in _records_of(document):
        if str(entry.get("id")) == wanted:
            return entry
    return None


def _bind_citations(
    card: Any,
    base_dir: Path,
    artefacts: list[Artefact],
    claims: list[Claim],
) -> None:
    """Bind code-owned citations to the documents that hold their records."""
    groups: dict[str, dict[str, Any]] = {}
    for citation in card.citations or []:
        if not isinstance(citation, dict):
            continue
        kind = str(citation.get("kind") or "")
        cid = str(citation.get("id") or "")
        if not cid or kind == "data_gap":
            # A named data gap is a statement about the bundle, not support for
            # a claim. It stays in `citations` and earns no ledger line.
            continue
        source_path = str(citation.get("sourcePath") or "")
        if kind == "named_geometry":
            # A geometry reference is already the record: the retriever resolved
            # it against committed data, and its id/label/source is the support.
            record = citation
        else:
            record = _reference_records(base_dir / source_path, cid) if source_path else None
        target = (
            f"doc:{source_path}" if source_path
            else f"geom:{cid}"
        )
        if kind == "named_geometry":
            target = f"geom:{cid}"
        if record is None:
            # No document record to stand on: the citation contradicts itself.
            # The artefact records the absence, not the citation: a receipt must
            # not look as though the document held a record it does not.
            verdict: Verdict = "contradicted"
            span = canonical_json(citation)
        else:
            verdict = "cited"
            span = canonical_json(record)
        bucket = groups.setdefault(target, {"kind": "document", "records": {}, "verdict": verdict})
        if target.startswith("geom:"):
            bucket["kind"] = "geometry"
        if record is not None:
            bucket["records"][cid] = record
        if verdict == "contradicted":
            bucket["verdict"] = "contradicted"
        label = str(citation.get("label") or cid)
        claims.append(Claim(
            field=f"citations[{cid}]",
            text=label,
            kind="citation",
            value=cid,
            verdict=verdict,
            artefact_id=target,
            span=span,
        ))

    for target, bucket in groups.items():
        kind: ArtefactKind = "geometry" if bucket["kind"] == "geometry" else "document"  # type: ignore[assignment]
        existing = next((a for a in artefacts if a.id == target), None)
        if existing is not None:
            continue
        locator = ", ".join(sorted(bucket["records"])) or "no record held"
        artefacts.append(Artefact.seal(target, kind, {"records": bucket["records"]}, locator=locator))


def _bind_names(
    card: Any,
    facts: dict[str, Any],
    manifest_id: str | None,
    catalogue: list[dict[str, Any]] | None,
    artefacts: list[Artefact],
    claims: list[Claim],
) -> None:
    """Bind project names to the run's own applied/skipped lists.

    A name the run applied is `derived` from the run manifest. A name the
    catalogue holds but this run did not apply is `contradicted` when the card
    presents it as part of the run: that is the "wrong intervention" claim the
    number check used to wave through.
    """
    if manifest_id is None:
        return
    text = " ".join([card.title or "", card.sentence or "", card.cause or "", card.todo or ""])
    lowered = text.lower()
    if not lowered.strip():
        return

    in_run: set[str] = set()
    for key in ("applied", "skipped"):
        for entry in facts.get(key) or []:
            if not isinstance(entry, dict):
                continue
            for field_name in ("name", "id"):
                name = str(entry.get(field_name) or "").strip()
                if len(name) >= 4:
                    in_run.add(name)
    seen: set[str] = set()
    for name in sorted(in_run):
        if name.lower() in lowered and name.lower() not in seen:
            seen.add(name.lower())
            claims.append(Claim(
                field="sentence",
                text=name,
                kind="name",
                value=name,
                verdict="derived",
                artefact_id=manifest_id,
                span="applied[]/skipped[]",
            ))
    for entry in catalogue or []:
        name = str(entry.get("name") or "").strip()
        if len(name) < 4 or name.lower() not in lowered or name.lower() in seen:
            continue
        # It is in the catalogue, so the name is real; it is not in this run's
        # manifest, so a card that presents it as part of the run is wrong.
        if name in in_run:
            continue
        seen.add(name.lower())
        claims.append(Claim(
            field="sentence",
            text=name,
            kind="name",
            value=name,
            verdict="contradicted",
            artefact_id=manifest_id,
            span="not in applied[] or skipped[]",
        ))


def _bind_geometry_reference(card: Any, artefacts: list[Artefact], claims: list[Claim]) -> None:
    """Record the resolved geometry token the placement step must honour."""
    token = getattr(card, "intent_reference", None)
    if not token:
        return
    geom_ids = [str(c.get("id")) for c in (card.citations or []) if isinstance(c, dict)
                and c.get("kind") == "named_geometry"]
    artefact = next((a for a in artefacts if a.id == f"geom:{geom_ids[0]}"), None) if geom_ids else None
    claims.append(Claim(
        field="intent_reference",
        text=str(token),
        kind="name",
        value=str(token),
        verdict="cited" if artefact else "unsupported",
        artefact_id=artefact.id if artefact else None,
        span=canonical_json(artefact.content) if artefact else None,
    ))


def build_ledger(
    card: Any,
    facts: dict[str, Any],
    *,
    turn_id: str | None = None,
    run_id: str | None = None,
    data_dir: Path | str | None = None,
    catalogue: list[dict[str, Any]] | None = None,
    tool_versions: dict[str, str] | None = None,
) -> Receipt:
    """Split one card into claims, bind each, and seal the receipt.

    `grounding.bind_numbers` owns numbers; this module owns everything else.
    The import is local because `grounding` imports this module for the number
    rule -- the one direction that would otherwise be a cycle.
    """
    from app.agent import grounding

    if data_dir is None:
        # Resolved lazily so the verifier can import this module without the
        # application settings or a configured environment.
        from app.config import settings
        data_dir = settings.data_dir
    # Reference documents are repository files, not store files: a store
    # relocated by DATA_DIR (tests, a mounted volume) must still find the
    # documents a citation names. Resolving against `data_dir` would make the
    # cited/contradicted verdict depend on where the store happens to live.
    base_dir = Path(__file__).resolve().parents[2]

    claims: list[Claim] = []
    artefacts: list[Artefact] = []

    manifest_id: str | None = None
    if facts:
        manifest_id = f"manifest:{run_id or 'run'}"
        artefacts.append(Artefact.seal(
            manifest_id, "run_manifest", facts, version=run_id, locator="build_facts(run)",
        ))
    claims.extend(grounding.bind_numbers(
        card, facts, manifest_id=manifest_id, free_artefact_id=FREE_NUMBER_ARTEFACT,
        # Only a card the pipeline assembled may bind a signed delta's magnitude.
        # A model-written card keeps the strict rule it has always had.
        allow_magnitude=getattr(card, "source", "model") == "template",
    ))
    if any(c.artefact_id == FREE_NUMBER_ARTEFACT for c in claims) and not any(
        a.id == FREE_NUMBER_ARTEFACT for a in artefacts
    ):
        artefacts.append(Artefact.seal(
            FREE_NUMBER_ARTEFACT, "computation",
            {"freeIntMax": FREE_INT_MAX, "yearMin": YEAR_MIN, "yearMax": YEAR_MAX},
            version=str(SCHEMA_VERSION), locator="grounding free-number rule",
        ))

    _bind_names(card, facts, manifest_id, catalogue, artefacts, claims)
    _bind_citations(card, base_dir, artefacts, claims)
    _bind_geometry_reference(card, artefacts, claims)

    for index, claim in enumerate(claims, start=1):
        claim.id = f"c{index}"

    return _seal(Receipt(
        schema_version=SCHEMA_VERSION,
        turn_id=turn_id or new_turn_id(),
        run_id=run_id,
        created_at=datetime.now(timezone.utc),
        artefacts=artefacts,
        claims=claims,
        summary=_summary(claims),
        tool_versions=dict(tool_versions or {}),
    ))


# --------------------------------------------------------------------------- #
# Re-check, with no model, no key and no network
# --------------------------------------------------------------------------- #

def verify_receipt(receipt: Receipt) -> list[str]:
    """Every mismatch, named. Empty means the receipt is internally consistent.

    Three independent things are checked, because three different edits are
    possible: the receipt hash catches a changed claim or verdict, each
    artefact hash catches changed evidence, and each claim is re-evaluated
    against its artefact so a *consistently* edited receipt (hash recomputed
    too) still fails on arithmetic.
    """
    failures: list[str] = []

    if receipt.schema_version != SCHEMA_VERSION:
        failures.append(
            f"schema_version {receipt.schema_version} is not {SCHEMA_VERSION}; this verifier cannot read it"
        )
        return failures

    recomputed = digest_of(receipt)
    if recomputed != receipt.receipt_sha256:
        failures.append(
            f"receipt_sha256 mismatch: stored {receipt.receipt_sha256 or '(missing)'}, recomputed {recomputed}"
        )

    if _summary(receipt.claims) != receipt.summary:
        failures.append(
            f"summary does not match the claims: stored {receipt.summary}, counted {_summary(receipt.claims)}"
        )

    by_id: dict[str, Artefact] = {}
    for artefact in receipt.artefacts:
        if artefact.id in by_id:
            failures.append(f"artefact {artefact.id}: listed twice")
            continue
        by_id[artefact.id] = artefact
        sealed = sha256_text(canonical_json(artefact.content))
        if sealed != artefact.sha256:
            failures.append(
                f"artefact {artefact.id}: sha256 mismatch: stored {artefact.sha256}, recomputed {sealed}"
            )

    for claim in receipt.claims:
        where = f"{claim.id or '?'} {claim.field}"
        artefact = by_id.get(claim.artefact_id) if claim.artefact_id else None
        if claim.artefact_id and artefact is None:
            failures.append(f"{where}: names artefact {claim.artefact_id}, which the receipt does not hold")
            continue

        if claim.verdict == "unsupported":
            if claim.artefact_id:
                failures.append(f"{where}: marked unsupported but names artefact {claim.artefact_id}")
            continue

        if claim.verdict in ("computed", "derived"):
            if artefact is None:
                failures.append(f"{where}: marked {claim.verdict} with no artefact")
                continue
            if claim.kind == "number" and claim.value:
                raw = claim.value
                number = float(raw.replace(",", ""))
                if artefact.id == FREE_NUMBER_ARTEFACT:
                    if not is_free_number(raw, number):
                        failures.append(
                            f"{where}: '{raw}' is outside the free-number rule recorded in {artefact.id}"
                        )
                else:
                    numbers = list(_numbers_in(artefact.content))
                    allowed = widen_numbers(numbers)
                    if claim.rule == "abs-at-scale":
                        # The same rule the binder used, applied to the stored
                        # evidence: a magnitude is supported when |fact| is.
                        allowed |= widen_numbers(abs(value) for value in numbers)
                    if not number_supported(number, decimals_of(raw), allowed):
                        failures.append(
                            f"{where}: '{raw}' is not supported by {artefact.id}"
                        )
            elif claim.kind == "name" and claim.value:
                if claim.value.lower() not in canonical_json(artefact.content).lower():
                    failures.append(
                        f"{where}: '{claim.value}' is not present in {artefact.id}"
                    )
            continue

        if claim.verdict == "cited":
            if artefact is None:
                failures.append(f"{where}: marked cited with no artefact")
                continue
            if not claim.span:
                failures.append(f"{where}: marked cited with no span")
                continue
            if claim.span not in canonical_json(artefact.content):
                failures.append(
                    f"{where}: the quoted span is not in artefact {artefact.id}; the document has moved"
                )
            continue

        if claim.verdict == "contradicted":
            if artefact is None:
                failures.append(f"{where}: marked contradicted with no artefact")
                continue
            content = artefact.content
            if isinstance(content, dict) and isinstance(content.get("records"), dict):
                held = claim.value in content["records"]
            else:
                held = bool(claim.value) and claim.value.lower() in canonical_json(content).lower()
            if held:
                failures.append(
                    f"{where}: marked contradicted, but {artefact.id} now contains '{claim.value}'"
                )
            continue

        failures.append(f"{where}: unknown verdict {claim.verdict!r}")

    return failures
