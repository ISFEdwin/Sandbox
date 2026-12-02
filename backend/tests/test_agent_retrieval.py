"""Offline retrieval and named-geometry referents, over committed data only.

No key, no network, no embedding. The fixtures are the committed project files,
reference JSON and the waterway raster, read through the same services the live
path uses. The tests pin the load-bearing rule: a referent selects an
engine-derived site or refuses; it never invents a polygon or a regulation.

Run:
  cd backend && python tests/test_agent_retrieval.py
  cd backend && python -m pytest -q tests/test_agent_retrieval.py
"""

from __future__ import annotations

import sys
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

BACKEND_DIR = Path(__file__).resolve().parents[1]
for extra in (BACKEND_DIR, BACKEND_DIR / "scripts"):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

from app.agent import intent as intent_mod  # noqa: E402
from app.agent import retriever as retrieval  # noqa: E402
from app.agent.answer import AnswerCard, Confidence  # noqa: E402
from app.agent.grounding import check_card  # noqa: E402
from app.config import settings  # noqa: E402
from app.services import ai_plan  # noqa: E402
from app.services.intervention_geometry import ring_centroid  # noqa: E402


@contextmanager
def _retrieval(on: bool = True) -> Iterator[None]:
    old = settings.llm_retrieval_enabled
    settings.llm_retrieval_enabled = on
    try:
        yield
    finally:
        settings.llm_retrieval_enabled = on if old is None else old


def _card() -> AnswerCard:
    return AnswerCard(
        title="t", sentence="s", source="template",
        confidence=Confidence(level="Low", pct=30, note="test"),
    )


def test_retrieval_is_off_by_default_and_flag_off_is_byte_identical() -> None:
    assert settings.llm_retrieval_enabled is False, "the demo flag must default off"
    question = "Add an attenuation measure beside the planned green project."
    with _retrieval(False):
        a = intent_mod.classify_turn(question, _card())
        b = intent_mod.classify_turn(question, _card())
    assert (a.intent, a.intent_hint, a.intent_reference, a.citations) == (
        b.intent, b.intent_hint, b.intent_reference, b.citations)
    assert a.intent == "ambiguous"
    assert a.intent_hint is None and a.intent_reference is None and a.citations == []


def test_a_referent_turn_reaches_the_gate_with_a_reference() -> None:
    with _retrieval(True):
        out = intent_mod.classify_turn(
            "Add an attenuation measure beside the planned green project.", _card())
    assert out.intent == "intervention", out
    assert out.intent_hint == "add a water reservoir in the whole area", out.intent_hint
    assert out.intent_reference == "near:project:park", out.intent_reference
    assert any(c["id"] == "project:park" for c in out.citations), out.citations


def test_reference_tokens_are_deterministic() -> None:
    sentence = "Put a bioswale between the MTR station and the park."
    with _retrieval(True):
        a = intent_mod.intervention_reference(sentence)
        b = intent_mod.intervention_reference(sentence)
    assert a == b == "between:project:mtr-station+project:park", (a, b)


def test_the_trunk_road_anchor_is_absent_not_invented() -> None:
    with _retrieval(True):
        refs = retrieval.resolve_referents(
            "Create a retention basin in the block between the channel and the trunk road.")
    assert "trunk_road" in refs.missingAnchors, refs.missingAnchors
    assert refs.token is None, "an absent anchor must not produce a reference token"
    citations = {c.id: c for c in retrieval.citations_for(refs)}
    assert citations["missing:trunk_road"].status == "absent", citations


def test_a_held_project_footprint_is_a_polygon_the_data_owns() -> None:
    anchor = retrieval.resolve_geometry("project:park")
    assert anchor is not None
    assert anchor.geometry["type"] == "Polygon"
    ring = anchor.geometry["coordinates"][0]
    assert ring[0] == ring[-1] and len(ring) >= 4
    assert anchor.centroid() == ring_centroid(ring)
    assert anchor.source == "projects/park.json", anchor.source


def test_an_unknown_project_or_scene_is_not_resolved() -> None:
    assert retrieval.resolve_geometry("project:does-not-exist") is None
    refs = retrieval.resolve_referents("Add a pond by the park.", "not-a-scene")
    assert refs.missingAnchors == ["scene:not-a-scene"], refs.missingAnchors
    assert refs.geometries == [] and refs.token is None


def test_citations_are_provenance_and_never_excuse_a_made_up_figure() -> None:
    with _retrieval(True):
        refs = retrieval.resolve_referents(
            "What is the current Schedule 3 urban development area threshold?")
    citations = retrieval.citations_for(refs)
    assert [c.id for c in citations] == ["eiao.sch3.item1.area"], citations
    assert citations[0].sourceUrl, citations[0]
    assert citations[0].sourcePath == "data/reference/hk_screening_thresholds.json"
    card = AnswerCard(
        title="Screening", sentence="The answer invents 999,999 m³.",
        citations=[c.__dict__ for c in citations],
    )
    problems = check_card(card, {})
    assert len(problems) == 1 and "999,999" in problems[0], problems


def test_repealed_and_misread_rules_are_cited_alongside_the_live_one() -> None:
    with _retrieval(True):
        old = retrieval.resolve_referents(
            "Is 20 hectares still the live Schedule 3 threshold?")
        flats = retrieval.resolve_referents("Is the old 2,000-flat P.2 test still a live rule?")
        buffers = retrieval.resolve_referents("Are 20, 10 and 5 metres residential buffer rules?")
    assert [e["id"] for e in old.thresholds] == [
        "eiao.sch3.item1.area", "eiao.sch3.area.pre-2023"], old.thresholds
    assert [e["id"] for e in flats.thresholds] == ["eiao.sch2.p2"], flats.thresholds
    assert [e["id"] for e in buffers.thresholds] == [
        "hkpsg.residential.misread_20_10_5"], buffers.thresholds


def test_scope_filter_keeps_the_original_site_indices() -> None:
    g = ai_plan.load_grounding()
    g.reference = "near:project:mtr-station"
    pool = g.reservoir_sites
    eligible = retrieval.filter_sites(g.reference, pool)
    assert eligible, "the station has a near reservoir candidate in the committed pool"
    for index, site in eligible:
        assert site is pool[index], "reference filtering renumbered the pool"
        assert retrieval.satisfies_reference(g.reference, site)


def test_near_scope_orders_by_distance_and_caps_the_band() -> None:
    g = ai_plan.load_grounding()
    token = "near:project:park"
    eligible = retrieval.filter_sites(token, g.reservoir_sites)
    assert eligible, "no near candidate was found on the committed grids"
    centre = retrieval.resolve_geometry("project:park").centroid()
    distances = [retrieval._metres(s["centroid"], centre, centre[1])
                 for _, s in eligible]
    assert distances == sorted(distances), distances
    assert all(d <= retrieval.NEAR_RADIUS_M for d in distances), distances


def test_inside_scope_with_no_eligible_site_is_an_honest_refusal() -> None:
    """The park footprint holds no paving candidate. That is a refusal, not a polygon."""
    g = ai_plan.load_grounding()
    g.reference = "inside:project:park"
    assert retrieval.filter_sites(g.reference, g.paving_sites) == []
    message = ai_plan.empty_reference_message(g.reference, "add permeable paving")
    assert message and "Nothing was invented" in message, message


def test_between_scope_picks_sites_between_the_two_anchors() -> None:
    g = ai_plan.load_grounding()
    token = "between:project:mtr-station+project:park"
    eligible = retrieval.filter_sites(token, g.reservoir_sites)
    assert eligible, "no site between the station and the park"
    a = retrieval.resolve_geometry("project:mtr-station").centroid()
    b = retrieval.resolve_geometry("project:park").centroid()
    # The two anchors share nearly the same latitude, so the meaningful test is
    # the projection along the joining segment (strictly between, 0<t<1), not a
    # latitude band that would be empty by construction.
    span = retrieval._metres(a, b, a[1])
    assert span > 0
    import math
    mx = 111_320.0 * math.cos(math.radians(a[1]))
    dx, dy = (b[0] - a[0]) * mx, (b[1] - a[1]) * 110_574.0
    length2 = dx * dx + dy * dy
    for _index, site in eligible:
        lon, lat = site["centroid"]
        t = (((lon - a[0]) * mx) * dx + ((lat - a[1]) * 110_574.0) * dy) / length2
        assert 0.0 < t < 1.0, (site["centroid"], t)
        offset = math.hypot((lon - a[0]) * mx - t * dx,
                            (lat - a[1]) * 110_574.0 - t * dy)
        assert offset <= span * retrieval.BETWEEN_TOLERANCE + 1e-6, (site["centroid"], offset)


def test_north_of_scope_only_keeps_sites_north_of_the_anchor() -> None:
    g = ai_plan.load_grounding()
    token = "north_of:project:park"
    anchor_lat = retrieval.resolve_geometry("project:park").centroid()[1]
    eligible = retrieval.filter_sites(token, g.reservoir_sites)
    assert eligible, "no site north of the park"
    assert all(s["centroid"][1] > anchor_lat for _, s in eligible), eligible


def test_a_reference_with_the_wrong_anchor_count_is_refused() -> None:
    """A short `between` must not be read as `near`, and spare anchors are not dropped."""
    pool = ai_plan.load_grounding().reservoir_sites
    near = retrieval.filter_sites("near:project:park", pool)
    assert near, "the park has a near candidate, so a misread between would not be empty"
    malformed = (
        "between:project:park",
        "between:project:mtr-station+project:park+channel:0",
        "near:project:park+project:mtr-station",
        "inside:project:park+channel:0",
        "north_of:project:park+project:mtr-station",
        "inside:",
        "near:",
    )
    for token in malformed:
        assert retrieval.reference_refusal(token), token
        assert retrieval.filter_sites(token, pool) == [], token
    assert retrieval.reference_refusal("between:project:mtr-station+project:park") is None
    assert retrieval.reference_refusal("near:project:park") is None
    kept = retrieval.filter_sites("between:project:park", pool)
    assert kept == []
    assert [site["centroid"] for _, site in kept] != [site["centroid"] for _, site in near]
    with _retrieval(True):
        try:
            ai_plan.generate_proposals(
                "not-a-scene",
                "add a pond between the station and the park",
                reference="between:project:park",
            )
        except ai_plan.PlanGenerationError as exc:
            assert "requires 2 anchors" in str(exc), exc
        else:
            raise AssertionError("a one-anchor between token was accepted")


def test_an_unknown_relation_or_anchor_satisfies_nothing() -> None:
    g = ai_plan.load_grounding()
    site = g.reservoir_sites[0]
    for token in ("sideways:project:park", "near:project:does-not-exist",
                  "near:channel:99", "garbage"):
        assert retrieval.filter_sites(token, g.reservoir_sites) == [], token
        assert not retrieval.satisfies_reference(token, site), token


def test_model_materialise_drops_a_site_outside_the_reference() -> None:
    """A model that picks an id the reference does not allow gets no feature."""
    g = ai_plan.load_grounding()
    g.reference = "inside:project:park"  # no paving candidate qualifies
    provider = ai_plan.LLMProvider(api_key="", model="m")
    out = provider._materialise(
        [{"site_id": "permeable_paving#0", "intervention_type": "permeable_paving",
          "rationale": "picked a site"}],
        [], "install permeable paving in the HSK Park footprint", g)
    assert out == [], "an out-of-scope model selection was materialised"


def test_the_confirm_gate_still_receives_drafts_not_validated_features() -> None:
    g = ai_plan.load_grounding()
    g.reference = "near:project:park"
    out = ai_plan.HeuristicProvider().propose("add a water reservoir in the whole area", g)
    assert out, "no draft was produced for the near-park reference"
    for feature in out:
        assert feature["source"] == "ai"
        assert feature["params"]["status"] == "draft_pending_human_review"
        assert feature["params"]["rationale"], feature["params"]


def _run() -> int:
    tests = [(n, o) for n, o in sorted(globals().items())
             if n.startswith("test_") and callable(o)]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print(f"  PASS  {name}")
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print(f"  FAIL  {name}: {type(exc).__name__}: {exc}")
    print(f"\n{len(tests) - failed}/{len(tests)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(_run())
