"""Stormwater attribute reads and the full-flow check.

The hourly storm is not under test here. These checks lock the refusal rules:
a short FeatureServer page is not a layer, a missing roughness is not a
typical n, and an Observatory row without a number is not zero.
"""

from __future__ import annotations

import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.pipeline.hydraulics import full_flow_discharge  # noqa: E402
from app.pipeline.sources import SourceError  # noqa: E402
from app.pipeline.sources.dsd import read_stormwater_pipes  # noqa: E402
from app.pipeline.sources.featureserver import fetch_all_features  # noqa: E402
from app.pipeline.sources.hko import parse_hourly_rainfall  # noqa: E402
from app.services.sandbox_model import DRAINAGE_STANDARD_MM_H  # noqa: E402

HSK = (113.9922, 22.431, 113.9994, 22.4363)


def test_the_published_drainage_standard_is_unchanged() -> None:
    assert DRAINAGE_STANDARD_MM_H == 134.0


def test_circular_full_flow_matches_manning() -> None:
    # 600 mm circular, n = 0.013, drop 0.49 m over 12.55 m.
    # Q = 1.213257 m3/s by direct evaluation of Manning's equation.
    result = full_flow_discharge(
        shape="Circular",
        width_mm=600,
        height_mm=None,
        length_m=12.55,
        upstream_invert_mpd=8.21,
        downstream_invert_mpd=7.72,
        manning_n=0.013,
    )
    assert result["status"] == "computed"
    assert result["dischargeM3s"] == pytest.approx(1.2132567409530768)
    assert result["notANetworkModel"] is True
    assert result["shape"] == "circular"


def test_rectangular_full_flow_matches_manning() -> None:
    result = full_flow_discharge(
        shape="Box culvert",
        width_mm=1000,
        height_mm=800,
        length_m=20,
        upstream_invert_mpd=5.1,
        downstream_invert_mpd=5.0,
        manning_n=0.015,
    )
    assert result["status"] == "computed"
    assert result["dischargeM3s"] == pytest.approx(1.3835941621795746)
    assert result["shape"] == "rectangular"


def test_a_missing_roughness_is_not_filled_in() -> None:
    result = full_flow_discharge(
        shape="Circular",
        width_mm=375,
        height_mm=None,
        length_m=1.75,
        upstream_invert_mpd=8.17,
        downstream_invert_mpd=8.08,
        manning_n=None,
    )
    assert result["status"] == "refused"
    assert result["dischargeM3s"] is None


def test_an_adverse_invert_is_refused() -> None:
    result = full_flow_discharge(
        shape="Circular",
        width_mm=1200,
        height_mm=None,
        length_m=2.76,
        upstream_invert_mpd=2.64,
        downstream_invert_mpd=8.37,
        manning_n=0.013,
    )
    assert result["status"] == "refused"
    assert "positive slope" in result["reason"]


def test_an_unknown_shape_is_refused() -> None:
    result = full_flow_discharge(
        shape="Trapezoidal",
        width_mm=500,
        height_mm=500,
        length_m=10,
        upstream_invert_mpd=3,
        downstream_invert_mpd=2,
        manning_n=0.013,
    )
    assert result["status"] == "refused"
    assert result["dischargeM3s"] is None


def test_paging_continues_until_the_count_matches() -> None:
    seen: list[str] = []

    def transport(url: str) -> dict:
        seen.append(url)
        query = parse_qs(urlparse(url).query)
        if query.get("returnCountOnly") == ["true"]:
            return {"count": 3}
        offset = int(query["resultOffset"][0])
        if offset == 0:
            return {
                "exceededTransferLimit": True,
                "features": [{"attributes": {"FEAT_NUM": "A"}}, {"attributes": {"FEAT_NUM": "B"}}],
            }
        return {
            "exceededTransferLimit": False,
            "features": [{"attributes": {"FEAT_NUM": "C"}}],
        }

    features = fetch_all_features("https://example.test/query", {"where": "1=1"}, transport, page_size=2)
    assert [row["attributes"]["FEAT_NUM"] for row in features] == ["A", "B", "C"]
    assert len(seen) == 3


def test_a_short_page_is_an_error_not_a_layer() -> None:
    def transport(url: str) -> dict:
        query = parse_qs(urlparse(url).query)
        if query.get("returnCountOnly") == ["true"]:
            return {"count": 3}
        return {"exceededTransferLimit": False, "features": [{"attributes": {"FEAT_NUM": "ONLY"}}]}

    with pytest.raises(SourceError, match="returnCountOnly reported 3"):
        fetch_all_features("https://example.test/query", {"where": "1=1"}, transport, page_size=2)


def test_a_pipe_read_without_roughness_computes_nothing() -> None:
    def transport(url: str) -> dict:
        query = parse_qs(urlparse(url).query)
        assert query["returnGeometry"] == ["false"]
        if query.get("returnCountOnly") == ["true"]:
            return {"count": 1}
        return {
            "exceededTransferLimit": False,
            "features": [{
                "attributes": {
                    "FEAT_NUM": "SWD-TEST",
                    "SHAPE_DESCRIPTION": "Circular",
                    "WIDTH": 600,
                    "HEIGHT": None,
                    "US_IL": 8.21,
                    "DS_IL": 7.72,
                    "GEOMETRY__Length": 12.55,
                    "FR_PNT": "MH1",
                    "TO_PNT": "MH2",
                },
            }],
        }

    read = read_stormwater_pipes(HSK, transport, retrieved="2026-12-02", manning_n=None)
    body = read.to_dict()
    assert body["pipeCount"] == 1
    assert body["computedCount"] == 0
    assert body["refusedCount"] == 1
    assert body["geometryStored"] is False
    assert body["records"][0]["featNum"] == "SWD-TEST"
    assert "coordinates" not in body["records"][0]


def test_hourly_rainfall_keeps_a_real_zero_and_refuses_a_blank() -> None:
    payload = {
        "obsTime": "2026-12-02T15:15:00+08:00",
        "hourlyRainfall": [
            {"automaticWeatherStation": "Lau Fau Shan", "automaticWeatherStationID": "RF001",
             "value": "0", "unit": "mm"},
            {"automaticWeatherStation": "Wetland Park", "automaticWeatherStationID": "RF002",
             "value": None, "unit": "mm"},
        ],
    }
    zero = parse_hourly_rainfall(payload, "Lau Fau Shan")
    assert zero["usableAsIntensity"] is True
    assert zero["rainfallMmHr"] == 0.0
    blank = parse_hourly_rainfall(payload, "Wetland Park")
    assert blank["usableAsIntensity"] is False
    assert blank["rainfallMmHr"] is None
    missing = parse_hourly_rainfall(payload, "Hong Kong Observatory")
    assert missing["usableAsIntensity"] is False
    assert missing["rainfallMmHr"] is None
