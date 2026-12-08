"""Tests for the water status ETL, with layers in the MITECO GeoJSON format."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from etl import extract_miteco_water_status as status_etl


def _square(lon: float, lat: float, size: float) -> list[list[float]]:
    return [[lon, lat], [lon + size, lat], [lon + size, lat + size], [lon, lat + size], [lon, lat]]


def _collection(features: list[dict]) -> dict:
    return {"type": "FeatureCollection", "features": features}


def _write_inputs(tmp_path: Path) -> tuple[Path, Path, Path, Path]:
    # Two overlapping aquifers under Madrid (one overexploited) and a good one under Tenerife.
    groundwater = _collection(
        [
            {"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [_square(-4.0, 40.0, 1.0)]},
             "properties": {"CodMasa": "ES030MSBT030.011", "EstGlobal": "Malo", "EstCuDesc": "Malo",
                            "CodDemarc": "ES030", "NomDemarc": "TAJO"}},
            {"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [_square(-3.8, 40.3, 0.5)]},
             "properties": {"CodMasa": "ES030MSBT030.010", "EstGlobal": "Bueno", "EstCuDesc": "Bueno",
                            "CodDemarc": "ES030", "NomDemarc": "TAJO"}},
            {"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [_square(-16.8, 28.0, 0.3)]},
             "properties": {"CodMasa": "ES124MSBT1", "EstGlobal": "Bueno", "EstCuDesc": "Bueno",
                            "CodDemarc": "ES124", "NomDemarc": "TENERIFE"}},
        ]
    )
    # Three rivers near Madrid (two good, one poor, one unassessed far away).
    rivers = _collection(
        [
            {"type": "Feature", "geometry": {"type": "LineString", "coordinates": [[-3.80, 40.40], [-3.70, 40.45], [-3.60, 40.50]]},
             "properties": {"CodMasa": "R1", "EstGlobal": "Bueno o mejor", "CodDemarc": "ES030", "NomDemarc": "TAJO"}},
            {"type": "Feature", "geometry": {"type": "MultiLineString", "coordinates": [[[-3.70, 40.30], [-3.69, 40.35]], [[-3.65, 40.40], [-3.66, 40.41], [-3.67, 40.42]]]},
             "properties": {"CodMasa": "R2", "EstGlobal": "Bueno o mejor", "CodDemarc": "ES030", "NomDemarc": "TAJO"}},
            {"type": "Feature", "geometry": {"type": "LineString", "coordinates": [[-3.75, 40.55], [-3.74, 40.56], [-3.73, 40.57]]},
             "properties": {"CodMasa": "R3", "EstGlobal": "Peor que bueno", "CodDemarc": "ES030", "NomDemarc": "TAJO"}},
            {"type": "Feature", "geometry": {"type": "LineString", "coordinates": [[-3.69, 40.46], [-3.68, 40.47], [-3.67, 40.48]]},
             "properties": {"CodMasa": "R4", "EstGlobal": "Sin datos", "CodDemarc": "ES030", "NomDemarc": "TAJO"}},
        ]
    )
    lakes = _collection(
        [
            {"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [_square(-3.9, 40.6, 0.02)]},
             "properties": {"CodMasa": "L1", "EstGlobal": "Peor que bueno", "CodDemarc": "ES030", "NomDemarc": "TAJO"}},
        ]
    )
    paths = []
    for name, collection in [("groundwater", groundwater), ("rivers", rivers), ("lakes", lakes)]:
        path = tmp_path / f"{name}.geojson"
        path.write_text(json.dumps(collection), encoding="utf-8")
        paths.append(path)
    geography = tmp_path / "geography.parquet"
    pd.DataFrame(
        {"municipality_code": ["28079", "38038"], "latitude": [40.4653, 28.08], "longitude": [-3.6965, -16.72]}
    ).to_parquet(geography, index=False)
    return (*paths, geography)


@pytest.fixture(autouse=True)
def small_layers(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(status_etl, "COUNT_RANGES", {"groundwater": (1, 10), "rivers": (1, 10), "lakes": (1, 10)})
    monkeypatch.setattr(status_etl, "validate", lambda *args: None)


def test_representative_points() -> None:
    line = {"type": "LineString", "coordinates": [[0, 0], [1, 1], [2, 2]]}
    assert status_etl.representative_point(line) == (1.0, 1.0)
    square = {"type": "Polygon", "coordinates": [_square(0.0, 0.0, 2.0)]}
    assert status_etl.representative_point(square) == pytest.approx((1.0, 1.0))
    assert status_etl.representative_point(None) is None


def test_water_status_per_municipality(tmp_path: Path) -> None:
    status = status_etl.transform(*_write_inputs(tmp_path)).set_index("municipality_code")
    madrid, tenerife = status.loc["28079"], status.loc["38038"]

    # Madrid lies over both aquifers: one is overexploited, so not all are good.
    assert madrid["groundwater_bodies"] == 2
    assert madrid["aquifer_overexploited"]
    assert not madrid["groundwater_good_status"]
    # Rivers and lakes within 25 km: R1, R2 good; R3 and L1 poor; R4 unassessed.
    assert madrid["surface_water_bodies_25km"] == 4
    assert madrid["surface_water_good_pct"] == pytest.approx(50.0)
    assert madrid["river_basin_district"] == "TAJO"

    # Tenerife: one good aquifer and no rivers; its district comes from the aquifer.
    assert not tenerife["aquifer_overexploited"]
    assert tenerife["groundwater_good_status"]
    assert pd.isna(tenerife["surface_water_good_pct"])
    assert tenerife["river_basin_district"] == "TENERIFE"


@pytest.mark.skipif(not status_etl.OUTPUT_PATH.exists(), reason="run the water status ETL first to test the real data")
def test_real_water_status_table(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.undo()
    status = pd.read_parquet(status_etl.OUTPUT_PATH).set_index("municipality_code")
    assert len(status) > 8_100
    assert status.loc["28079", "river_basin_district"].upper().startswith("TAJO")
    assert status.loc["41091", "river_basin_district"].upper().startswith("GUADALQUIVIR")
