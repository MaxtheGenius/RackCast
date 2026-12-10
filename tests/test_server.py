"""Tests for the web application: data services and the JSON API.

The pure helpers and the simulation endpoint run on the synthetic tables of
``tests/test_simulator.py``; the endpoints that read the warehouse are
skipped until the pipeline has built it.
"""

from __future__ import annotations

import json
import math

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app import server, services
from etl.config import WAREHOUSE_PATH
from models import simulator
from tests.test_simulator import _context

needs_warehouse = pytest.mark.skipif(not WAREHOUSE_PATH.exists(), reason="the Data Warehouse has not been built")


@pytest.fixture()
def client() -> TestClient:
    return TestClient(server.app)


@pytest.fixture()
def synthetic(monkeypatch):
    """Serve the synthetic three-municipality context instead of the warehouse."""
    context = _context()
    monkeypatch.setattr(services, "context", lambda: context)
    return context


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------


def test_clean_makes_values_json_safe() -> None:
    value = {"a": np.float64(1.5), "b": np.nan, "c": pd.NA, "d": [np.int64(2), np.bool_(True)],
             "e": pd.Timestamp("2026-01-01"), "f": math.inf, 3: np.array([1, 2])}
    cleaned = services.clean(value)
    assert cleaned == {"a": 1.5, "b": None, "c": None, "d": [2, True], "e": "2026-01-01", "f": None, "3": [1, 2]}
    json.dumps(cleaned)


def test_simplify_geometry_rounds_shifts_and_drops_collapsed_rings() -> None:
    square = [[0.00011, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0], [0.0, 0.0]]
    tiny = [[5.0, 5.0], [5.0001, 5.0], [5.0001, 5.0001], [5.0, 5.0]]
    result = services.simplify_geometry({"type": "Polygon", "coordinates": [square, tiny]}, decimals=3, shift=(1.0, 2.0))
    assert result["type"] == "MultiPolygon"
    assert result["coordinates"] == [[[[1.0, 2.0], [2.0, 2.0], [2.0, 3.0], [1.0, 3.0], [1.0, 2.0]]]]


def test_canary_frame_surrounds_the_canary_islands_only() -> None:
    def feature(code, lon, lat):
        ring = [[lon, lat], [lon + 1, lat], [lon + 1, lat + 1], [lon, lat]]
        return {"properties": {"municipality_code": code}, "geometry": {"coordinates": [[ring]]}}

    frame = services.canary_frame([feature("35001", -10.0, 35.0), feature("28079", -4.0, 40.0)])
    assert frame[0] == [-10.35, 34.65]
    assert frame[2] == [-8.65, 36.35]
    assert services.canary_frame([feature("28079", -4.0, 40.0)]) == []


def test_build_assumptions() -> None:
    assumptions = services.build_assumptions({"access_toll_eur_mwh": 10, "electricity_pass_through": False})
    assert assumptions.access_toll_eur_mwh == 10
    assert assumptions.electricity_pass_through is False
    with pytest.raises(simulator.SimulationError, match="unknown assumptions"):
        services.build_assumptions({"magic": 1})
    with pytest.raises(simulator.SimulationError, match="negative"):
        services.build_assumptions({"discount_rate_pct": -1})


def test_scope_names() -> None:
    assert services.scope_name("electricity_demand_mwh", "ES") == "Spain"
    assert services.scope_name("electricity_demand_mwh", "13") == "Comunidad de Madrid"
    assert services.scope_name("co2_intensity_t_per_mwh", "05") == "Canary Islands"


# --------------------------------------------------------------------------
# Simulation endpoint (synthetic data)
# --------------------------------------------------------------------------


def test_simulate_endpoint(client, synthetic) -> None:
    response = client.post("/api/simulate", json={"center": {"it_power_mw": 10}, "top": 2})
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 3
    assert body["feasible"] == 1
    assert [item["code"] for item in body["ranking"]] == ["24089", "04013"]
    assert body["balance"]["energy_mwh"] == pytest.approx(10 * 1.3 * 8760 * 0.8)
    assert len(body["map"]["codes"]) == 3
    selected = body["selected"]
    assert selected["code"] == "24089"
    assert len(selected["outlook"]["year"]) == simulator.DataCenter().useful_life_years
    assert selected["summary"]["electricity_system"] == "PEN"
    design = {check["key"]: check for check in body["design"]}
    assert design["rack_density"]["value"] == pytest.approx(10_000 / simulator.DataCenter().racks)
    assert all(check["status"] in {"good", "warning", "critical", "info"} for check in body["design"])


def test_simulate_endpoint_details_the_requested_municipality(client, synthetic) -> None:
    body = client.post("/api/simulate", json={"municipality": "35001"}).json()
    assert body["selected"]["code"] == "35001"
    assert body["selected"]["summary"]["electricity_system"] == "05"
    # An unknown code falls back to the best recommended municipality.
    assert client.post("/api/simulate", json={"municipality": "99999"}).json()["selected"]["code"] == "24089"


@pytest.mark.parametrize(
    "body, message",
    [
        ({"center": {"pue": 0.8}}, "pue"),
        ({"center": {"megawatts": 3}}, "unknown inputs"),
        ({"assumptions": {"magic": 1}}, "unknown assumptions"),
        ({"weights": {"beauty": 1}}, "unknown domains"),
    ],
)
def test_simulate_endpoint_rejects_invalid_inputs(client, synthetic, body, message) -> None:
    response = client.post("/api/simulate", json=body)
    assert response.status_code == 422
    assert message in response.json()["detail"]


def test_simulate_endpoint_validates_the_request_shape(client, synthetic) -> None:
    assert client.post("/api/simulate", json={"suitability_weight": 2}).status_code == 422
    assert client.post("/api/simulate", json={"top": 0}).status_code == 422


def test_schema_lists_every_data_center_input(client, synthetic) -> None:
    schema = client.get("/api/simulator/schema").json()
    names = {item["name"] for group in schema["groups"] for item in group["fields"]}
    assert names == {item for item in schema["defaults"]["center"]}
    assumption_names = {item["name"] for item in schema["assumptions"]}
    assert assumption_names <= set(schema["defaults"]["assumptions"])
    assert schema["defaults"]["start_year"] == 2026


# --------------------------------------------------------------------------
# Static files
# --------------------------------------------------------------------------


def test_frontend_files_are_served(client) -> None:
    page = client.get("/")
    assert page.status_code == 200
    assert "<title>RackCast</title>" in page.text
    assert 'href="/static/brand/favicon.svg"' in page.text
    assert client.get("/static/brand/favicon.svg").headers["content-type"].startswith("image/svg")
    assert client.get("/static/css/rackcast.css").status_code == 200
    assert client.get("/static/js/main.js").status_code == 200
    assert client.get("/static/fonts/dm-sans-latin-standard-normal.woff2").status_code == 200
    assert client.get("/vendor/plotly.min.js").status_code == 200


def test_api_docs_are_served_without_internet(client) -> None:
    docs = client.get("/api/docs")
    assert docs.status_code == 200
    assert "/static/vendor/swagger-ui/swagger-ui-bundle.js" in docs.text
    assert "cdn.jsdelivr.net" not in docs.text
    assert client.get("/static/vendor/swagger-ui/swagger-ui-bundle.js").status_code == 200
    assert client.get("/static/vendor/swagger-ui/swagger-ui.css").status_code == 200
    assert "/api/simulate" in client.get("/openapi.json").json()["paths"]


def test_missing_warehouse_answers_503(client, monkeypatch) -> None:
    def missing():
        raise services.WarehouseMissing("not built")

    monkeypatch.setattr(services, "context", missing)
    response = client.get("/api/simulator/schema")
    assert response.status_code == 503
    assert response.json()["detail"] == "not built"


# --------------------------------------------------------------------------
# Endpoints on the real warehouse
# --------------------------------------------------------------------------


@needs_warehouse
def test_overview_endpoint(client) -> None:
    body = client.get("/api/overview").json()
    assert body["figures"]["municipalities"] == 8132
    assert len(body["top"]) == 10
    assert [item["rank"] for item in body["top"]] == sorted(item["rank"] for item in body["top"])
    assert len(body["headlines"]) == 4
    assert sum(item["weight"] for item in body["domains"]) == 100


@needs_warehouse
def test_municipality_endpoints(client) -> None:
    index = client.get("/api/municipalities").json()
    assert len(index) == 8132
    best = index[0]["code"]
    detail = client.get(f"/api/municipalities/{best}").json()
    assert detail["rank"] == 1
    assert len(detail["domains"]) == 8
    assert len(detail["profile"]) == 8
    assert detail["demand"]["forecast"]["year"]
    assert client.get("/api/municipalities/00000").status_code == 404


@needs_warehouse
def test_geojson_endpoint(client) -> None:
    body = json.loads(client.get("/api/geo/municipalities").content)
    assert len(body["features"]) == 8132
    assert len(body["rackcast"]["canary_frame"]) == 5


@needs_warehouse
def test_forecast_endpoints(client) -> None:
    catalog = client.get("/api/forecasts").json()["variables"]
    assert {item["variable"] for item in catalog} == set(services.FORECAST_VARIABLES)
    series = client.get("/api/forecasts/series", params={"variable": "electricity_demand_mwh", "scope": "ES",
                                                         "frequency": "year"}).json()
    assert series["unit"] == "TWh"
    assert len(series["forecast"]["x"]) == 10
    assert all(low <= value <= high for low, value, high in zip(
        series["forecast"]["lower_95"], series["forecast"]["value"], series["forecast"]["upper_95"], strict=True))
    assert client.get("/api/forecasts/series", params={"variable": "nothing"}).status_code == 404
