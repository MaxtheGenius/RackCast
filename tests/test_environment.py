"""Tests for the environmental impact ETL: protected land and carbon intensity."""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

from etl import extract_environment as environment
from etl.geo import PreparedPolygons, covered_share


def _square(x0: float, y0: float, size: float) -> list[list[float]]:
    return [[x0, y0], [x0 + size, y0], [x0 + size, y0 + size], [x0, y0 + size], [x0, y0]]


def _feature(feature_id: str, *polygons: list[list[list[float]]], name: str | None = None) -> dict:
    geometry = (
        {"type": "Polygon", "coordinates": polygons[0]}
        if len(polygons) == 1
        else {"type": "MultiPolygon", "coordinates": list(polygons)}
    )
    return {"type": "Feature", "id": feature_id, "properties": {"name": name}, "geometry": geometry}


# --------------------------------------------------------------------------
# Geometry
# --------------------------------------------------------------------------


def test_covered_share_counts_overlapping_cover_once() -> None:
    area = _feature("A", [_square(0.0, 40.0, 1.0)])
    left_half = _feature("1", [[[0.0, 40.0], [0.5, 40.0], [0.5, 41.0], [0.0, 41.0], [0.0, 40.0]]])
    left_quarter = _feature("2", [_square(0.0, 40.0, 0.5)])  # inside the left half
    share, points = covered_share([area], [left_half, left_quarter])["A"]
    assert share == pytest.approx(0.5)
    assert points == 24 * 24


def test_covered_share_handles_holes_and_multipolygon_areas() -> None:
    # Area: two unit squares, one of them with a hole of a quarter of its size.
    area = _feature("A", [_square(0.0, 40.0, 1.0)], [_square(2.0, 40.0, 1.0), _square(2.25, 40.25, 0.5)])
    cover = _feature("C", [_square(1.9, 39.9, 1.2)])  # the whole second square
    share, _ = covered_share([area], [cover])["A"]
    # Second square without its hole: 0.75 of a total of 1.75.
    assert share == pytest.approx(0.75 / 1.75, abs=0.01)


def test_covered_share_refines_the_grid_for_narrow_areas() -> None:
    # A thin diagonal strip: few points of a coarse grid fall inside it.
    strip = _feature("S", [[[0.0, 40.0], [0.02, 40.0], [1.02, 41.0], [1.0, 41.0], [0.0, 40.0]]])
    share, points = covered_share([strip], [], points_per_side=10, min_points=50)["S"]
    assert share == 0.0
    assert points >= 50


def test_prepared_polygons_covering_and_boundary_points() -> None:
    sites = PreparedPolygons([_feature("a", [_square(0.0, 40.0, 1.0)], name="Site A")])
    containing = sites.covering(np.array([0.5, 3.0]), np.array([40.5, 40.5]))
    assert containing.tolist() == [0, -1]
    latitudes, longitudes, owners = sites.boundary_points(spacing=0.5)
    assert set(owners) == {0}
    # A perimeter of 4 degrees, one point every 0.5: the corners and the midpoints.
    assert latitudes.size == longitudes.size == 8
    assert (0.5, 40.0) in set(zip(longitudes.round(6), latitudes.round(6)))


# --------------------------------------------------------------------------
# Protected land
# --------------------------------------------------------------------------


def test_protected_area_indicators() -> None:
    municipalities = {
        "type": "FeatureCollection",
        "features": [_feature("01001", [_square(0.0, 40.0, 1.0)]), _feature("01002", [_square(3.0, 40.0, 1.0)])],
    }
    geography = pd.DataFrame(
        {
            "municipality_code": ["01001", "01002"],
            "latitude": [40.5, 40.5],
            "longitude": [0.25, 3.5],
            "area_km2": [100.0, 80.0],
        }
    )
    natura = [_feature("0", [[[0.0, 40.0], [0.5, 40.0], [0.5, 41.0], [0.0, 41.0], [0.0, 40.0]]], name="Sierra")]
    protected = [_feature("0", [_square(0.0, 40.0, 1.0)], name="Natural park")]
    result = environment.protected_area_indicators(municipalities, geography, natura, protected).set_index(
        "municipality_code"
    )

    assert result.loc["01001", "natura2000_share_pct"] == pytest.approx(50.0)
    assert result.loc["01001", "natura2000_area_km2"] == pytest.approx(50.0)
    assert result.loc["01001", "protected_area_share_pct"] == pytest.approx(100.0)
    assert result.loc["01001", "nearest_natura2000_km"] == 0.0  # centroid inside the site
    assert result.loc["01001", "nearest_natura2000_name"] == "Sierra"
    assert result.loc["01002", "natura2000_share_pct"] == 0.0
    # From longitude 3.5 to the site's edge at 0.5, at latitude 40.5: about 254 km.
    assert result.loc["01002", "nearest_natura2000_km"] == pytest.approx(254, abs=2)


# --------------------------------------------------------------------------
# Carbon intensity
# --------------------------------------------------------------------------


def _answer(series: list[tuple[str, str | None, dict[int, float]]]) -> dict:
    return {
        "included": [
            {
                "attributes": {
                    "title": title,
                    "type": kind,
                    "values": [{"value": value, "datetime": f"{year}-01-01T00:00:00.000+01:00"} for year, value in values.items()],
                }
            }
            for title, kind, values in series
        ]
    }


EMITTING = environment.EMITTING_TYPE
CLEAN = "Sin emisiones de CO2 eq."


def _generation() -> pd.DataFrame:
    rows = [
        # Madrid (peninsular): 100 MWh of combined cycle, 300 MWh of solar.
        ("13", "Ciclo combinado", EMITTING, 100.0),
        ("13", "Solar fotovoltaica", CLEAN, 300.0),
        # Extremadura (peninsular): nuclear only.
        ("11", "Nuclear", CLEAN, 600.0),
        # Canary Islands: engines and combined cycle.
        ("05", "Motor combustión interna", EMITTING, 50.0),
        ("05", "Ciclo combinado", EMITTING, 50.0),
    ]
    return pd.DataFrame(
        [{"region_code": r, "technology": t, "type": k, "year": 2024, "generation_mwh": v} for r, t, k, v in rows]
    )


def _emissions() -> pd.DataFrame:
    # Combined cycle: 60 t over 150 MWh (0.4 t/MWh); engines: 35 t over 50 MWh (0.7 t/MWh).
    return pd.DataFrame(
        {
            "series": ["Ciclo combinado", "Motor combustión interna", "Total tCO2 eq.", "tCO2 eq./MWh"],
            "year": [2024] * 4,
            "value": [60.0, 35.0, 95.0, 95.0 / 1150.0],
        }
    )


def test_parse_answer_keeps_type_and_year() -> None:
    frame = environment.parse_answer(_answer([("Nuclear", CLEAN, {2023: 10.0, 2024: 12.5})]))
    assert frame.to_dict("records") == [
        {"series": "Nuclear", "type": CLEAN, "year": 2023, "value": 10.0},
        {"series": "Nuclear", "type": CLEAN, "year": 2024, "value": 12.5},
    ]


def test_emission_factors_and_regional_intensity() -> None:
    factors = environment.emission_factors(_generation(), _emissions())
    factor = dict(zip(factors["technology"], factors["factor_t_per_mwh"]))
    assert factor["Ciclo combinado"] == pytest.approx(0.4)
    assert factor["Motor combustión interna"] == pytest.approx(0.7)

    intensity = environment.carbon_intensity(_generation(), factors).set_index("region_code")
    assert intensity.loc["13", "co2_emissions_t"] == pytest.approx(40.0)
    assert intensity.loc["13", "co2_intensity_t_per_mwh"] == pytest.approx(0.1)
    assert intensity.loc["13", "low_carbon_share_pct"] == pytest.approx(75.0)
    assert intensity.loc["11", "co2_intensity_t_per_mwh"] == 0.0
    # Peninsular system: 40 t over 1,000 MWh, shared by Madrid and Extremadura.
    assert intensity.loc["13", "system_co2_intensity_t_per_mwh"] == pytest.approx(0.04)
    assert intensity.loc["11", "system_co2_intensity_t_per_mwh"] == pytest.approx(0.04)
    # The Canary Islands are a system of their own: 55 t over 100 MWh.
    assert intensity.loc["05", "co2_intensity_t_per_mwh"] == pytest.approx(0.55)
    assert intensity.loc["05", "system_co2_intensity_t_per_mwh"] == pytest.approx(0.55)


def test_emission_factors_require_every_emitting_technology() -> None:
    generation = pd.concat(
        [_generation(), pd.DataFrame([{"region_code": "13", "technology": "Carbón", "type": EMITTING, "year": 2024, "generation_mwh": 5.0}])]
    )
    with pytest.raises(ValueError, match="Carbón"):
        environment.emission_factors(generation, _emissions())


def test_ree_requests_cover_every_region_and_window() -> None:
    planned = environment.ree_requests()
    windows = len(environment.annual_windows())
    assert len(planned) == windows * (len(environment.REE_REGIONS) + 1)
    assert sum(item["widget"] == environment.EMISSIONS_WIDGET for item in planned) == windows


# --------------------------------------------------------------------------
# Transform and validation
# --------------------------------------------------------------------------


def _write_inputs(tmp_path, generation_value: float = 100.0):
    """Raw files for two municipalities and a one-window REE download."""
    municipalities = {
        "type": "FeatureCollection",
        "features": [_feature("01001", [_square(0.0, 40.0, 1.0)]), _feature("01002", [_square(3.0, 40.0, 1.0)])],
    }
    geojson_path = tmp_path / "municipalities.geojson"
    geojson_path.write_text(json.dumps(municipalities), encoding="utf-8")
    geography_path = tmp_path / "geography.parquet"
    pd.DataFrame(
        {"municipality_code": ["01001", "01002"], "latitude": [40.5, 40.5], "longitude": [0.5, 3.5], "area_km2": [100.0, 80.0]}
    ).to_parquet(geography_path, index=False)
    natura_path = tmp_path / "natura.geojson"
    natura_path.write_text(
        json.dumps({"features": [{"properties": {"SITE_NAME": "Sierra"}, "geometry": _feature("x", [_square(0.0, 40.0, 0.5)])["geometry"]}]}),
        encoding="utf-8",
    )
    protected_path = tmp_path / "protected.geojson"
    protected_path.write_text(json.dumps({"features": []}), encoding="utf-8")

    ree_dir = tmp_path / "ree"
    structure_dir = ree_dir / environment.STRUCTURE_WIDGET.replace("/", "_")
    emissions_dir = ree_dir / environment.EMISSIONS_WIDGET.replace("/", "_")
    structure_dir.mkdir(parents=True)
    emissions_dir.mkdir(parents=True)
    for region_code, (geo_limit, _) in environment.REE_REGIONS.items():
        emitting = 50.0 if geo_limit != environment.PENINSULAR_LIMIT else 10.0
        answer = _answer([("Ciclo combinado", EMITTING, {2024: emitting}), ("Eólica", CLEAN, {2024: generation_value})])
        (structure_dir / f"{region_code}_2024_2024_year.json").write_text(json.dumps(answer), encoding="utf-8")
    peninsular = sum(1 for limit, _ in environment.REE_REGIONS.values() if limit == environment.PENINSULAR_LIMIT)
    combined = 10.0 * peninsular + 50.0 * (len(environment.REE_REGIONS) - peninsular)
    total = combined + generation_value * len(environment.REE_REGIONS)
    emissions = _answer(
        [
            ("Ciclo combinado", "Emisiones totales", {2024: 0.4 * combined}),
            ("Total tCO2 eq.", "Total tCO2 eq.", {2024: 0.4 * combined}),
            ("tCO2 eq./MWh", "tCO2 eq./MWh", {2024: 0.4 * combined / total}),
        ]
    )
    (emissions_dir / f"{environment.NATIONAL_SCOPE}_2024_2024_year.json").write_text(json.dumps(emissions), encoding="utf-8")
    return {
        "natura_path": natura_path,
        "protected_path": protected_path,
        "geojson_path": geojson_path,
        "geography_path": geography_path,
        "raw_ree_dir": ree_dir,
    }


def test_transform_end_to_end(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(environment, "annual_windows", lambda: [(2024, 2024)])
    paths = _write_inputs(tmp_path)
    places, intensity = environment.transform(**paths, check_totals=False)

    places = places.set_index("municipality_code")
    assert places.loc["01001", "natura2000_share_pct"] == pytest.approx(25.0)
    assert places.loc["01001", "protected_area_share_pct"] == 0.0
    assert len(intensity) == len(environment.REE_REGIONS)
    canary = intensity.set_index("region_code").loc["05"]
    assert canary["co2_intensity_t_per_mwh"] == pytest.approx(0.4 * 50 / 150, abs=1e-4)


def test_validation_rejects_a_wrong_national_intensity(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(environment, "annual_windows", lambda: [(2024, 2024)])
    paths = _write_inputs(tmp_path)
    emissions_file = next((paths["raw_ree_dir"] / environment.EMISSIONS_WIDGET.replace("/", "_")).iterdir())
    answer = json.loads(emissions_file.read_text(encoding="utf-8"))
    answer["included"][2]["attributes"]["values"][0]["value"] *= 2  # REE's published intensity
    emissions_file.write_text(json.dumps(answer), encoding="utf-8")
    with pytest.raises(ValueError, match="national intensity"):
        environment.transform(**paths, check_totals=False)
