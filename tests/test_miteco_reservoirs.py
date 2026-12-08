"""Tests for the reservoir ETL, with files in the MITECO ArcGIS formats."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from etl import extract_miteco_reservoirs as reservoirs

# Two reservoirs near Madrid and one near Seville; nothing near Tenerife.
RESERVOIRS = [
    (1, "El Atazar", "Tajo", 425.0, 40.91, -3.48),
    (2, "Santillana", "Tajo", 91.0, 40.73, -3.85),
    (3, "Torre del Águila", "Guadalquivir", 72.0, 36.98, -5.83),
]


def _write_inputs(tmp_path: Path) -> tuple[Path, Path, Path]:
    features = [
        {
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [lon, lat]},
            "properties": {
                "EMBALSE_ID": rid, "embalse_nombre": name, "ambito_nombre": basin, "Uso": "Consuntivo",
                "agua_total": capacity, "agua_actual": capacity / 2, "fecha": 1796083200000,
            },
        }
        for rid, name, basin, capacity, lat, lon in RESERVOIRS
    ]
    reservoirs_path = tmp_path / "reservoirs.geojson"
    reservoirs_path.write_text(json.dumps({"type": "FeatureCollection", "features": features}), encoding="utf-8")

    history_dir = tmp_path / "history"
    history_dir.mkdir()
    for year in range(reservoirs.HISTORY_FIRST_YEAR, reservoirs.LAST_YEAR + 1):
        # Madrid's reservoirs: 70 % full, except a dry 2023 (20 %).
        # Seville's: 50 %, with an incomplete 2023 (only 10 weekly records).
        madrid_fill = 0.2 if year == 2023 else 0.7
        records = [
            {"EMBALSE_ID": 1, "mean_stored_hm3": 425 * madrid_fill, "capacity_hm3": 425, "weeks": 52},
            {"EMBALSE_ID": 2, "mean_stored_hm3": 91 * madrid_fill, "capacity_hm3": 91, "weeks": 52},
            {"EMBALSE_ID": 3, "mean_stored_hm3": 36.0, "capacity_hm3": 72, "weeks": 10 if year == 2023 else 52},
            {"EMBALSE_ID": 99, "mean_stored_hm3": 5.0, "capacity_hm3": 10, "weeks": 52},  # not in the map
        ]
        (history_dir / f"{year}.json").write_text(json.dumps(records), encoding="utf-8")

    geography = tmp_path / "geography.parquet"
    pd.DataFrame(
        {
            "municipality_code": ["28079", "41091", "38038"],
            "latitude": [40.4653, 37.3828, 28.08],
            "longitude": [-3.6965, -5.9731, -16.72],
        }
    ).to_parquet(geography, index=False)
    return reservoirs_path, history_dir, geography


@pytest.fixture(autouse=True)
def small_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """The fixture has three reservoirs instead of MITECO's ~375."""
    monkeypatch.setattr(reservoirs, "RESERVOIR_COUNT_RANGE", (1, 10))
    monkeypatch.setattr(reservoirs, "TOTAL_CAPACITY_RANGE_HM3", (100, 1000))
    monkeypatch.setattr(reservoirs, "MIN_COVERAGE", 0.5)  # one of the three municipalities is on Tenerife


def test_read_reservoirs(tmp_path: Path) -> None:
    reservoirs_path, _, _ = _write_inputs(tmp_path)
    frame = reservoirs.read_reservoirs(reservoirs_path)
    assert list(frame["reservoir_name"]) == ["El Atazar", "Santillana", "Torre del Águila"]
    assert frame.loc[0, "latitude"] == pytest.approx(40.91)
    assert frame["bulletin_date"].dt.year.unique().tolist() == [2026]


def test_history_drops_incomplete_years(tmp_path: Path) -> None:
    _, history_dir, _ = _write_inputs(tmp_path)
    history = reservoirs.read_history(history_dir)
    assert not ((history["reservoir_id"] == 3) & (history["year"] == 2023)).any()


def test_annual_water_and_droughts(tmp_path: Path) -> None:
    paths = _write_inputs(tmp_path)
    _, water, access = reservoirs.transform(*paths)
    water = water.set_index(["municipality_code", "year"])
    access = access.set_index("municipality_code")

    madrid_2022, madrid_2023 = water.loc[("28079", 2022)], water.loc[("28079", 2023)]
    assert madrid_2022["reservoir_fill_pct"] == pytest.approx(70.0)
    assert madrid_2022["water_availability_hm3"] == pytest.approx(0.7 * 516, abs=0.1)
    assert not madrid_2022["hydrological_drought"]
    assert madrid_2023["reservoir_fill_pct"] == pytest.approx(20.0)
    assert madrid_2023["hydrological_drought"]  # far below Madrid's usual fill
    # Seville's incomplete year has no value; Tenerife has no reservoirs in reach.
    assert np.isnan(water.loc[("41091", 2023), "reservoir_fill_pct"])
    assert pd.isna(water.loc[("38038", 2023), "hydrological_drought"])

    assert access.loc["28079", "reservoirs_within_100km"] == 2
    assert access.loc["28079", "reservoir_capacity_100km_hm3"] == pytest.approx(516)
    assert access.loc["41091", "nearest_reservoir_name"] == "Torre del Águila"
    assert access.loc["38038", "reservoirs_within_100km"] == 0


def test_validation_rejects_a_network_outside_the_expected_size(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(reservoirs, "RESERVOIR_COUNT_RANGE", (300, 450))
    with pytest.raises(ValueError, match="reservoirs, expected"):
        reservoirs.transform(*_write_inputs(tmp_path))


@pytest.mark.skipif(not reservoirs.OUTPUT_PATH.exists(), reason="run the reservoir ETL first to test the real data")
def test_real_reservoir_tables(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.undo()
    water = pd.read_parquet(reservoirs.OUTPUT_PATH)
    access = pd.read_parquet(reservoirs.ACCESS_OUTPUT_PATH).set_index("municipality_code")
    assert sorted(water["year"].unique()) == list(range(2016, 2026))
    # Madrid has large reservoirs within 100 km; the Canary Islands have none in the bulletin.
    assert access.loc["28079", "reservoir_capacity_100km_hm3"] > 500
    assert access.loc["35016", "reservoirs_within_100km"] == 0
