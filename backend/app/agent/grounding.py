"""Number grounding: every number in an answer must come from the run.

The rule, taken from Constellation's `validate.py`: a number in the title,
sentence, cause, todo, stats or caveats must appear in the run's own outputs,
with rounding to the decimals written. Anything else is a number the model
made up, and a made-up number in a planning tool is worse than no number at
all -- it looks like a measurement.

What is free (also as in Constellation): small integers 0-12 (counts, "two
projects", step numbers) and years. Everything else has to trace back.

The check is deliberately mechanical and its verdict is surfaced in the card's
`grounding` field rather than silently enforced: a planner who sees
"ungrounded: 40,000 m³" knows to distrust that line.

Since the claim ledger landed there are two outputs over one implementation.
`bind_numbers` returns a `Claim` per number -- verdict, artefact, and the
manifest path that supports it -- and `check_card` renders the unsupported ones
into the same prose it has always produced. The prose is generated from the
claims, so the live check and the receipt cannot disagree about which number
failed; its wording is a contract other code and tests read.
"""

from __future__ import annotations

import math
import re
from typing import Any, Iterable

from app.agent.answer import AnswerCard
from app.agent.claims import (
    FREE_NUMBER_ARTEFACT,
    Claim,
    decimals_of,
    is_free_number,
    number_supported,
    widen_numbers,
)

__all__ = [
    "bind_numbers",
    "check_card",
    "extract_numbers",
    "fact_paths",
    "fact_values",
    "texts_of",
]

#: Digits only: 1, 1.5, 1,234.5. Spelled-out numbers are rejected by the prompt.
NUMBER_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")

FREE_INT_MAX = 12
YEAR_MIN = 1900
YEAR_MAX = 2100

#: Where a sentence's clauses end. A claim's `text` is the clause a number sits
#: in, so the drawer can show the sentence as written rather than a bare figure.
#: The terminator must be followed by whitespace or the end, or "1.08" would be
#: read as two clauses -- which it was, before the fixture caught it.
_CLAUSE_END = re.compile(r"[.;!?](?=\s|$)")


def _to_float(raw: str) -> float:
    return float(raw.replace(",", ""))


def _decimals(raw: str) -> int:
    return decimals_of(raw)


def _number_matches(text: str) -> Iterable[tuple[re.Match[str], str, float, int]]:
    for match in NUMBER_RE.finditer(text or ""):
        raw = match.group(0)
        yield match, raw, _to_float(raw), _decimals(raw)


def extract_numbers(text: str) -> list[tuple[str, float, int]]:
    """(raw, value, decimals written) for every number in `text`."""
    return [(raw, value, decimals) for _, raw, value, decimals in _number_matches(text)]


def _is_free(value: float, raw: str) -> bool:
    """Small integers and years carry no measurement, so they need no source."""
    return is_free_number(raw, value)


def _walk(node: Any) -> Iterable[float]:
    """Every number in a nested stats/results dict."""
    if isinstance(node, bool):
        return
    if isinstance(node, (int, float)):
        yield float(node)
    elif isinstance(node, dict):
        for value in node.values():
            yield from _walk(value)
    elif isinstance(node, (list, tuple)):
        for value in node:
            yield from _walk(value)


def fact_paths(facts: dict[str, Any]) -> Iterable[tuple[str, float]]:
    """(JSON-ish path, value) for every numeric leaf, so support can be named."""

    def walk(node: Any, path: str) -> Iterable[tuple[str, float]]:
        if isinstance(node, bool):
            return
        if isinstance(node, (int, float)):
            yield path, float(node)
        elif isinstance(node, dict):
            for key, value in node.items():
                yield from walk(value, f"{path}.{key}")
        elif isinstance(node, (list, tuple)):
            for index, value in enumerate(node):
                yield from walk(value, f"{path}[{index}]")

    return walk(facts, "$")


def fact_values(facts: dict[str, Any]) -> set[float]:
    """The numbers a model is allowed to write, with the roundings it may use.

    A run reports runoff in cubic metres (1,077,749.54) and a card reads better
    in millions (1.08), so each fact is accepted at every plausible scale and
    rounding. Without this the check would reject an honestly-rounded number and
    the revision loop would fight the model over formatting.
    """
    return widen_numbers(_walk(facts))


def _grounded(value: float, decimals: int, allowed: set[float]) -> bool:
    """True when `value` is some allowed fact rounded to `decimals` places."""
    return number_supported(value, decimals, allowed)


def _scaled_paths(facts: dict[str, Any]) -> dict[int, list[tuple[float, str]]]:
    """Every fact at every scale, keyed by the decimals it was rounded to."""
    out: dict[int, list[tuple[float, str]]] = {}
    for path, number in fact_paths(facts):
        if not math.isfinite(number):
            continue
        for scaled in (number, number / 1e3, number / 1e6, number * 100, abs(number)):
            for decimals in range(0, 5):
                out.setdefault(decimals, []).append((round(scaled, decimals), path))
            out.setdefault(-1, []).append((scaled, path))
    return out


def _supporting_path(value: float, decimals: int, scaled_paths: dict[int, list[tuple[float, str]]]) -> str | None:
    """The manifest path whose scaled value `value` is a rounding of.

    Best-effort provenance for the drawer, computed with the same tolerance as
    `_grounded`. A value can be reachable two ways (a raw fact and its scaled
    form); the first leaf in document order wins, which is stable.
    """
    for candidate, path in scaled_paths.get(decimals) or []:
        if abs(round(candidate, decimals) - value) <= max(0.5 * 10 ** -decimals, 1e-9):
            return path
    return None


def texts_of(card: AnswerCard) -> list[tuple[str, str]]:
    """(field name, text) for every field a number may appear in."""
    pairs: list[tuple[str, str]] = [
        ("title", card.title),
        ("sentence", card.sentence),
        ("cause", card.cause or ""),
        ("todo", card.todo or ""),
    ]
    pairs += [(f"caveats[{i}]", c) for i, c in enumerate(card.caveats)]
    for i, stat in enumerate(card.stats):
        pairs.append((f"stats[{i}].v", stat.v))
        if stat.ci:
            pairs.append((f"stats[{i}].ci", stat.ci))
    return pairs


def _clause(text: str, start: int, end: int) -> str:
    """The clause a number sits in, as written."""
    left = 0
    for match in _CLAUSE_END.finditer(text, 0, start):
        left = match.end()
    right = len(text)
    found = _CLAUSE_END.search(text, end)
    if found:
        right = found.start()
    return text[left:right].strip() or text


def bind_numbers(
    card: AnswerCard,
    facts: dict[str, Any],
    *,
    manifest_id: str | None = "manifest:run",
    free_artefact_id: str = FREE_NUMBER_ARTEFACT,
    allow_magnitude: bool = False,
) -> list[Claim]:
    """One claim per number in the card, with the artefact that supports it.

    Verdicts this binder can produce:

    * `derived` -- a small integer or a year, supported by the code rule rather
      than by the run. Calling these `computed` would attribute them to the
      pipeline, which did not produce them.
    * `computed` -- a number that traces to a run fact at some scale and
      rounding; `span` names the manifest path when one can be identified.
    * `unsupported` -- a number the run did not produce. It is kept, not
      dropped: a receipt that silently omits the bad line is a receipt that
      hides the one thing the reader needs to see.

    `allow_magnitude` is for cards code assembled. `run_card` writes a negative
    delta as a magnitude ("77.5 thousand m³ vs baseline"), and the number regex
    never carried signs, so the strict rule cannot see it. The claim records the
    rule it was bound under (`abs-at-scale`) rather than passing silently, and
    only template cards ask for it. Model-written cards keep the strict rule,
    byte for byte.
    """
    allowed = fact_values(facts)
    scaled = _scaled_paths(facts) if facts else {}
    magnitudes: set[float] = set()
    scaled_magnitudes: dict[int, list[tuple[float, str]]] = {}
    if allow_magnitude and facts:
        magnitudes = widen_numbers(abs(value) for value in _walk(facts))
        for path, number in fact_paths(facts):
            number = abs(number)
            if not math.isfinite(number):
                continue
            for factor in (1.0, 1e-3, 1e-6, 100.0):
                for decimals in range(0, 5):
                    scaled_magnitudes.setdefault(decimals, []).append(
                        (round(number * factor, decimals), path)
                    )
    out: list[Claim] = []
    for field_name, text in texts_of(card):
        for match, raw, value, decimals in _number_matches(text):
            clause = _clause(text, match.start(), match.end())
            if _is_free(value, raw):
                out.append(Claim(
                    field=field_name, text=clause, kind="number", value=raw,
                    verdict="derived", artefact_id=free_artefact_id,
                    span="free integer or year (grounding rule)",
                ))
                continue
            if _grounded(value, decimals, allowed):
                out.append(Claim(
                    field=field_name, text=clause, kind="number", value=raw,
                    verdict="computed", artefact_id=manifest_id,
                    span=_supporting_path(value, decimals, scaled),
                ))
                continue
            if allow_magnitude and _grounded(value, decimals, magnitudes):
                out.append(Claim(
                    field=field_name, text=clause, kind="number", value=raw,
                    verdict="computed", artefact_id=manifest_id,
                    span=_supporting_path(value, decimals, scaled_magnitudes),
                    rule="abs-at-scale",
                ))
                continue
            out.append(Claim(
                field=field_name, text=clause, kind="number", value=raw,
                verdict="unsupported", artefact_id=None, span=None,
            ))
    return out


def check_card(card: AnswerCard, facts: dict[str, Any]) -> list[str]:
    """Numbers in the card that the run does not support, each explained.

    Empty means every number traces back. The message is written for a reader,
    not for the model -- it is shown in the UI as well as fed back once. The
    wording predates the ledger and is asserted by `tests/test_agent.py`; it is
    generated here from the claims so the live check and the receipt can never
    disagree about which number failed.
    """
    return [
        f"{claim.field}: '{claim.value}' is not a number this run produced "
        f"(nearest allowed value is not within {decimals_of(claim.value or '')} decimals)"
        for claim in bind_numbers(card, facts)
        if claim.verdict == "unsupported"
    ]
