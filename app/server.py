"""RackCast web application: the JSON API and the static frontend.

Start it from the repository root, once the pipeline has built the Data
Warehouse:

    python -m app

and open http://127.0.0.1:8000. The frontend sources (``app/static``) are
plain HTML, CSS and JavaScript; the page served is their production build
(``app/static/dist``, made by ``npm run build``), or the sources themselves
with ``python -m app --dev``. Everything the browser needs, the partial
plotly.js bundle included, is served by the application, so it works
without Internet.

API (all JSON):

- ``GET  /api/overview``                 key figures, top 10, forecast headlines
- ``GET  /api/municipalities``           every municipality (search and maps)
- ``GET  /api/municipalities/{code}``    scores, SHAP drivers, indicators, demand
- ``GET  /api/geo/municipalities``       boundaries for the maps (GeoJSON)
- ``GET  /api/simulator/schema``         inputs, limits and defaults of the simulator
- ``POST /api/simulate``                 run the simulator
- ``GET  /api/forecasts``                variables, scopes and frequencies
- ``GET  /api/forecasts/series``         one forecast with its history and backtest

The interactive documentation is at ``/api/docs``; its Swagger UI files are
served by the application too (``app/static/vendor/swagger-ui``).
"""

from __future__ import annotations

import logging
import os
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app import services
from models.simulator import SimulationError
from models.viability import SUITABILITY_WEIGHT

STATIC_DIR = Path(__file__).resolve().parent / "static"
BUILT_PAGE = STATIC_DIR / "dist" / "index.html"

SWAGGER_DIR = "/static/vendor/swagger-ui"
logger = logging.getLogger("rackcast")


def warm_up() -> None:
    """Load the warehouse tables the pages need, so the first visit is fast."""
    try:
        services.context()
        services.geojson_bytes()
        services.overview()
        services.features()
        services.forecast_history()
    except Exception as error:  # noqa: BLE001 - the pages explain a missing warehouse
        logger.warning("Warm-up skipped: %s", error)


@asynccontextmanager
async def lifespan(_: FastAPI):
    # In the background: the server answers at once while the caches fill.
    threading.Thread(target=warm_up, name="rackcast-warm-up", daemon=True).start()
    yield


app = FastAPI(
    title="RackCast",
    version="1.0",
    description="Data center viability, scenario simulator and ten-year forecasts for every Spanish municipality. Created by Maxime Pol Marcet.",
    docs_url=None,
    redoc_url=None,
    lifespan=lifespan,
)
app.add_middleware(GZipMiddleware, minimum_size=1024)


@app.exception_handler(services.WarehouseMissing)
async def warehouse_missing(request: Request, error: services.WarehouseMissing) -> JSONResponse:
    return JSONResponse(status_code=503, content={"detail": str(error)})


@app.exception_handler(SimulationError)
async def invalid_inputs(request: Request, error: SimulationError) -> JSONResponse:
    return JSONResponse(status_code=422, content={"detail": str(error)})


class SimulationRequest(BaseModel):
    """Body of ``POST /api/simulate``: only the inputs that differ from the defaults."""

    center: dict[str, Any] = Field(default_factory=dict)
    assumptions: dict[str, Any] = Field(default_factory=dict)
    weights: dict[str, float] | None = None
    suitability_weight: float = Field(SUITABILITY_WEIGHT, ge=0, le=1)
    start_year: int | None = None
    exclude_high_regulatory_risk: bool = False
    municipality: str | None = None
    top: int = Field(25, ge=1, le=200)


@app.get("/api/overview")
def overview() -> dict:
    return services.overview()


@app.get("/api/municipalities")
def municipalities() -> list[dict]:
    return services.municipality_index()


@app.get("/api/municipalities/{code}")
def municipality(code: str) -> dict:
    try:
        return services.municipality_detail(code)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Unknown municipality {code}") from None


@app.get("/api/geo/municipalities")
def boundaries() -> Response:
    return Response(services.geojson_bytes(), media_type="application/geo+json",
                    headers={"Cache-Control": "public, max-age=86400"})


@app.get("/api/simulator/schema")
def simulator_schema() -> dict:
    return services.simulator_schema()


@app.post("/api/simulate")
def simulate(request: SimulationRequest) -> dict:
    return services.run_simulation(
        request.center, request.assumptions, request.weights, request.suitability_weight, request.start_year,
        request.exclude_high_regulatory_risk, request.municipality, request.top,
    )


@app.get("/api/forecasts")
def forecast_catalog() -> dict:
    return services.forecast_catalog()


@app.get("/api/forecasts/series")
def forecast_series(variable: str, scope: str = "ES", frequency: str = "year") -> dict:
    try:
        return services.forecast_series(variable, scope, frequency)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"No forecast for {variable}, {scope}, {frequency}") from None


@app.get("/api/docs", include_in_schema=False)
def api_docs() -> HTMLResponse:
    # Swagger UI is served by the application itself, so the docs work offline.
    return get_swagger_ui_html(
        openapi_url=app.openapi_url,
        title="RackCast API",
        swagger_js_url=f"{SWAGGER_DIR}/swagger-ui-bundle.js",
        swagger_css_url=f"{SWAGGER_DIR}/swagger-ui.css",
        swagger_favicon_url="/static/brand/favicon.svg",
    )


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> FileResponse:
    return FileResponse(STATIC_DIR / "brand" / "favicon.svg", media_type="image/svg+xml")


def page() -> Path:
    """The page to serve: the production build, or the sources in development mode.

    ``python -m app --dev`` sets ``RACKCAST_DEV`` so that changes to the
    sources show on reload without a build; without a build the sources are
    served too.
    """
    if os.environ.get("RACKCAST_DEV") == "1" or not BUILT_PAGE.exists():
        return STATIC_DIR / "index.html"
    return BUILT_PAGE


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(page(), headers={"Cache-Control": "no-cache"})


class StaticCacheHeaders:
    """Let browsers keep the static files whose name holds a content hash; revalidate the rest.

    The other static files answer 304 Not Modified while they are unchanged,
    so a reload always shows the current sources in development mode. A plain
    ASGI middleware, so that requests the browser cancels end quietly.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = scope.get("path", "")
        if scope["type"] != "http" or not path.startswith("/static/"):
            await self.app(scope, receive, send)
            return
        hashed = (path.startswith("/static/dist/") and not path.endswith(".html")) or path.startswith(
            "/static/vendor/plotly/shared-"
        )

        async def send_with_cache_headers(message: Message) -> None:
            if message["type"] == "http.response.start" and message["status"] == 200:
                MutableHeaders(scope=message)["Cache-Control"] = (
                    "public, max-age=31536000, immutable" if hashed else "no-cache"
                )
            await send(message)

        await self.app(scope, receive, send_with_cache_headers)


app.add_middleware(StaticCacheHeaders)


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
