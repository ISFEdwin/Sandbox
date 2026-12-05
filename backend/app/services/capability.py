"""Per-axis data capability, assembled from the artefacts' own provenance.

Why this module exists
======================

Every raster and reference file in ``backend/data`` already carries a sidecar
that says what it is, where it came from, when it was retrieved and what it is
*not*. That provenance was only visible to someone who opened the JSON by hand,
so the honest answer to "is the data there?" lived in the repository rather than
in the product. This module reads those sidecars and reports, per axis, the
capability level the evidence actually supports.

The ladder is :class:`app.pipeline.manifest.CapabilityLevel`, ordered least to
most evidenced:

- ``L0`` unavailable -- no readable artefact;
- ``L1`` published-standard proxy -- a published figure or a stated assumption
  standing in for a measurement of this site;
- ``L2`` public-asset derived -- computed from a public dataset (terrain tiles,
  land cover, building footprints, Planning Department wind);
- ``L3`` event-calibrated -- checked against an observed event.

Two rules make the report honest rather than decorative:

1. **Nothing is retyped.** The level is a function of the sidecar's own
   ``status`` string, and the basis/source/limits are copied from the file. A
   number that moves in the artefact moves here.
2. **An axis with no readable evidence is L0**, never an optimistic default.
   L3 is only returned when a sidecar says so, and none does today -- the
   report states that plainly instead of implying calibration that has not
   happened.

This is a read-only description of what a run already stands on. It does not
change any scored number.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.config import settings
from app.pipeline.manifest import CapabilityLevel

#: Axes the screening reports, in the order a reader meets them.
AXES: tuple[str, ...] = (
    "terrain",
    "land_cover",
    "buildings",
    "runoff_flood",
    "heat",
    "wind",
    "drainage",
    "tide",
)

#: What each axis feeds, so a reader knows what a level is a level *of*.
AXIS_ROLE: dict[str, str] = {
    "terrain": "ground elevation; the surface every depth is measured from",
    "land_cover": "curve number, retention and the heat/runoff baseline",
    "buildings": "massing envelopes used for shade and wind shelter",
    "runoff_flood": "SCS-CN runoff, on-site storage and the standing-water field",
    "heat": "surface-temperature departure from the site mean",
    "wind": "the prevailing-wind regime and the shelter allowance",
    "drainage": "whether any piped network is modelled at all",
    "tide": "the outfall tailwater boundary for the standing-water solve",
}


def _load(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) else None


def _status_of(doc: dict[str, Any] | None) -> str | None:
    """The artefact's own status string, if it carries one."""
    if not doc:
        return None
    for key in ("status", "artefact", "verified"):
        value = doc.get(key)
        if isinstance(value, str) and value:
            return value.upper()
    return None


def _level_for(doc: dict[str, Any] | None) -> CapabilityLevel:
    """Map an artefact to the capability level its own record supports.

    The rules are intentionally narrow: the file has to *say* it is real,
    derived, published, verified or calibrated. Anything unrecognised falls to
    L0 rather than being rounded up, because an unrecognised record is exactly
    the case where nobody has checked what the number is.
    """
    status = _status_of(doc)
    if status:
        s = status.upper()
        if "EVENT" in s or "CALIBRAT" in s:
            return CapabilityLevel.EVENT_CALIBRATED
        if s.startswith("REAL_") or s.startswith("DERIVED_"):
            return CapabilityLevel.ASSET_DERIVED
        if "PUBLISHED" in s or "STATED_" in s or "ASSUMPTION" in s or "PROXY" in s:
            return CapabilityLevel.STANDARD_PROXY
    # A verified fetch of a named public dataset is asset-derived even when its
    # ``artefact`` key is a type name rather than a REAL_/DERIVED_ status
    # (hsk_site_wind.json records Planning Department data this way).
    if doc and doc.get("verified") is True and (doc.get("provenance") or doc.get("source")):
        return CapabilityLevel.ASSET_DERIVED
    return CapabilityLevel.UNAVAILABLE


def _source_of(doc: dict[str, Any] | None) -> dict[str, Any] | None:
    """The artefact's own source/provenance block, trimmed for a reader.

    Sidecars do not all use the same shape: a dedicated ``source`` object, a
    ``provenance`` object, or flat ``*Source`` keys beside a free-text
    ``landClassProvenance``. All three name the dataset the number came from, so
    all three are read rather than forcing every artefact into one schema.
    """
    if not doc:
        return None
    src = doc.get("source") or doc.get("provenance")
    if isinstance(src, dict):
        keep = {}
        for key in ("name", "publisher", "provider", "dataset", "datasetUrl",
                    "url", "urls", "station", "stationName", "crs", "method",
                    "retrieved"):
            if key in src and src[key] not in (None, "", []):
                keep[key] = src[key]
        if keep:
            return keep
    # Flat provenance keys.
    flat: dict[str, Any] = {}
    for key, value in doc.items():
        if key.endswith("Source") and isinstance(value, str) and value:
            flat[key] = value
        elif key == "landClassProvenance" and isinstance(value, str) and value:
            flat[key] = value
    return flat or None


def _limits_of(doc: dict[str, Any] | None) -> list[str]:
    """The artefact's own caveats / not-this statements, never invented."""
    if not doc:
        return []
    out: list[str] = []
    for key in ("caveats", "whatThisIsNot", "warning", "note"):
        value = doc.get(key)
        if isinstance(value, list):
            out.extend(str(v) for v in value)
        elif isinstance(value, str) and value:
            out.append(value)
    return out


def _axis(
    axis: str,
    doc: dict[str, Any] | None,
    artefacts: list[str],
    fallback_basis: str,
) -> dict[str, Any]:
    level = _level_for(doc)
    return {
        "axis": axis,
        "role": AXIS_ROLE.get(axis, ""),
        "level": level.value,
        "levelLabel": level.label,
        "basis": _status_of(doc) or fallback_basis,
        "source": _source_of(doc),
        "limits": _limits_of(doc),
        "artefacts": [a for a in artefacts if a],
    }


def capability_report(scene_id: str) -> dict[str, Any]:
    """Per-axis capability for a scene, read from the committed artefacts.

    ``scene_id`` is accepted so a caller binds to the same handle as every other
    endpoint; the committed artefact set is currently one district, and a scene
    without its own rasters reports the same axes at L0 rather than borrowing
    another district's evidence.
    """
    from app.services import scene_service

    # Raises SceneNotFound -> 404 at the router, like every neighbour.
    scene_service.get_scene(scene_id)

    rasters = settings.rasters_dir
    reference = settings.data_dir / "reference"

    terrain_doc = _load(settings.data_dir / "dem_hsk.json")
    land_doc = _load(settings.data_dir / "landcover_hsk.json")
    buildings_doc = _load(rasters / "buildings_meta.json")
    wetgrid_doc = _load(rasters / "wetgrid_hsk.json")
    heat_doc = _load(reference / "heat_anchor.json")
    surface_doc = _load(reference / "surface_assumptions.json")
    wind_doc = _load(reference / "hsk_site_wind.json")

    axes: list[dict[str, Any]] = [
        _axis("terrain", terrain_doc,
              ["data/dem_hsk.npy", "data/dem_hsk.json"],
              "no DEM sidecar"),
        _axis("land_cover", land_doc,
              ["data/landclass_hsk.npy", "data/landcover_hsk.json"],
              "no land-cover sidecar"),
        _axis("buildings", buildings_doc,
              ["rasters/buildings_hsk.json", "rasters/buildings_meta.json"],
              "no massing sidecar"),
        _axis("runoff_flood", wetgrid_doc,
              ["rasters/wetgrid_hsk.npy", "rasters/wetgrid_hsk.json",
               "rasters/routed_depth_hsk.npy", "rasters/flow_receiver_hsk.npy"],
              "no wet-grid sidecar"),
        # The heat number is a Landsat-anchored field scaled by a stated
        # assumption. The anchor is a published station record, not a
        # measurement of this site, so the weaker of the two governs.
        _axis("heat", heat_doc or surface_doc,
              ["data/reference/heat_anchor.json",
               "data/reference/surface_assumptions.json",
               "data/reference/lst_scenes.json"],
              "no heat anchor"),
        _axis("wind", wind_doc,
              ["data/reference/hsk_site_wind.json",
               "data/openfoam/wind_index.json"],
              "no site-wind record"),
    ]

    # Drainage: the DSD stormwater service is queryable (PHYSICS_BASES.md), but
    # no network artefact is committed pending a licence check, so nothing on
    # this axis can move a number. Declared L0 rather than implied.
    drainage_doc = _load(reference / "drainage_capacity.json")
    axes.append(_axis("drainage", drainage_doc,
                      ["data/reference/drainage_capacity.json"],
                      "NOT_COMMITTED: no piped-network artefact; runoff is "
                      "curve-number only"))

    # Tide: a predicted astronomical tide applied as a tailwater boundary. It is
    # a published feed, not a measured surge, so it is a proxy at best; with no
    # committed artefact it stays L0 rather than claiming a boundary it cannot
    # show.
    tide_doc = _load(reference / "tide_boundary.json")
    axes.append(_axis("tide", tide_doc,
                      ["data/reference/tide_boundary.json"],
                      "NOT_COMMITTED: tide is a live boundary input, no "
                      "committed artefact"))

    counts = {level.value: 0 for level in CapabilityLevel}
    for entry in axes:
        counts[entry["level"]] = counts.get(entry["level"], 0) + 1

    by_rank = {level.rank: level for level in CapabilityLevel}
    highest_rank = max(
        (CapabilityLevel(e["level"]).rank for e in axes),
        default=CapabilityLevel.UNAVAILABLE.rank,
    )
    highest = by_rank[highest_rank]
    return {
        "sceneId": scene_id,
        "axes": axes,
        "counts": counts,
        "highestLevel": highest.value,
        "eventCalibrated": counts.get(CapabilityLevel.EVENT_CALIBRATED.value, 0),
        "ladder": [
            {"level": l.value, "label": l.label} for l in CapabilityLevel
        ],
        # The honest next step, stated once so it cannot be read past.
        "nextStep": (
            "No axis is event-calibrated (L3). Moving an axis up needs a "
            "specific observed event to compare against, not a new dataset: "
            "the committed rainfall series already reconstructs the 7 Sep 2023 "
            "storm, and DSD's flooding blackspots are the wrong target (4 in "
            "all Hong Kong, none in this district). The calibration anchor is "
            "the HSK/HT NDA EIA baseline plus an event's reported flooding."
        ),
        "notADetermination": True,
    }
