"""Page an ArcGIS FeatureServer query until the count matches.

CSDI's drainage services cap each response (``maxRecordCount`` was 2000 on the
stormwater-pipe service, read 2 December 2026) and set
``exceededTransferLimit``. Stopping at the first page returns a short layer
that looks complete. This pager asks for ``returnCountOnly`` first and raises
if the pages do not add up to that count.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from urllib.parse import urlencode

from app.pipeline.sources import SourceError

Transport = Callable[[str], dict[str, Any]]


def query_url(layer_query: str, params: dict[str, Any]) -> str:
    """Build one query URL. ``layer_query`` is the layer's ``/query`` endpoint."""
    joiner = "&" if "?" in layer_query else "?"
    encoded = urlencode({key: value for key, value in params.items() if value is not None})
    return f"{layer_query}{joiner}{encoded}"


def fetch_all_features(
    layer_query: str,
    params: dict[str, Any],
    transport: Transport,
    *,
    page_size: int,
) -> list[dict[str, Any]]:
    """Return every feature for ``params``, or raise if the service truncates.

    ``transport`` takes a URL and returns the parsed JSON. Tests pass a fake.
    A live caller passes a function that performs the HTTP GET. This module
    does not open a connection itself, so a suite cannot accidentally download
    the drainage network.
    """
    if page_size < 1:
        raise SourceError("page_size must be at least 1")

    count_body = transport(query_url(layer_query, {**params, "returnCountOnly": "true", "f": "json"}))
    _raise_if_error(count_body)
    if "count" not in count_body:
        raise SourceError("FeatureServer count response has no count field.")
    expected = int(count_body["count"])
    if expected < 0:
        raise SourceError(f"FeatureServer count is negative: {expected}")
    if expected == 0:
        return []

    features: list[dict[str, Any]] = []
    offset = 0
    while offset < expected:
        page = transport(query_url(layer_query, {
            **params,
            "f": "json",
            "resultOffset": offset,
            "resultRecordCount": page_size,
        }))
        _raise_if_error(page)
        batch = page.get("features")
        if not isinstance(batch, list) or len(batch) == 0:
            raise SourceError(
                f"FeatureServer page at offset {offset} was empty while "
                f"{expected - offset} feature(s) were still outstanding."
            )
        features.extend(batch)
        offset += len(batch)
        # A short page that does not say more records are waiting is the end
        # of the service's list. The count check below refuses it when that
        # list is shorter than returnCountOnly.
        if len(batch) < page_size and not page.get("exceededTransferLimit"):
            break

    if len(features) != expected:
        raise SourceError(
            f"FeatureServer paging stopped at {len(features)} feature(s); "
            f"returnCountOnly reported {expected}. The short list is not used."
        )
    return features


def _raise_if_error(body: dict[str, Any]) -> None:
    if not isinstance(body, dict):
        raise SourceError("FeatureServer response was not a JSON object.")
    error = body.get("error")
    if error:
        message = error.get("message") if isinstance(error, dict) else error
        raise SourceError(f"FeatureServer error: {message}")
