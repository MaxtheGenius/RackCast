"""Tests for the IGN transport ETL, with pages in the IDEE OGC API format."""

from __future__ import annotations

import gzip
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from etl import extract_ign_transport as transport


def _write_page(raw_dir: Path, name: str, features: list[dict]) -> None:
    path = raw_dir / name / "page_000.json.gz"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(gzip.compress(json.dumps({"type": "FeatureCollection", "features": features}).encode("utf-8")))


def _point(lon: float, lat: float, **properties) -> dict:
    return {"type": "Feature", "geometry": {"type": "Point", "coordinates": [lon, lat]}, "properties": properties}


def _write_inputs(tmp_path: Path) -> tuple[Path, Path]:
    raw_dir = tmp_path / "ign"
    # A motorway through Madrid (with Z values, as the IGN serves them) and a dual carriageway near Seville.
    _write_page(raw_dir, "motorway", [
        {"type": "Feature", "properties": {}, "geometry": {"type": "LineString",
         "coordinates": [[-3.80, 40.40, 650.0], [-3.70, 40.46, 660.0], [-3.60, 40.50, 640.0]]}},
    ])
    _write_page(raw_dir, "dual_carriageway", [
        {"type": "Feature", "properties": {}, "geometry": {"type": "MultiLineString",
         "coordinates": [[[-6.00, 37.30, 10.0], [-5.90, 37.40, 12.0]]]}},
    ])
    _write_page(raw_dir, "aerodromes", [
        _point(-3.5676, 40.4719, cod_iata="MAD", nombre="Aeropuerto Adolfo Suárez Madrid-Barajas",
               aerodrometype="http://inspire.ec.europa.eu/codelist/AerodromeTypeValue/aerodromeOnly"),
        _point(-5.8931, 37.4180, cod_iata="SVQ", nombre="Aeropuerto de Sevilla",
               aerodrometype="http://inspire.ec.europa.eu/codelist/AerodromeTypeValue/aerodromeOnly"),
        _point(-5.40, 36.13, cod_iata="AEI", nombre="Helipuerto de Algeciras",
               aerodrometype="http://inspire.ec.europa.eu/codelist/AerodromeTypeValue/heliportOnly"),
        _point(-4.00, 40.00, cod_iata=None, nombre="Aeródromo privado",
               aerodrometype="http://inspire.ec.europa.eu/codelist/AerodromeTypeValue/aerodromeOnly"),
    ])
    _write_page(raw_dir, "ports", [
        _point(-6.0, 37.37, nombre="Puerto de Sevilla y su ría"),
        _point(-0.32, 39.44, nombre="Puerto de Valencia"),
        _point(-6.10, 37.20, nombre="Puerto deportivo de Gelves"),  # not of general interest
    ])
    geography = tmp_path / "geography.parquet"
    pd.DataFrame(
        {"municipality_code": ["28079", "41091"], "latitude": [40.4653, 37.3828], "longitude": [-3.6965, -5.9731]}
    ).to_parquet(geography, index=False)
    return raw_dir, geography


@pytest.fixture(autouse=True)
def small_networks(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(transport, "MIN_ROAD_SECTIONS", 1)
    monkeypatch.setattr(transport, "AIRPORT_COUNT_RANGE", (1, 10))
    monkeypatch.setattr(transport, "MIN_PORTS_FOUND", 1)


def test_road_points_thin_out_vertices_and_drop_heights() -> None:
    line = {"geometry": {"type": "LineString", "coordinates": [[0.0, 40.0, 1.0], [0.001, 40.0, 1.0], [0.01, 40.0, 1.0], [0.011, 40.0, 1.0]]}}
    points = transport.road_points([line])
    # The first vertex, the one 0.01° away and the last one are kept, as (lat, lon).
    np.testing.assert_allclose(points, [[40.0, 0.0], [40.0, 0.01], [40.0, 0.011]])


def test_airports_keep_commercial_aerodromes_only(tmp_path: Path) -> None:
    raw_dir, _ = _write_inputs(tmp_path)
    frame = transport.airports(transport.read_features("aerodromes", raw_dir))
    assert sorted(frame["iata"]) == ["MAD", "SVQ"]


def test_ports_keep_general_interest_ports(tmp_path: Path) -> None:
    raw_dir, _ = _write_inputs(tmp_path)
    frame, missing = transport.ports(transport.read_features("ports", raw_dir))
    assert sorted(frame["name"]) == ["Puerto de Sevilla y su ría", "Puerto de Valencia"]
    assert "Puerto de Barcelona" in missing


def test_logistics_index_bounds() -> None:
    index = transport.logistics_index(np.array([0.0, 500.0]), np.array([0.0, 500.0]), np.array([0.0, 2000.0]))
    assert index[0] == pytest.approx(100.0)
    assert index[1] == pytest.approx(0.0, abs=0.1)


def test_transform_distances(tmp_path: Path) -> None:
    result = transport.transform(*_write_inputs(tmp_path)).set_index("municipality_code")
    madrid, seville = result.loc["28079"], result.loc["41091"]

    assert madrid["nearest_highway_km"] < 1.5
    assert madrid["nearest_airport_name"] == "Aeropuerto Adolfo Suárez Madrid-Barajas"
    assert madrid["nearest_airport_km"] == pytest.approx(11.4, abs=0.5)
    assert madrid["nearest_port_name"] == "Puerto de Valencia"
    assert seville["nearest_port_name"] == "Puerto de Sevilla y su ría"
    assert seville["nearest_port_km"] < 5
    # Seville is next to a port and an airport, so its index beats Madrid's.
    assert seville["logistics_access_index"] > madrid["logistics_access_index"]


@pytest.mark.skipif(not transport.OUTPUT_PATH.exists(), reason="run the transport ETL first to test the real data")
def test_real_transport_table(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.undo()
    frame = pd.read_parquet(transport.OUTPUT_PATH).set_index("municipality_code")
    assert len(frame) > 8_100
    barcelona = frame.loc["08019"]
    assert barcelona["nearest_port_km"] < 5 and barcelona["nearest_airport_km"] < 15
    assert frame["logistics_access_index"].between(0, 100).all()
