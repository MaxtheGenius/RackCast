"""Tests for the natural hazards ETL, with records in the format of each source."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from etl import extract_natural_hazards as hazards

MUNICIPALITIES = pd.DataFrame(
    {
        "municipality_code": ["46250", "18087", "28079", "08019", "35016"],
        "latitude": [39.4699, 37.1773, 40.4168, 41.3926, 28.1235],
        "longitude": [-0.3763, -3.5986, -3.7038, 2.1404, -15.4363],
    }
)
DISTRICTS = {
    "46250": "JÚCAR",
    "18087": "GUADALQUIVIR",
    "28079": "TAJO",
    "08019": "DISTRITO DE CUENCA FLUVIAL DE CA",  # not in the flood layers
    "35016": "GRAN CANARIA",
}


def _record(code: str, arpsi: str, district: str, inhabitants: int, affected: int, area: float) -> dict:
    return {"type": "Feature", "geometry": None, "properties": {
        "ID_MUNICIP": code, "COD_ARPSI": arpsi, "DEMARCACIO": district,
        "N_HAB_MUNI": inhabitants, "NUM_AFE_MU": affected, "SUPERFICIE": area}}


def _write_inputs(tmp_path: Path) -> dict[str, Path]:
    flood_dir = tmp_path / "flood"
    flood_dir.mkdir()
    t100 = [
        _record("46250", "ES080_0014", "Júcar", 791_413, 7_135, 1.5),
        _record("46250", "ES080_0022", "Júcar", 791_413, 7_135, 0.5),
        _record("35016", "ES120_0001", "Gran Canaria", 380_000, 300, 0.2),
        _record("01001", "ES017_0001", "Cantábrico Oriental", 3_000, 10, 0.1),  # municipality not in the sample
    ]
    t500 = [
        _record("46250", "ES080_0014", "Júcar", 791_413, 20_000, 3.0),
        _record("35016", "ES120_0001", "Gran Canaria", 380_000, 900, 0.4),
        _record("18087", "ES050_0100", "Guadalquivir", 230_000, 50, 0.1),
        _record("28079", "ES030_0001", "Tajo", 3_400_000, 100, 0.3),
    ]
    for name, records in {"t100": t100, "t500": t500}.items():
        (flood_dir / f"population_{name}.geojson").write_text(
            json.dumps({"type": "FeatureCollection", "features": records}), encoding="utf-8"
        )

    # A 0.1° hazard grid around the mainland sample municipalities, high near Granada.
    points = []
    for latitude in np.arange(35.8, 42.01, 0.1):
        for longitude in np.arange(-4.0, 2.51, 0.1):
            value = 0.18 if abs(latitude - 37.2) < 0.4 and abs(longitude + 3.6) < 0.4 else 0.02
            points.append({"lon": round(longitude, 4), "lat": round(latitude, 4), "value": value})
    hazard_path = tmp_path / "hazard.json"
    hazard_path.write_text(json.dumps({"points": points}), encoding="utf-8")

    geography = tmp_path / "geography.parquet"
    MUNICIPALITIES.to_parquet(geography, index=False)
    water_status = tmp_path / "water_status.parquet"
    pd.DataFrame({"municipality_code": list(DISTRICTS), "river_basin_district": list(DISTRICTS.values())}).to_parquet(
        water_status, index=False
    )
    return {"raw_flood_dir": flood_dir, "hazard_path": hazard_path, "geography_path": geography, "water_status_path": water_status}


@pytest.fixture(autouse=True)
def small_sources(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(hazards, "MIN_FLOOD_RECORDS", 1)
    monkeypatch.setattr(hazards, "MIN_FLOOD_MUNICIPALITIES", 1)
    monkeypatch.setattr(hazards, "MIN_SEISMIC_MUNICIPALITIES", 1)


def test_district_key_matches_both_spellings() -> None:
    assert hazards.district_key("Galicia Costa") == hazards.district_key("GALICIA-COSTA")
    assert hazards.district_key("Júcar") == hazards.district_key("JÚCAR") == "JUCAR"


def test_seismic_band_follows_ncse_limits() -> None:
    bands = hazards.seismic_band(pd.Series([0.01, 0.04, 0.10, 0.25, np.nan]))
    assert list(bands[:4]) == ["low", "moderate", "high", "very high"]
    assert pd.isna(bands[4])


def test_transform_flood_and_seismic(tmp_path: Path) -> None:
    result = hazards.transform(**_write_inputs(tmp_path)).set_index("municipality_code")
    valencia, granada, madrid, barcelona, las_palmas = (result.loc[code] for code in DISTRICTS)

    # Valencia: the municipal total, not the sum of its records, and both ARPSI counted.
    assert valencia["flood_population_t100"] == 7_135
    assert valencia["flood_population_t100_pct"] == pytest.approx(0.9, abs=0.01)
    assert valencia["flood_risk_area_t100_km2"] == pytest.approx(2.0)
    assert valencia["flood_risk_areas"] == 2
    assert valencia["flood_population_t500"] == 20_000
    # Covered district without 100-year records: zero, not empty.
    assert granada["flood_population_t100"] == 0 and granada["flood_population_t500"] == 50
    # District outside the flood layers: empty.
    assert pd.isna(barcelona["flood_population_t100"]) and pd.isna(barcelona["flood_risk_areas"])

    assert granada["seismic_pga_475_g"] == pytest.approx(0.18, abs=0.01)
    assert granada["seismic_hazard_band"] == "very high"
    assert madrid["seismic_hazard_band"] == "low"
    # The Canary Islands are outside the hazard model.
    assert pd.isna(las_palmas["seismic_pga_475_g"]) and pd.isna(las_palmas["seismic_hazard_band"])
    assert las_palmas["flood_population_t100"] == 300


def test_validation_detects_missing_seismic_contrast(tmp_path: Path) -> None:
    paths = _write_inputs(tmp_path)
    flat = {"points": [dict(point, value=0.02) for point in json.loads(paths["hazard_path"].read_text())["points"]]}
    paths["hazard_path"].write_text(json.dumps(flat), encoding="utf-8")
    with pytest.raises(ValueError, match="Granada"):
        hazards.transform(**paths)


@pytest.mark.skipif(not hazards.OUTPUT_PATH.exists(), reason="run the natural hazards ETL first to test the real data")
def test_real_hazards_table(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.undo()
    frame = pd.read_parquet(hazards.OUTPUT_PATH).set_index("municipality_code")
    assert len(frame) > 8_100
    assert frame["seismic_pga_475_g"].dropna().between(0, 1).all()
    assert frame.loc["18087", "seismic_hazard_band"] in {"high", "very high"}
