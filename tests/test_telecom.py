"""Tests for the telecom ETL, with small files in the format of each source."""

from __future__ import annotations

import gzip
import json
from pathlib import Path

import pandas as pd
import pytest

from etl import extract_telecom as telecom

MADRID = ("28079", 40.4653, -3.6965)
BARCELONA = ("08019", 41.3926, 2.1404)
LAS_PALMAS = ("35016", 28.1235, -15.4363)


def _coverage_sheet() -> pd.DataFrame:
    """Coverage rows with the headers of the SETELECO workbook (line breaks included)."""
    columns = {
        "Comunidad Autónoma": ["Madrid, Comunidad de", "Cataluña", "Canarias"],
        "CMUN": ["28079", "08019", "35016"],
        "Municipio": ["Madrid", "Barcelona", "Palmas de Gran Canaria, Las"],
        "Hogares": [1_320_733, 671_074, 150_000],
        "FTTH \r\n(junio 2024)": [0.994, 0.993, 0.95],
        "FTTH \r\n(junio 2025)": [0.9939, 0.9928, 0.97],
        "HFC\r\n(junio 2025)": [0.37, 0.35, 0.0],  # not kept
        "Cob. 100Mbps condiciones máxima demanda\r\n(junio 2025)": [0.9998, 0.9993, 0.98],
        "Cob. 1Gbps descarga condiciones máxima demanda\r\n(junio 2025)": [0.9928, 0.9944, 0.96],
        "4G\r\n(junio 2025)": [0.99999, 1.0000000004, 1.0],
        "5G\r\n(junio 2025)": [0.9999, 1.0000000004, 0.99],
        "5G-Banda 3,5GHz\r\n(junio 2025)": [0.9999, 0.9987, 0.80],
    }
    return pd.DataFrame(columns)


def _write_inputs(tmp_path: Path) -> dict[str, Path]:
    coverage_path = tmp_path / "coverage.xlsx"
    _coverage_sheet().to_excel(coverage_path, sheet_name=telecom.COVERAGE_SHEET, index=False)

    peeringdb = tmp_path / "peeringdb"
    peeringdb.mkdir()
    fac = [
        {"id": 1, "name": "Espanix Datacenter", "net_count": 46, "status": "ok", "latitude": 40.466, "longitude": -3.661},
        {"id": 2, "name": "Equinix MD2 - Madrid", "net_count": 85, "status": "ok", "latitude": 40.537, "longitude": -3.649},
        {"id": 3, "name": "Equinix BA1 - Barcelona", "net_count": 74, "status": "ok", "latitude": 41.352, "longitude": 2.137},
        {"id": 4, "name": "Canarias DC", "net_count": 5, "status": "ok", "latitude": 28.10, "longitude": -15.42},
        {"id": 5, "name": "Without coordinates", "net_count": 3, "status": "ok", "latitude": None, "longitude": None},
    ]
    ix = [
        {"id": 10, "name": "DE-CIX Madrid", "net_count": 189, "status": "ok"},
        {"id": 11, "name": "CATNIX", "net_count": 53, "status": "ok"},
        {"id": 12, "name": "NIXVAL-IX", "net_count": 11, "status": "ok"},
        {"id": 13, "name": "Dormant IX", "net_count": 0, "status": "ok"},
    ]
    ixfac = [
        {"ix_id": 10, "fac_id": 2, "status": "ok"},
        {"ix_id": 11, "fac_id": 3, "status": "ok"},
        {"ix_id": 12, "fac_id": 4, "status": "ok"},  # placed in Gran Canaria for the test
        {"ix_id": 13, "fac_id": 1, "status": "ok"},
    ]
    for kind, data in {"fac": fac, "ix": ix, "ixfac": ixfac}.items():
        (peeringdb / f"{kind}.json").write_text(json.dumps({"data": data}), encoding="utf-8")

    submarine = tmp_path / "submarine"
    submarine.mkdir()
    points = {
        "barcelona-spain": [2.169, 41.386],
        "las-palmas-spain": [-15.44, 28.13],
        "telde-spain": [-15.417, 27.996],
        "valencia-spain": [-0.377, 39.468],
        "marseille-france": [5.37, 43.30],
    }
    (submarine / "landing_points.json").write_text(json.dumps({"features": [
        {"properties": {"id": key, "name": key}, "geometry": {"type": "Point", "coordinates": value}}
        for key, value in points.items()
    ]}), encoding="utf-8")
    details = {
        "barcelona-spain": {"name": "Barcelona, Spain", "cables": [
            {"rfs_year": 2018, "is_planned": False, "landing_points": ["barcelona-spain", "marseille-france"]}]},
        "las-palmas-spain": {"name": "Las Palmas, Spain", "cables": [
            {"rfs_year": 2002, "is_planned": False, "landing_points": ["las-palmas-spain", "lagos-nigeria"]}]},
        # Domestic cable between two islands: not an international landing.
        "telde-spain": {"name": "Telde, Spain", "cables": [
            {"rfs_year": 2002, "is_planned": False, "landing_points": ["telde-spain", "candelaria-spain"]}]},
        # Planned cable: not in service yet.
        "valencia-spain": {"name": "Valencia, Spain", "cables": [
            {"rfs_year": 2030, "is_planned": True, "landing_points": ["valencia-spain", "algiers-algeria"]}]},
    }
    for key, detail in details.items():
        (submarine / f"{key}.json").write_text(json.dumps(detail), encoding="utf-8")

    railways = tmp_path / "ign" / telecom.RAILWAY_NAME
    railways.mkdir(parents=True)
    lines = [
        [[-3.75, 40.40, 600.0], [-3.69, 40.47, 650.0], [-3.60, 40.55, 640.0]],  # through Madrid
        [[2.10, 41.38], [2.20, 41.42]],  # through Barcelona
    ]
    page = {"features": [{"type": "Feature", "properties": {}, "geometry": {"type": "LineString", "coordinates": line}} for line in lines]}
    (railways / "page_000.json.gz").write_bytes(gzip.compress(json.dumps(page).encode("utf-8")))

    geography = tmp_path / "geography.parquet"
    pd.DataFrame(
        [MADRID, BARCELONA, LAS_PALMAS], columns=["municipality_code", "latitude", "longitude"]
    ).to_parquet(geography, index=False)
    return {
        "coverage_path": coverage_path,
        "peeringdb_dir": peeringdb,
        "submarine_dir": submarine,
        "railway_dir": tmp_path / "ign",
        "geography_path": geography,
    }


@pytest.fixture(autouse=True)
def small_sources(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(telecom, "MIN_MUNICIPALITIES", 1)
    monkeypatch.setattr(telecom, "MIN_IXPS", 1)
    monkeypatch.setattr(telecom, "MIN_FACILITIES", 1)
    monkeypatch.setattr(telecom, "MIN_LANDINGS", 1)
    monkeypatch.setattr(telecom, "MIN_RAILWAY_SECTIONS", 1)
    monkeypatch.setattr(telecom, "MIN_MADRID_DATA_CENTERS", 1)


def test_coverage_columns_match_headers_with_line_breaks() -> None:
    mapping = telecom.coverage_columns(list(_coverage_sheet().columns))
    assert mapping["5G-Banda 3,5GHz\r\n(junio 2025)"] == ("coverage_5g_35ghz_pct", 2025)
    assert mapping["5G\r\n(junio 2025)"] == ("coverage_5g_pct", 2025)
    assert mapping["FTTH \r\n(junio 2024)"] == ("ftth_coverage_pct", 2024)
    assert "HFC\r\n(junio 2025)" not in mapping and "CMUN" not in mapping


def test_coverage_is_in_percent_and_clipped() -> None:
    frame = telecom.coverage(_coverage_sheet()).set_index(["municipality_code", "year"])
    assert frame.loc[("28079", 2025), "ftth_coverage_pct"] == pytest.approx(99.39)
    # Shares slightly above 1 in the source become exactly 100 %.
    assert frame.loc[("08019", 2025), "coverage_5g_pct"] == 100.0
    # 2024 only has FTTH in this sample; the other indicators stay empty.
    assert frame.loc[("28079", 2024), "ftth_coverage_pct"] == pytest.approx(99.4)
    assert pd.isna(frame.loc[("28079", 2024), "coverage_5g_pct"])
    assert list(frame.columns) == telecom.COVERAGE_COLUMNS


def test_exchange_points_keep_active_ixps_with_location(tmp_path: Path) -> None:
    peeringdb = _write_inputs(tmp_path)["peeringdb_dir"]
    facilities = telecom.facilities(telecom._peeringdb("fac", peeringdb))
    ixps = telecom.exchange_points(telecom._peeringdb("ix", peeringdb), telecom._peeringdb("ixfac", peeringdb), facilities)
    assert len(facilities) == 4  # the facility without coordinates is dropped
    # The dormant IXP (no networks) is left out; the others take their facility's location.
    assert sorted(ixps["name"]) == ["CATNIX", "DE-CIX Madrid", "NIXVAL-IX"]
    assert ixps.set_index("name").loc["CATNIX", "latitude"] == pytest.approx(41.352)


def test_international_landings_skip_domestic_and_planned_cables(tmp_path: Path) -> None:
    paths = _write_inputs(tmp_path)
    landings = telecom.international_landings(telecom._landing_details(paths["submarine_dir"]))
    assert sorted(landings["name"]) == ["Barcelona", "Las Palmas"]


def test_transform_distances_and_cluster(tmp_path: Path) -> None:
    coverage, result = telecom.transform(**_write_inputs(tmp_path))
    assert set(coverage["year"]) == {2024, 2025}
    result = result.set_index("municipality_code")
    madrid, barcelona, las_palmas = result.loc["28079"], result.loc["08019"], result.loc["35016"]

    assert madrid["nearest_backbone_km"] < 1
    assert madrid["nearest_ixp_name"] == "DE-CIX Madrid" and madrid["nearest_ixp_km"] < 10
    assert madrid["data_centers_50km"] == 2 and madrid["network_presences_50km"] == 46 + 85
    assert barcelona["nearest_major_hub_name"] == "CATNIX"
    assert barcelona["nearest_cable_landing_name"] == "Barcelona" and barcelona["nearest_cable_landing_km"] < 5
    # NIXVAL-IX (11 networks) counts as an IXP but not as a major hub.
    assert las_palmas["nearest_ixp_name"] == "NIXVAL-IX"
    assert las_palmas["nearest_major_hub_km"] > 1_500
    assert las_palmas["nearest_cable_landing_name"] == "Las Palmas"


@pytest.mark.skipif(not telecom.OUTPUT_PATH.exists(), reason="run the telecom ETL first to test the real data")
def test_real_telecom_tables(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.undo()
    frame = pd.read_parquet(telecom.OUTPUT_PATH).set_index("municipality_code")
    assert len(frame) > 8_100
    assert frame.loc["28079", "nearest_major_hub_km"] < 25
    coverage = pd.read_parquet(telecom.COVERAGE_OUTPUT_PATH)
    latest = coverage[coverage["year"] == coverage["year"].max()]
    assert latest["municipality_code"].nunique() > 8_100
    values = latest[telecom.COVERAGE_COLUMNS].to_numpy(dtype=float)
    assert ((values >= 0) & (values <= 100)).all()
