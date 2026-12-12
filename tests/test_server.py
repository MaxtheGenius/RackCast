"""Tests for the web application: data services and the JSON API.

The pure helpers and the simulation endpoint run on the synthetic tables of
``tests/test_simulator.py``; the endpoints that read the warehouse are
skipped until the pipeline has built it.
"""

from __future__ import annotations

import base64
import hashlib
import json
import math
import re
import threading
from pathlib import Path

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
    # Only the assumptions of the form can change; the others keep their documented defaults.
    with pytest.raises(simulator.SimulationError, match="documented defaults"):
        services.build_assumptions({"wue_by_cooling": {"air": 1}})
    with pytest.raises(simulator.SimulationError, match="between 0 and 15"):
        services.build_assumptions({"discount_rate_pct": 16})
    with pytest.raises(simulator.SimulationError, match="true or false"):
        services.build_assumptions({"electricity_pass_through": 0})
    with pytest.raises(simulator.SimulationError, match="must be a number"):
        services.build_assumptions({"access_toll_eur_mwh": None})


def test_build_center_applies_the_form_limits() -> None:
    assert services.build_center({"it_power_mw": 1000, "utilization": 0.1}).it_power_mw == 1000
    with pytest.raises(simulator.SimulationError, match="between 0.5 and 1000"):
        services.build_center({"it_power_mw": 1001})
    # The form shows the load in percent; the simulator takes a share.
    with pytest.raises(simulator.SimulationError, match="between 0.1 and 1"):
        services.build_center({"utilization": 0.05})
    with pytest.raises(simulator.SimulationError, match="between 5 and 30"):
        services.build_center({"useful_life_years": 40})
    # Every input of the form has limits the API applies.
    numeric = [item for item in services.FORM_FIELDS.values() if item.get("control") != "segmented"]
    assert all("min" in item and "max" in item for item in numeric)


def test_loaders_compute_once_under_concurrent_requests() -> None:
    calls = []

    @services.loaded_once
    def slow() -> int:
        calls.append(1)
        threading.Event().wait(0.05)
        return len(calls)

    threads = [threading.Thread(target=slow) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert calls == [1]
    slow.cache_clear()
    assert slow() == 2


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
    assert client.post("/api/simulate", json={"unknown": 1}).status_code == 422


@pytest.mark.parametrize(
    "body, message",
    [
        ({"center": {"it_power_mw": "abc"}}, "must be a number"),
        ({"center": {"pue": True}}, "must be a number"),
        ({"center": {"racks": 4.5}}, "whole number"),
        ({"center": {"tier": 3}}, "must be text"),
        ({"center": {"staff": None}}, "must be a number"),
        ({"center": {"it_power_mw": 1e308}}, "between 0.5 and 1000"),
        ({"center": {"useful_life_years": 10**9}}, "cannot exceed 50"),
        ({"start_year": 2025}, "start_year must be between 2026 and 2041"),
        ({"start_year": 2042}, "start_year must be between 2026 and 2041"),
    ],
)
def test_simulate_endpoint_rejects_wrong_types_and_ranges(client, synthetic, body, message) -> None:
    """Inputs come as JSON: wrong types and huge values answer 422, never a server error."""
    response = client.post("/api/simulate", json=body)
    assert response.status_code == 422
    assert message in response.json()["detail"]


@pytest.mark.parametrize("raw", ['{"suitability_weight": NaN}', '{"weights": {"energy": Infinity}}',
                                 '{"start_year": 1e400}', '{"center": {"it_power_mw": NaN}}'])
def test_simulate_endpoint_rejects_non_finite_numbers(client, synthetic, raw) -> None:
    """Python's JSON parser accepts NaN and Infinity: they answer 422 with an encodable explanation."""
    response = client.post("/api/simulate", content=raw.encode(), headers={"content-type": "application/json"})
    assert response.status_code == 422
    assert "finite" in json.dumps(response.json()["detail"])


@pytest.mark.parametrize("body", [{"weights": {"energy": True}}, {"suitability_weight": True}, {"start_year": True},
                                  {"top": False}])
def test_simulate_endpoint_rejects_booleans_as_numbers(client, synthetic, body) -> None:
    response = client.post("/api/simulate", json=body)
    assert response.status_code == 422
    assert "not true or false" in json.dumps(response.json()["detail"])


def test_simulations_run_one_at_a_time_per_event_loop() -> None:
    import asyncio

    running, peak = 0, 0

    async def simulate_once() -> None:
        nonlocal running, peak
        async with server.simulation_gate():
            running += 1
            peak = max(peak, running)
            await asyncio.sleep(0.01)
            running -= 1

    async def many() -> asyncio.Semaphore:
        await asyncio.gather(*(simulate_once() for _ in range(5)))
        return server.simulation_gate()

    first, second = asyncio.run(many()), asyncio.run(many())
    assert peak == 1
    assert first is not second  # each event loop gets its own gate


def test_simulate_endpoint_accepts_counts_as_whole_floats(client, synthetic) -> None:
    body = client.post("/api/simulate", json={"center": {"racks": 2000.0, "useful_life_years": 10.0}}).json()
    assert len(body["selected"]["outlook"]["year"]) == 10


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


ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "app" / "static"


def source_hash() -> str:
    """Hash of the frontend sources, as ``sourceHash`` in app/build/build.mjs computes it."""
    files = ["app/static/index.html"]
    for folder in ("css", "js"):
        files += sorted(path.relative_to(ROOT).as_posix() for path in (STATIC / folder).rglob("*") if path.is_file())
    files.append("app/build/build.mjs")
    digest = hashlib.sha256()
    for file in files:
        digest.update(f"{file}\n".encode())
        digest.update((ROOT / file).read_text(encoding="utf-8").replace("\r\n", "\n").encode())
        digest.update(b"\n")
    return digest.hexdigest()


def test_frontend_files_are_served(client) -> None:
    page = client.get("/")
    assert page.status_code == 200
    assert "<title>RackCast</title>" in page.text
    assert 'href="/static/brand/favicon.svg"' in page.text
    assert client.get("/static/brand/favicon.svg").headers["content-type"].startswith("image/svg")
    assert client.get("/static/css/rackcast.css").status_code == 200
    assert client.get("/static/js/main.js").status_code == 200
    assert client.get("/static/fonts/dm-sans-latin-standard-normal.woff2").status_code == 200
    for bundle in ("charts.js", "maps.js"):
        response = client.get(f"/static/vendor/plotly/{bundle}")
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/javascript")


def test_frontend_build_is_up_to_date() -> None:
    """The committed build matches the sources: run ``npm run build`` after changing them."""
    build = json.loads((STATIC / "dist" / "build.json").read_text(encoding="utf-8"))
    assert build["source_sha256"] == source_hash(), "the frontend changed since the last build: run npm run build"
    page = (STATIC / "dist" / "index.html").read_text(encoding="utf-8")
    for asset in (build["script"], build["style"]):
        assert (STATIC / "dist" / asset).is_file()
        assert f"/static/dist/{asset}" in page


def test_partial_plotly_bundle_has_the_traces_of_the_app() -> None:
    build = json.loads((STATIC / "vendor" / "plotly" / "build.json").read_text(encoding="utf-8"))
    assert build["traces"] == ["scatter", "bar", "choroplethmap", "scattermap"]
    package = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
    assert package["devDependencies"]["plotly.js"] == build["plotly.js"]
    assert (STATIC / "vendor" / "plotly" / "LICENSE-plotly.js.txt").is_file()


def test_production_page_and_development_mode(client, monkeypatch) -> None:
    monkeypatch.delenv("RACKCAST_DEV", raising=False)
    built = client.get("/").text
    assert re.search(r'src="/static/dist/app-[A-Z0-9]+\.js"', built)
    assert "/static/js/main.js" not in built
    monkeypatch.setenv("RACKCAST_DEV", "1")
    assert '<script type="module" src="/static/js/main.js">' in client.get("/").text


def test_cache_headers(client) -> None:
    build = json.loads((STATIC / "dist" / "build.json").read_text(encoding="utf-8"))
    hashed = client.get(f"/static/dist/{build['script']}")
    assert hashed.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert client.get("/static/js/main.js").headers["cache-control"] == "no-cache"
    assert client.get("/").headers["cache-control"] == "no-cache"


def test_security_headers(client) -> None:
    for path in ("/", "/api/simulator/schema", "/static/css/rackcast.css", "/nonexistent"):
        headers = client.get(path).headers
        assert headers["x-content-type-options"] == "nosniff"
        assert headers["x-frame-options"] == "DENY"
        assert headers["referrer-policy"] == "same-origin"


@pytest.mark.parametrize("dev", ["0", "1"])
def test_pages_allow_only_their_own_inline_scripts(client, monkeypatch, dev) -> None:
    """The Content-Security-Policy allows each inline script of the page by its hash, and nothing inline else."""
    monkeypatch.setenv("RACKCAST_DEV", dev)
    for path in ("/", "/api/docs"):
        response = client.get(path)
        policy = response.headers["content-security-policy"]
        scripts = server.INLINE_SCRIPT.findall(response.text)
        assert scripts, path
        for script in scripts:
            digest = base64.b64encode(hashlib.sha256(script.encode("utf-8")).digest()).decode("ascii")
            assert f"'sha256-{digest}'" in policy
        script_source = next(part for part in policy.split("; ") if part.startswith("script-src"))
        assert "'unsafe-inline'" not in script_source and "'unsafe-eval'" not in script_source
        assert "frame-ancestors 'none'" in policy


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
    # Every frequency a scope offers has a series; the monthly ones exist for Spain only.
    for item in catalog:
        for scope in item["scopes"]:
            for frequency in scope["frequencies"]:
                response = client.get("/api/forecasts/series", params={
                    "variable": item["variable"], "scope": scope["code"], "frequency": frequency})
                assert response.status_code == 200, (item["variable"], scope["code"], frequency)
    demand = next(item for item in catalog if item["variable"] == "electricity_demand_mwh")
    assert {scope["code"]: scope["frequencies"] for scope in demand["scopes"]}["ES"] == ["year", "month"]
    assert all(scope["frequencies"] == ["year"] for scope in demand["scopes"] if scope["code"] != "ES")
    series = client.get("/api/forecasts/series", params={"variable": "electricity_demand_mwh", "scope": "ES",
                                                         "frequency": "year"}).json()
    assert series["unit"] == "TWh"
    assert len(series["forecast"]["x"]) == 10
    assert all(low <= value <= high for low, value, high in zip(
        series["forecast"]["lower_95"], series["forecast"]["value"], series["forecast"]["upper_95"], strict=True))
    assert client.get("/api/forecasts/series", params={"variable": "nothing"}).status_code == 404
