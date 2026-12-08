"""Tests for the GISCO geography ETL."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from etl import extract_gisco_geography as geography


def _topology(path: Path, spanish_square_origin: tuple[float, float] = (-4.0, 40.0)) -> Path:
    """Write a tiny LAU topology: two Spanish municipalities and one French commune."""
    x, y = spanish_square_origin
    topology = {
        "type": "Topology",
        "arcs": [
            [[x, y], [x + 2, y], [x + 2, y + 2], [x, y + 2], [x, y]],
            [[2.0, 41.0], [2.2, 41.0], [2.2, 41.2], [2.0, 41.2], [2.0, 41.0]],
            [[2.4, 41.0], [2.6, 41.0], [2.6, 41.2], [2.4, 41.0]],
            [[5.0, 45.0], [5.1, 45.0], [5.1, 45.1], [5.0, 45.0]],
        ],
        "objects": {
            "LAU_RG_01M_2024_4326": {
                "type": "GeometryCollection",
                "geometries": [
                    {"type": "Polygon", "arcs": [[0]], "id": "ES_28079",
                     "properties": {"CNTR_CODE": "ES", "LAU_NAME": "Madrid", "AREA_KM2": 604.99}},
                    {"type": "MultiPolygon", "arcs": [[[1]], [[2]]], "id": "ES_08019",
                     "properties": {"CNTR_CODE": "ES", "LAU_NAME": "Barcelona", "AREA_KM2": 101.3}},
                    {"type": "Polygon", "arcs": [[3]], "id": "FR_38185",
                     "properties": {"CNTR_CODE": "FR", "LAU_NAME": "Grenoble", "AREA_KM2": 18.1}},
                ],
            }
        },
    }
    path.write_text(json.dumps(topology), encoding="utf-8")
    return path


def test_transform_keeps_spain_and_computes_centroids(tmp_path: Path) -> None:
    frame, geojson = geography.transform(_topology(tmp_path / "lau.json"), check_totals=False)
    frame = frame.set_index("municipality_code")

    assert list(frame.index) == ["08019", "28079"]
    assert frame.loc["28079", "latitude"] == pytest.approx(41.0)
    assert frame.loc["28079", "longitude"] == pytest.approx(-3.0)
    assert frame.loc["28079", "area_km2"] == pytest.approx(604.99)
    assert {feature["id"] for feature in geojson["features"]} == {"28079", "08019"}
    assert all(feature["geometry"]["type"] == "MultiPolygon" for feature in geojson["features"])


def test_transform_filters_to_master_codes(tmp_path: Path) -> None:
    frame, geojson = geography.transform(
        _topology(tmp_path / "lau.json"), municipality_codes={"28079"}, check_totals=False
    )
    assert list(frame["municipality_code"]) == ["28079"]
    assert [feature["id"] for feature in geojson["features"]] == ["28079"]


def test_validation_rejects_centroids_outside_spain(tmp_path: Path) -> None:
    path = _topology(tmp_path / "lau.json", spanish_square_origin=(20.0, 50.0))
    with pytest.raises(ValueError, match="outside Spain"):
        geography.transform(path, check_totals=False)


def test_validation_rejects_low_coverage(tmp_path: Path) -> None:
    codes = {"28079", "08019", "41091", "46250", "29067"}
    with pytest.raises(ValueError, match="have geography"):
        geography.transform(_topology(tmp_path / "lau.json"), municipality_codes=codes, check_totals=False)


@pytest.mark.skipif(
    not geography.OUTPUT_PATH.exists(), reason="run the geography ETL first to test the real data"
)
def test_real_geography_table() -> None:
    """Checks on the real GISCO data, against centroids computed independently."""
    frame = pd.read_parquet(geography.OUTPUT_PATH).set_index("municipality_code")
    assert len(frame) > 8_100
    reference = {
        "28079": (40.4653, -3.6965),  # Madrid
        "08019": (41.4009, 2.1511),  # Barcelona
        "35016": (28.0905, -15.4555),  # Las Palmas de Gran Canaria
        "07040": (39.5559, 2.7155),  # Palma
        "51001": (35.8864, -5.3329),  # Ceuta
    }
    for code, (latitude, longitude) in reference.items():
        assert frame.loc[code, "latitude"] == pytest.approx(latitude, abs=1e-3)
        assert frame.loc[code, "longitude"] == pytest.approx(longitude, abs=1e-3)
    assert frame.loc["28079", "area_km2"] == pytest.approx(605, abs=2)
