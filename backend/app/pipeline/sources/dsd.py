"""Read DSD stormwater-pipe attributes inside an extent.

The service URL and the field list were read from the public FeatureServer on
2 December 2026. The data.gov.hk package
``hk-dsd-dsd_psi_1-drainage-record`` reports ``isopen: false`` and no
``licence_id``. This module therefore keeps attributes in memory and does not
write pipe geometry. A derived capacity grid is a later increment, after the
terms are confirmed.

The query is attributes only (``returnGeometry=false``). Length is the
service field ``GEOMETRY__Length``. The layer's spatial reference is
EPSG:3857, so that field is metres. It is not recomputed from coordinates,
because the coordinates are not requested.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from app.pipeline.hydraulics import full_flow_discharge
from app.pipeline.manifest import SourceRef
from app.pipeline.sources import SourceError
from app.pipeline.sources.featureserver import Transport, fetch_all_features

STORMWATER_PIPE_QUERY = (
    "https://services3.arcgis.com/6j1KwZfY2fZrfNMR/ArcGIS/rest/services/"
    "Pipe_(Stormwater)_in_Hong_Kong/FeatureServer/0/query"
)
DATASET_ID = "hk-dsd-dsd_psi_1-drainage-record"
CATALOGUE_URL = (
    "https://data.gov.hk/en-data/dataset/hk-dsd-dsd_psi_1-drainage-record"
)
# Recorded from the catalogue read on 2 Dec 2026. Not an open-data licence.
LICENCE_NOTE = (
    "data.gov.hk reports isopen=false and no licence_id for "
    "hk-dsd-dsd_psi_1-drainage-record. Attributes are read for a screening "
    "check and are not written as a geometry dump."
)

PIPE_FIELDS = (
    "FEAT_NUM,FR_PNT,TO_PNT,WIDTH,HEIGHT,SHAPE_DESCRIPTION,"
    "US_IL,DS_IL,GEOMETRY__Length"
)
# The service reported maxRecordCount 2000. Page under that cap.
PAGE_SIZE = 1000


@dataclass
class ConduitRecord:
    """One stormwater pipe, as attributes. No coordinates."""

    feat_num: str
    shape: str | None
    width_mm: float | None
    height_mm: float | None
    length_m: float | None
    upstream_invert_mpd: float | None
    downstream_invert_mpd: float | None
    upstream_feat: str | None
    downstream_feat: str | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "featNum": self.feat_num,
            "shape": self.shape,
            "widthMm": self.width_mm,
            "heightMm": self.height_mm,
            "lengthM": self.length_m,
            "upstreamInvertMpd": self.upstream_invert_mpd,
            "downstreamInvertMpd": self.downstream_invert_mpd,
            "upstreamFeat": self.upstream_feat,
            "downstreamFeat": self.downstream_feat,
            "geometryStored": False,
        }


@dataclass
class StormwaterRead:
    """A paged attribute read plus the screening discharges, where n was supplied."""

    records: list[ConduitRecord]
    discharges: list[dict[str, Any]]
    source: SourceRef
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        computed = [row for row in self.discharges if row.get("status") == "computed"]
        return {
            "dataset": DATASET_ID,
            "pipeCount": len(self.records),
            "computedCount": len(computed),
            "refusedCount": len(self.discharges) - len(computed),
            "geometryStored": False,
            "label": "DSD_STORMWATER_ATTRIBUTES_NOT_A_NETWORK_MODEL",
            "source": self.source.to_dict(),
            "notes": list(self.notes),
            "records": [record.to_dict() for record in self.records],
            "discharges": self.discharges,
        }


def read_stormwater_pipes(
    bounds: tuple[float, float, float, float],
    transport: Transport,
    *,
    retrieved: str,
    manning_n: float | None = None,
) -> StormwaterRead:
    """Page the stormwater-pipe layer for ``bounds`` = (west, south, east, north).

    ``manning_n`` defaults to None. With no roughness, every discharge is a
    refusal. That is deliberate: the layer has no material, and a typical n
    would become a capacity the record does not hold.
    """
    west, south, east, north = (float(v) for v in bounds)
    if west >= east or south >= north:
        raise SourceError("bounds must be (west, south, east, north) with a positive extent")

    geometry = {
        "xmin": west,
        "ymin": south,
        "xmax": east,
        "ymax": north,
        "spatialReference": {"wkid": 4326},
    }
    params: dict[str, Any] = {
        "where": "1=1",
        "geometry": json.dumps(geometry, separators=(",", ":")),
        "geometryType": "esriGeometryEnvelope",
        "inSR": "4326",
        "spatialRel": "esriSpatialRelIntersects",
        "returnGeometry": "false",
        "outFields": PIPE_FIELDS,
    }
    features = fetch_all_features(
        STORMWATER_PIPE_QUERY, params, transport, page_size=PAGE_SIZE,
    )
    records = [record_from_attributes(feature.get("attributes") or {}) for feature in features]
    discharges = [
        {
            "featNum": record.feat_num,
            **full_flow_discharge(
                shape=record.shape,
                width_mm=record.width_mm,
                height_mm=record.height_mm,
                length_m=record.length_m,
                upstream_invert_mpd=record.upstream_invert_mpd,
                downstream_invert_mpd=record.downstream_invert_mpd,
                manning_n=manning_n,
            ),
        }
        for record in records
    ]
    notes = [
        "Attributes only. Pipe geometry is not stored.",
        "GEOMETRY__Length is taken as metres because the layer spatial reference is EPSG:3857.",
        "The hourly storm still uses the 134 mm/h published standard until a capacity grid is sealed.",
    ]
    if manning_n is None:
        notes.append(
            "No Manning n was supplied, so no discharge is computed. "
            "The layer does not carry a material from which n could be read."
        )
    return StormwaterRead(
        records=records,
        discharges=discharges,
        source=SourceRef(
            provider="dsd",
            dataset=DATASET_ID,
            url=STORMWATER_PIPE_QUERY,
            retrieved=retrieved,
            licence=LICENCE_NOTE,
        ),
        notes=notes,
    )


def record_from_attributes(attributes: dict[str, Any]) -> ConduitRecord:
    feat = attributes.get("FEAT_NUM")
    if not isinstance(feat, str) or not feat.strip():
        raise SourceError("A stormwater pipe feature has no FEAT_NUM.")
    return ConduitRecord(
        feat_num=feat.strip(),
        shape=_text(attributes.get("SHAPE_DESCRIPTION")),
        width_mm=_optional_float(attributes.get("WIDTH")),
        height_mm=_optional_float(attributes.get("HEIGHT")),
        length_m=_optional_float(attributes.get("GEOMETRY__Length")),
        upstream_invert_mpd=_optional_float(attributes.get("US_IL")),
        downstream_invert_mpd=_optional_float(attributes.get("DS_IL")),
        upstream_feat=_text(attributes.get("FR_PNT")),
        downstream_feat=_text(attributes.get("TO_PNT")),
    )


def _text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _optional_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    return float(value)
