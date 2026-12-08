"""Tests for the grid ETL, with files in the REE and Overpass formats."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from etl import extract_grid_substations as grid


def _square(lon: float, lat: float, size: float) -> list[list[float]]:
    return [[lon, lat], [lon + size, lat], [lon + size, lat + size], [lon, lat + size], [lon, lat]]


# Two square "municipalities": one around Madrid, one on Tenerife.
FEATURES = [
    {"type": "Feature", "id": "28079", "geometry": {"type": "Polygon", "coordinates": [_square(-4.0, 40.0, 1.0)]}},
    {"type": "Feature", "id": "38038", "geometry": {"type": "Polygon", "coordinates": [_square(-16.8, 28.0, 0.5)]}},
]


def _element(osm_id: int, name: str, voltage: str, lat: float, lon: float, kind: str = "transmission") -> dict:
    tags = {"power": "substation", "voltage": voltage}
    if name:
        tags["name"] = name
    if kind:
        tags["substation"] = kind
    return {"type": "way", "id": osm_id, "center": {"lat": lat, "lon": lon}, "tags": tags}


ELEMENTS = [
    _element(1, "Subestación de Morata", "400000;220000", 40.20, -3.45),
    _element(2, "Subestación eléctrica de Fuencarral", "220000;132000", 40.50, -3.70),
    _element(3, "SET Parque Solar", "220000;30000", 40.30, -3.90, kind="generation"),  # a power plant
    _element(4, "Substación de Arona", "66000", 28.05, -16.70, kind=""),  # island node, REE list
    _element(5, "Subestación de Getafe", "132000;20000", 40.30, -3.70, kind="distribution"),  # not REE, < 220 kV
    _element(6, "Subestação de Fanhões", "400000;220000", 38.88, -9.17),  # Portugal
]


def _write_inputs(tmp_path: Path) -> tuple[Path, Path, Path]:
    nodes_path = tmp_path / "nodes.xlsx"
    pd.DataFrame(
        {
            "Nudo": ["MORATA", "MORATA", "FUENCARRAL", "ARONA", "ABADES"],
            "Tensión (kV)": [400, 220, 220, 66, 400],
            "Umbral WSCR Nodal": [6, 6, 6, 10, 6],
        }
    ).to_excel(nodes_path, index=False, sheet_name="Nudos RdT")
    osm_path = tmp_path / "substations.json"
    osm_path.write_text(json.dumps({"elements": ELEMENTS}), encoding="utf-8")
    geojson_path = tmp_path / "municipalities.geojson"
    geojson_path.write_text(json.dumps({"type": "FeatureCollection", "features": FEATURES}), encoding="utf-8")
    return nodes_path, osm_path, geojson_path


@pytest.mark.parametrize(
    ("name", "tokens"),
    [
        ("Subestación eléctrica de L'Espluga 400 kV", {"ESPLUGA"}),
        ("ALMARAZ E.T.", {"ALMARAZ"}),
        ("Subestació d'Andratx", {"ANDRATX"}),
        ("AENA OESTE", {"AENA", "OESTE"}),
        ("", set()),
    ],
)
def test_name_tokens(name: str, tokens: set[str]) -> None:
    assert grid.name_tokens(name) == tokens


def test_voltage_tags_are_parsed() -> None:
    assert grid._voltages_kv("400000;220000;20000") == [400, 220, 20]
    assert grid._voltages_kv("220000;medium") == [220]


def test_ree_nodes_match_by_name_and_voltage(tmp_path: Path) -> None:
    nodes_path, osm_path, _ = _write_inputs(tmp_path)
    substations = grid.read_osm_substations(osm_path)
    labels, coverage = grid.match_ree_nodes(substations, grid.read_ree_nodes(nodes_path))
    by_name = dict(zip(substations["substation_name"], labels))

    assert by_name["Subestación de Morata"] == "MORATA"
    assert by_name["Substación de Arona"] == "ARONA"
    assert by_name["Subestación de Getafe"] == ""
    assert coverage == pytest.approx(4 / 5)  # every node except ABADES


def test_selection_keeps_spanish_transmission_substations(tmp_path: Path) -> None:
    nodes_path, osm_path, _ = _write_inputs(tmp_path)
    selected, _ = grid.select_transmission(
        grid.read_osm_substations(osm_path), grid.read_ree_nodes(nodes_path), FEATURES
    )
    # Morata and Fuencarral (220/400 kV) and Arona (an REE island node); not
    # the power plant, the 132 kV distribution substation or Portugal.
    assert sorted(selected["substation_name"]) == [
        "Subestación de Morata",
        "Subestación eléctrica de Fuencarral",
        "Substación de Arona",
    ]
    assert dict(zip(selected["substation_name"], selected["municipality_code"]))["Substación de Arona"] == "38038"


def test_grid_access_indicators(tmp_path: Path) -> None:
    nodes_path, osm_path, _ = _write_inputs(tmp_path)
    selected, _ = grid.select_transmission(
        grid.read_osm_substations(osm_path), grid.read_ree_nodes(nodes_path), FEATURES
    )
    municipalities = pd.DataFrame(
        {"municipality_code": ["28079", "38038"], "latitude": [40.4653, 28.08], "longitude": [-3.6965, -16.72]}
    )
    access = grid.grid_access(municipalities, selected).set_index("municipality_code")

    madrid, arona = access.loc["28079"], access.loc["38038"]
    assert madrid["nearest_substation_name"] == "Subestación eléctrica de Fuencarral"
    assert madrid["nearest_substation_km"] == pytest.approx(4.0, abs=0.5)
    assert madrid["nearest_400kv_substation_km"] == pytest.approx(36.2, abs=0.5)  # Morata
    assert madrid["substations_within_25km"] == 1
    assert madrid["max_voltage_within_25km_kv"] == 220
    # Tenerife: a 66 kV node close by, the nearest 400 kV substation on the mainland.
    assert arona["nearest_substation_kv"] == 66
    assert arona["nearest_400kv_substation_km"] > 1000


def test_validation_rejects_a_tiny_network(tmp_path: Path) -> None:
    nodes_path, osm_path, geojson_path = _write_inputs(tmp_path)
    geography = tmp_path / "geography.parquet"
    pd.DataFrame(
        {"municipality_code": ["28079", "38038"], "latitude": [40.4653, 28.08], "longitude": [-3.6965, -16.72]}
    ).to_parquet(geography, index=False)
    with pytest.raises(ValueError, match="transmission substations"):
        grid.transform(nodes_path, osm_path, geojson_path, geography)


def test_overpass_failure_explains_the_manual_route(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(grid.time, "sleep", lambda seconds: None)

    def unavailable(*args, **kwargs):
        raise grid.requests.ConnectionError("down")

    monkeypatch.setattr(grid.requests, "post", unavailable)
    with pytest.raises(RuntimeError, match="overpass-turbo"):
        grid._download_osm(tmp_path / "substations.json")


@pytest.mark.skipif(not grid.OUTPUT_PATH.exists(), reason="run the grid ETL first to test the real data")
def test_real_grid_table() -> None:
    access = pd.read_parquet(grid.OUTPUT_PATH).set_index("municipality_code")
    substations = pd.read_parquet(grid.SUBSTATIONS_OUTPUT_PATH)
    assert len(access) > 8_100
    assert grid.SUBSTATION_COUNT_RANGE[0] <= len(substations) <= grid.SUBSTATION_COUNT_RANGE[1]
    # Madrid is surrounded by the grid; a 400 kV substation is within 40 km.
    assert access.loc["28079", "substations_within_25km"] >= 5
    assert access.loc["28079", "nearest_400kv_substation_km"] < 40
