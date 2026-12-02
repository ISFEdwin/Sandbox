"""Local, deterministic referents over artefacts the sandbox already owns.

PlanGPT's useful idea here is *local retrieval plus tooling*, not fine-tuning:
the model keeps its narrow job, and the retriever widens what a sentence can
point at. This module reads only committed artefacts — the project catalogue,
`hk_screening_thresholds.json`, `regulatory_duties.json`, the waterway mask and
the analysis grids — through the services that already own them. It makes no
model call, no network request, and uses no embedding or probabilistic ranking,
so the public keyless path stays exactly as fast and as deterministic as today.

The spatial rule is the load-bearing one: a resolved referent is a **reference
to geometry the data owns**, never permission to draw. `ai_plan` maps the
returned token onto its existing grounding pools and either selects an
engine-derived candidate or refuses. An absent anchor (the study window holds no
trunk-road geometry) stays absent and is named in `Referents.missingAnchors`.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.config import settings

__all__ = [
    "ANCHOR_NAMESPACES", "BETWEEN_TOLERANCE", "Citation", "GeometryReferent",
    "NEAR_RADIUS_M", "RELATION_WORDS", "SPATIAL_RELATIONS", "Referents",
    "citations_for", "filter_sites", "reference_refusal", "resolve_geometry",
    "resolve_referents", "satisfies_reference",
]

BACKEND_DIR = Path(__file__).resolve().parents[2]
REFERENCE_DIR = BACKEND_DIR / "data" / "reference"

#: The relations a reference may name, each with the deterministic rule it
#: selects by. `inside` filters on the candidate centroid the engine already
#: publishes; the others order candidates by distance and cap the band, so a far
#: site is never offered as a near one.
SPATIAL_RELATIONS: tuple[str, ...] = ("inside", "near", "north_of", "between")

#: The phrases that name each relation, in the order they are tried. Kept as a
#: flat table so `contracts/intent_vocabulary.json` can pin it and the client's
#: copy cannot drift — the same rule that ended cause R2 for the verb lists.
RELATION_WORDS: dict[str, str] = {
    "between": "between",
    "north of": "north_of",
    "northern side of": "north_of",
    "upstream of": "north_of",
    "inside": "inside",
    "within": "inside",
    "footprint": "inside",
    "near": "near",
    "nearby": "near",
    "beside": "near",
    "adjacent": "near",
    "close to": "near",
    "along": "near",
}

#: Anchor namespaces the committed data can resolve. Anything else — a trunk
#: road, a named river — is a data gap and is named as one.
ANCHOR_NAMESPACES: tuple[str, ...] = ("project", "channel")

#: The screening band for `near` / `north_of`, in metres. A constant of this
#: module, like `siting.RESERVOIR_SLOPE_MAX` — a rule, not a measurement.
NEAR_RADIUS_M = 600.0

#: `between` is the corridor around the segment joining two anchor centroids: a
#: candidate must project strictly between them and sit within this fraction of
#: that segment's length off it.
BETWEEN_TOLERANCE = 0.4


@dataclass(frozen=True)
class Citation:
    """One citable record. Its fields are provenance, never run output."""

    id: str
    label: str
    kind: str
    status: str
    sourceUrl: str | None = None
    sourcePath: str | None = None
    note: str | None = None


@dataclass(frozen=True)
class GeometryReferent:
    """A name and polygon already held by the data — not model-authored geometry."""

    id: str
    label: str
    kind: str
    geometry: dict[str, Any]
    source: str

    def centroid(self) -> list[float]:
        from app.services.intervention_geometry import ring_centroid
        rings = self.geometry.get("coordinates") or []
        return ring_centroid(rings[0]) if rings and rings[0] else [0.0, 0.0]


@dataclass
class Referents:
    """What a sentence named, and what it named that the data does not hold."""

    plans: list[dict[str, Any]] = field(default_factory=list)
    geometries: list[GeometryReferent] = field(default_factory=list)
    thresholds: list[dict[str, Any]] = field(default_factory=list)
    duties: list[dict[str, Any]] = field(default_factory=list)
    kind: str | None = None
    relation: str | None = None
    token: str | None = None
    missingAnchors: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------- #
# Reading the committed artefacts
# --------------------------------------------------------------------------- #

def _read(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _catalog_rows() -> list[dict[str, Any]]:
    """Planned projects that carry a footprint file, sorted by id."""
    rows: list[dict[str, Any]] = []
    for path in sorted((settings.data_dir / "projects").glob("*.json")):
        doc = _read(path)
        if doc.get("id") and doc.get("footprint"):
            rows.append({**doc, "source": f"projects/{path.name}"})
    return rows


def _project_aliases(row: dict[str, Any]) -> set[str]:
    """Names the data itself publishes, plus the plain words a planner uses."""
    pid = str(row["id"]).lower()
    name = str(row.get("name") or pid).lower()
    aliases = {pid.replace("-", " "), pid, name}
    if pid == "park":
        aliases |= {"hsk park", "the park", "planned green project", "green project"}
    elif pid == "mtr-station":
        aliases |= {"hsk mtr station", "mtr station", "the station", "station"}
    return {a for a in aliases if a}


def _polygon(value: Any) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        return None
    if value.get("type") == "Feature":
        value = value.get("geometry")
    if isinstance(value, dict) and value.get("type") == "Polygon":
        return {"type": "Polygon", "coordinates": value.get("coordinates") or []}
    return None


def _project_geometry(row: dict[str, Any]) -> GeometryReferent | None:
    """The footprint already committed for this project, if it is readable."""
    rel = str(row.get("footprint") or "")
    if not rel or ".." in rel or rel.startswith("/"):
        return None
    geometry = _polygon(_read(settings.data_dir / rel))
    if geometry is None or not (geometry.get("coordinates") or [[]])[0]:
        return None
    return GeometryReferent(
        id=f"project:{row['id']}",
        label=str(row.get("name") or row["id"]),
        kind="project",
        geometry=geometry,
        source=row.get("source") or f"projects/{row['id']}.json",
    )


def _channel_geometries() -> list[GeometryReferent]:
    """The contoured waterway components, from the mask the drainage axis uses."""
    try:
        import numpy as np

        from app.services.intervention_geometry import connected_components, contour_ring
        from app.services.sandbox_model import load_grids

        grids = load_grids()
        if grids is None:
            return []
        mask = np.load(settings.rasters_dir / "waterway_hsk.npy")
        if mask.shape != (grids.rows, grids.cols):
            return []
    except (ImportError, OSError, ValueError):
        return []

    out: list[GeometryReferent] = []
    for comp in connected_components(mask, min_size=1, connectivity=4):
        contour = contour_ring(comp["cells"], bounds=grids.bounds,
                               rows=grids.rows, cols=grids.cols)
        if contour is None:
            continue
        geometry, _enclosed, _of_component = contour
        index = len(out)
        out.append(GeometryReferent(
            id=f"channel:{index}",
            label=f"Waterway component {index}",
            kind="channel",
            geometry=geometry,
            source="rasters/waterway_hsk.npy",
        ))
    return out


def resolve_geometry(anchor_id: str) -> GeometryReferent | None:
    """Resolve one `project:<id>` / `channel:<n>` anchor, or None when absent.

    Public because `ai_plan` must be able to re-check a reference token rather
    than trust one that arrived over the wire.
    """
    if not anchor_id or ":" not in anchor_id:
        return None
    prefix, _, name = anchor_id.partition(":")
    if prefix == "project":
        for row in _catalog_rows():
            if str(row["id"]) == name:
                return _project_geometry(row)
        return None
    if prefix == "channel":
        if not name.isdigit():
            return None
        channels = _channel_geometries()
        index = int(name)
        return channels[index] if index < len(channels) else None
    return None


# --------------------------------------------------------------------------- #
# Sentence → referents
# --------------------------------------------------------------------------- #

def _named_projects(text: str) -> list[dict[str, Any]]:
    lowered = text.lower()
    matches: list[dict[str, Any]] = []
    for row in _catalog_rows():
        if any(re.search(rf"\b{re.escape(alias)}\b", lowered)
               for alias in _project_aliases(row)):
            matches.append(row)
    return matches


def _relation(text: str) -> str | None:
    """The relation the sentence names, longest phrase first so "north of" is
    not read as the bare region word "north"."""
    lowered = text.lower().replace("_", " ")
    for phrase in sorted(RELATION_WORDS, key=len, reverse=True):
        if re.search(rf"\b{re.escape(phrase)}\b", lowered):
            return RELATION_WORDS[phrase]
    return None


def _anchors(text: str) -> tuple[list[GeometryReferent], list[str]]:
    """Geometries the sentence names, and the anchors it names that are absent."""
    geometries: list[GeometryReferent] = []
    missing: list[str] = []
    for row in _named_projects(text):
        geometry = _project_geometry(row)
        if geometry is not None:
            geometries.append(geometry)
        else:
            missing.append(f"project:{row['id']}")
    if re.search(r"\bchannel\b|\bnullah\b|\bwatercourse\b", text, re.IGNORECASE):
        geometries.extend(_channel_geometries())
    # The study window holds no trunk-road, rail or river-name geometry. Naming
    # one is a fact about the data, and it is recorded rather than approximated.
    for phrase, anchor in (("trunk road", "trunk_road"), ("expressway", "expressway"),
                           ("railway", "railway"), ("river", "named_river")):
        if re.search(rf"\b{phrase}\b", text, re.IGNORECASE) and anchor not in missing:
            missing.append(anchor)
    return geometries, missing


def _kind(text: str) -> str | None:
    """The intervention kind, from the one vocabulary, then from retrieval terms."""
    from app.services.ai_plan import EN_ALIASES, POOL_FOR_KIND, _mask_false_friends

    lowered = _mask_false_friends(text.lower().replace("-", " "))
    hits: list[tuple[int, int, str]] = []
    for alias, kind in EN_ALIASES.items():
        if kind not in POOL_FOR_KIND:
            continue
        found = re.search(rf"\b{re.escape(alias)}(?:e?s)?\b", lowered)
        if found:
            hits.append((-len(alias), found.start(), kind))
    if hits:
        return sorted(hits)[0][2]
    # Terms the pinned vocabulary does not carry, each mapped onto an existing
    # engine kind. Nothing here invents a new planning object.
    if re.search(r"\b(attenuation|detention|retention|stormwater)\b", lowered):
        return "water_reservoir"
    if re.search(r"\bbioswale\b|\bdrainage\b", lowered):
        return "drainage"
    if re.search(r"\bsponge\b|\bpervious\b", lowered):
        return "permeable_paving"
    if re.search(r"\bgreening\b|\bvegetation\b", lowered):
        return "green_space"
    return None


def _token(relation: str | None, geometries: list[GeometryReferent]) -> str | None:
    """The stable reference a hint carries, or None when the sentence is unresolved."""
    if not geometries:
        return None
    relation = relation or "near"
    anchors = [g.id for g in geometries if g.kind == "project"] or [geometries[0].id]
    if relation == "between":
        if len(anchors) < 2:
            projects = [g for g in geometries if g.kind == "project"]
            channels = [g for g in geometries if g.kind == "channel"]
            if len(projects) >= 1 and channels:
                return f"between:{projects[0].id}+{channels[0].id}"
            return None
        return f"between:{anchors[0]}+{anchors[1]}"
    if relation == "north_of":
        return f"north_of:{anchors[0]}"
    if relation == "inside":
        return f"inside:{anchors[0]}"
    return f"near:{anchors[0]}"


# --------------------------------------------------------------------------- #
# Regulatory reference matching — shared-term overlap, no model
# --------------------------------------------------------------------------- #

_STOP = {
    "schedule", "ordinance", "current", "live", "rule", "rules", "threshold",
    "thresholds", "apply", "applies", "applied", "under", "does", "what",
    "which", "when", "still", "this", "that", "item", "test", "area", "areas",
    "metres", "meters", "more", "than", "less", "cover", "covers", "need",
    "minimum", "govern", "governs", "before", "from", "with", "into", "about",
    "there", "they", "their", "were", "been", "have", "has", "not",
}


def _haystack(entry: dict[str, Any]) -> str:
    return " ".join(str(entry.get(key) or "") for key in (
        "id", "family", "gate", "item", "test", "instrument", "heading", "note", "quote",
    )).lower()


def _overlap(entry: dict[str, Any], query: str) -> int:
    text = _haystack(entry)
    wanted = {w for w in re.findall(r"[a-z][a-z0-9]+", query)
              if len(w) > 4 and w not in _STOP}
    score = sum(2 for word in wanted if word in text)
    for phrase in re.findall(r"[a-z]+(?: [a-z]+){1,4}", query):
        if len(phrase) > 8 and phrase in text:
            score += len(phrase)
    item = str(entry.get("item") or "").lower()
    if item and item not in ("1", "2", "tm") and item in query:
        score += 12
    for family in ("schedule 3", "schedule 2"):
        if family in query and family in text:
            score += 8
    return score


def _regulatory(text: str, refs: Referents) -> None:
    """Resolve the published rule a regulatory question names.

    This is a deterministic query plan over the two committed tables, not a
    similarity guess. Each branch names record ids the reference files carry; an
    unknown query therefore yields no citation rather than an adjacent one.
    Repealed and not-a-rule records are returned beside the live rule only when
    the question explicitly asks about that reading.
    """
    lowered = text.lower().replace("_", " ")
    if not re.search(r"\b(schedule|eiao|regulat|statut|threshold|duty|duties|"
                     r"guidance|cumulative|velocity|svr|lvr|ozp|zoning|buffer|"
                     r"separation|ventilation|reclamation|dredg|road class|"
                     r"p\.2|a\.1|c\.1|c\.2|c\.12|i\.1)\b", lowered):
        return
    threshold_doc = _read(REFERENCE_DIR / "hk_screening_thresholds.json")
    duty_doc = _read(REFERENCE_DIR / "regulatory_duties.json")
    thresholds = {str(e.get("id")): e for e in threshold_doc.get("entries") or []
                  if isinstance(e, dict)}
    duties = {str(e.get("id")): e for e in duty_doc.get("entries") or []
              if isinstance(e, dict)}
    wanted_t: list[str] = []
    wanted_d: list[str] = []

    def take(target: list[str], *ids: str) -> None:
        for entry_id in ids:
            if entry_id not in target:
                target.append(entry_id)

    if "schedule 3" in lowered or "schedule three" in lowered:
        take(wanted_t, "eiao.sch3.item1.area")
        if "population" in lowered or "100,000" in lowered or "100000" in lowered:
            take(wanted_t, "eiao.sch3.population.pre-2023")
        if "engineering feasibility" in lowered or "feasibility study" in lowered:
            take(wanted_t, "eiao.sch3.engineering_feasibility_study.pre-2023")
        if re.search(r"\b20\s*(?:ha|hectare|hectares)?\b", lowered):
            take(wanted_t, "eiao.sch3.area.pre-2023")
    if "a.1" in lowered or ("road" in lowered and
            any(w in lowered for w in ("trunk", "expressway", "distributor", "length"))):
        take(wanted_t, "eiao.sch2.a1")
    if "c.1" in lowered and "c.12" not in lowered:
        take(wanted_t, "eiao.sch2.c1.area")
    if "c.2" in lowered:
        take(wanted_t, "eiao.sch2.c2.area", "eiao.sch2.c2.seaward_m",
             "eiao.sch2.c2.landward_m", "eiao.sch2.c2.residential_m")
    if "c.12" in lowered or "dredg" in lowered:
        take(wanted_t, "eiao.sch2.c12.volume_m3")
        if any(w in lowered for w in ("distance", "near", "boundary", "seaward", "landward")):
            take(wanted_t, "eiao.sch2.c12.seaward_m", "eiao.sch2.c12.landward_m")
    if "i.1" in lowered or "channel training" in lowered or "river training" in lowered:
        take(wanted_t, "eiao.sch2.i1.width_m", "eiao.sch2.i1.distance_m")
    if "p.2" in lowered or "2,000-flat" in lowered or "2000-flat" in lowered:
        take(wanted_t, "eiao.sch2.p2")
    if "cumulative" in lowered:
        take(wanted_d, "gn6.2023.s21", "eiao.tm.4.3.1.c.ii")
        if "residual" in lowered:
            take(wanted_d, "eiao.tm.4.4.3")
        if "interaction" in lowered:
            take(wanted_d, "eiao.tm.4.3.4.c")
    if "data collection" in lowered or "neighbouring development" in lowered:
        take(wanted_d, "gn6.2023.s21")
    if "velocity" in lowered or "svr" in lowered or "lvr" in lowered:
        take(wanted_d, "tc106.annexA.para4", "tc106.annexA.para30")
    if "absolute" in lowered and ("benchmark" in lowered or "acceptability" in lowered):
        take(wanted_d, "tc106.para6")
    if "ozp" in lowered or "zoning" in lowered or "plan identity" in lowered:
        take(wanted_t, "ozp.s_hsk_4.identity")
    if "buffer" in lowered and all(v in lowered for v in ("20", "10", "5")):
        take(wanted_t, "hkpsg.residential.misread_20_10_5")

    refs.thresholds = [thresholds[i] for i in wanted_t if i in thresholds]
    refs.duties = [duties[i] for i in wanted_d if i in duties]


def resolve_referents(text: str, scene_id: str = "") -> Referents:
    """Resolve the local identities a sentence names.

    `scene_id` is accepted so an area-keyed bundle can scope this later; the
    repository currently commits one HSK scene, so an unknown id is **not**
    silently mapped onto that scene's geometry — a wrong-area reference is the
    failure mode PIPELINE §1 exists to prevent.
    """
    refs = Referents(kind=_kind(text))
    if scene_id:
        known = {p.stem for p in (settings.data_dir / "scenes").glob("*.json")}
        if known and scene_id not in known:
            refs.missingAnchors.append(f"scene:{scene_id}")
            return refs
    geometries, missing = _anchors(text)
    refs.geometries = geometries
    refs.missingAnchors.extend(missing)
    refs.plans = [{"id": g.id.split(":", 1)[1], "name": g.label, "source": g.source}
                  for g in geometries if g.kind == "project"]
    refs.relation = _relation(text)
    if "trunk_road" in missing or "expressway" in missing:
        # The requested relation needs an anchor the bundle does not hold. The
        # token stays None so the router falls back to its coarse region rather
        # than pretending the block was resolved.
        refs.token = None
    else:
        refs.token = _token(refs.relation, geometries)
    _regulatory(text, refs)
    return refs


def citations_for(refs: Referents) -> list[Citation]:
    """The bounded, JSON-serialisable citations for a resolved turn."""
    out: list[Citation] = []
    for entry in refs.thresholds:
        out.append(Citation(
            id=str(entry.get("id")), label=str(entry.get("gate") or entry.get("id")),
            kind="threshold", status=str(entry.get("status") or "unknown"),
            sourceUrl=entry.get("sourceUrl"),
            sourcePath="data/reference/hk_screening_thresholds.json",
            note=entry.get("note"),
        ))
    for entry in refs.duties:
        out.append(Citation(
            id=str(entry.get("id")),
            label=f"{entry.get('instrument')} \u00b6{entry.get('paragraph')}",
            kind="duty", status="current" if entry.get("live") else "superseded",
            sourceUrl=entry.get("sourceUrl"),
            sourcePath="data/reference/regulatory_duties.json",
            note=entry.get("heading"),
        ))
    for geometry in refs.geometries:
        out.append(Citation(
            id=geometry.id, label=geometry.label, kind="named_geometry",
            status="held", sourcePath=geometry.source,
            note="Existing data geometry. The model points at it; it does not draw it.",
        ))
    for anchor in refs.missingAnchors:
        out.append(Citation(
            id=f"missing:{anchor}", label=f"Anchor not held: {anchor}",
            kind="data_gap", status="absent",
            sourcePath="data/ (this area bundle)",
            note="Named in the sentence, absent from the committed data. Nothing was "
                 "invented to fill it, so the request stayed on the coarse region.",
        ))
    return out


# --------------------------------------------------------------------------- #
# Applying a reference to the engine's own candidate pools
# --------------------------------------------------------------------------- #

def _metres(a: list[float], b: list[float], lat_ref: float) -> float:
    """Planar distance in metres, on the projection the project already uses."""
    mx = 111_320.0 * math.cos(math.radians(lat_ref))
    return math.hypot((a[0] - b[0]) * mx, (a[1] - b[1]) * 110_574.0)


def _inside(ring: list[list[float]], lon: float, lat: float) -> bool:
    from app.services.ai_plan import _point_in_ring
    return _point_in_ring(lon, lat, ring)


def _pair_ids(token: str) -> list[str]:
    return [part for part in token.split("+") if part]


def required_anchor_count(relation: str) -> int | None:
    """How many anchors a relation token must name, or None when unknown.

    ``between`` is a segment, so it needs both ends. Every other relation is
    about one footprint. A different count is not a quieter reading of the
    same request.
    """
    if relation == "between":
        return 2
    if relation in ("inside", "near", "north_of"):
        return 1
    return None


def reference_refusal(token: str | None) -> str | None:
    """Why this token cannot constrain placement, or None when it can.

    A usable token names a known relation, carries exactly the anchors that
    relation requires, and every anchor resolves to geometry this area holds.
    A one-anchor ``between`` or a ``near`` with a spare anchor is refused:
    treating it as a different relation would change the request.
    """
    if not token or ":" not in str(token):
        return ("The named-geometry reference is not a relation token. "
                "Nothing was substituted for it.")
    relation, _, rest = str(token).partition(":")
    needed = required_anchor_count(relation)
    if needed is None:
        return "The named-geometry reference has an unknown relation. Nothing was placed."
    anchors = _pair_ids(rest)
    if len(anchors) != needed:
        label = "anchor" if needed == 1 else "anchors"
        return (f"The named-geometry reference {relation} requires {needed} {label}. "
                "Nothing was substituted for it.")
    if any(resolve_geometry(anchor) is None for anchor in anchors):
        return ("The named-geometry reference names an anchor this area does not "
                "hold. Nothing was substituted for it.")
    return None


def filter_sites(token: str | None, pool: list[dict[str, Any]]) -> list[tuple[int, dict[str, Any]]]:
    """Narrow an ordered candidate pool by a reference token.

    Returns ``(original_index, site)`` pairs exactly as `sites_in_region` does,
    so a site keeps the `site_id` the catalogue and the gate resolve it by. An
    unresolvable anchor, an unknown relation, the wrong number of anchors, or a
    pool with no site satisfying the relation all return **empty** — the caller
    then refuses. Falling back to the unfiltered pool, or reading ``between`` as
    ``near``, is the same silent substitution the removal guard closed.
    """
    if not token or ":" not in token or not pool:
        return []
    if reference_refusal(token):
        return []
    relation, _, rest = token.partition(":")
    anchors: list[GeometryReferent] = []
    for part in _pair_ids(rest):
        geometry = resolve_geometry(part)
        if geometry is None:
            return []
        anchors.append(geometry)

    def centroid(site: dict[str, Any]) -> list[float] | None:
        value = site.get("centroid")
        return [float(value[0]), float(value[1])] if value else None

    if relation == "inside":
        ring = anchors[0].geometry["coordinates"][0]
        kept = [(i, s) for i, s in enumerate(pool)
                if (c := centroid(s)) and _inside(ring, c[0], c[1])]
        return kept

    reference = anchors[0].centroid()
    mid_lat = reference[1]

    if relation == "between":
        a, b = anchors[0].centroid(), anchors[1].centroid()
        span = _metres(a, b, mid_lat)
        if span <= 0:
            return []
        ax, ay = a[0] * 111_320.0 * math.cos(math.radians(mid_lat)), a[1] * 110_574.0
        bx, by = b[0] * 111_320.0 * math.cos(math.radians(mid_lat)), b[1] * 110_574.0
        dx, dy = bx - ax, by - ay
        length2 = dx * dx + dy * dy
        out: list[tuple[float, int, dict[str, Any]]] = []
        for i, site in enumerate(pool):
            c = centroid(site)
            if c is None:
                continue
            px = c[0] * 111_320.0 * math.cos(math.radians(mid_lat)) - ax
            py = c[1] * 110_574.0 - ay
            t = (px * dx + py * dy) / length2
            if not 0.0 < t < 1.0:
                continue
            offset = math.hypot(px - t * dx, py - t * dy)
            if offset > span * BETWEEN_TOLERANCE:
                continue
            out.append((abs(t - 0.5), i, site))
        out.sort(key=lambda row: (row[0], row[1]))
        return [(i, s) for _d, i, s in out]

    if relation == "north_of":
        out_n: list[tuple[float, int, dict[str, Any]]] = []
        for i, site in enumerate(pool):
            c = centroid(site)
            if c is None or c[1] <= reference[1]:
                continue
            distance = _metres(c, reference, mid_lat)
            if distance <= NEAR_RADIUS_M:
                out_n.append((distance, i, site))
        out_n.sort(key=lambda row: (row[0], row[1]))
        return [(i, s) for _d, i, s in out_n]

    out_near: list[tuple[float, int, dict[str, Any]]] = []
    for i, site in enumerate(pool):
        c = centroid(site)
        if c is None:
            continue
        distance = _metres(c, reference, mid_lat)
        if distance <= NEAR_RADIUS_M:
            out_near.append((distance, i, site))
    out_near.sort(key=lambda row: (row[0], row[1]))
    return [(i, s) for _d, i, s in out_near]


def satisfies_reference(token: str | None, site: dict[str, Any]) -> bool:
    """Whether this already-derived site satisfies a resolved reference.

    Both model materialisers use this affirmative check: a selected id is honoured
    only when its site satisfies the relation. A wrong or unknown token returns
    False, so an unrecognised reference never widens to "everything matches".
    """
    if not token or not site or site.get("centroid") is None:
        return False
    kept = filter_sites(token, [site])
    if not kept:
        return False
    centre = site.get("centroid")
    return centre is not None and kept[0][1].get("centroid") == centre


def empty_reference_message(reference: str | None) -> str | None:
    """Why a named geometry produced no site, in the reference's own terms."""
    if not reference:
        return None
    refused = reference_refusal(reference)
    if refused:
        return refused
    return (f"Nothing was placed for {reference}: no candidate site already derived "
            "by the engine satisfies that named geometry. Nothing was invented.")
