"""Minimal client for ArcGIS feature services, where MITECO publishes water data.

The Ministry for the Ecological Transition (MITECO) serves the weekly
reservoir bulletin and the status of every water body as public ArcGIS
feature layers. Each layer answers queries at ``<layer url>/query``, at most
``maxRecordCount`` features per request, so larger results are paged.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import requests

from etl.config import HTTP_RETRIES, HTTP_TIMEOUT_SECONDS
from etl.utils import get_logger

# MITECO's ArcGIS Online organization.
MITECO_SERVICES_URL = "https://services-eu1.arcgis.com/RvnYk1PBUJ9rrAuT/arcgis/rest/services"
PAGE_SIZE = 1000

logger = get_logger("arcgis")


def layer_url(service: str, layer: int) -> str:
    """URL of one layer of a MITECO feature service."""
    return f"{MITECO_SERVICES_URL}/{service}/FeatureServer/{layer}"


def query(url: str, params: dict[str, Any]) -> dict:
    """Run one query, retrying on network errors and server-side errors.

    ArcGIS reports some failures with HTTP 200 and an ``error`` object, so
    both cases are checked.
    """
    for attempt in range(1, HTTP_RETRIES + 2):
        try:
            response = requests.get(f"{url}/query", params=params, timeout=HTTP_TIMEOUT_SECONDS)
            response.raise_for_status()
            answer = response.json()
            if "error" in answer:
                raise ValueError(f"ArcGIS error: {answer['error']}")
            return answer
        except (requests.RequestException, ValueError) as error:
            if attempt > HTTP_RETRIES:
                raise RuntimeError(f"ArcGIS query failed: {url} {params}") from error
            logger.warning("ArcGIS query failed (%s); retrying", str(error)[:120])
            time.sleep(2**attempt)
    raise AssertionError("unreachable")


def query_all_geojson(url: str, params: dict[str, Any]) -> dict:
    """Every feature matching ``params`` as one GeoJSON FeatureCollection.

    Coordinates are returned in WGS84 (EPSG:4326). Results are paged with
    ``resultOffset`` until the server reports no more features.
    """
    features: list[dict] = []
    offset = 0
    while True:
        page = query(
            url,
            {
                "where": "1=1",
                "outSR": 4326,
                "f": "geojson",
                **params,
                "resultOffset": offset,
                "resultRecordCount": PAGE_SIZE,
            },
        )
        batch = page.get("features", [])
        features.extend(batch)
        more = page.get("exceededTransferLimit") or page.get("properties", {}).get("exceededTransferLimit")
        if not batch or not more:
            break
        offset += len(batch)
    return {"type": "FeatureCollection", "features": features}


def save_json(data: dict | list, path: Path) -> Path:
    """Write ``data`` atomically to the raw zone."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".part")
    temporary.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    temporary.replace(path)
    return path


def load_json(path: Path) -> Any:
    """Read a JSON file saved in the raw zone."""
    return json.loads(path.read_text(encoding="utf-8"))
