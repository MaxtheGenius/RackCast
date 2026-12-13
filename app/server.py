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

import asyncio
import base64
import hashlib
import logging
import os
import re
import threading
import weakref
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, ClassVar

from fastapi import FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, field_validator
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app import services
from models.simulator import SimulationError
from models.viability import SUITABILITY_WEIGHT

STATIC_DIR = Path(__file__).resolve().parent / "static"
BUILT_PAGE = STATIC_DIR / "dist" / "index.html"

SWAGGER_DIR = "/static/vendor/swagger-ui"
logger = logging.getLogger("rackcast")

_SIMULATION_GATES: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore] = weakref.WeakKeyDictionary()


def simulation_gate() -> asyncio.Semaphore:
    """The gate that lets one simulation run at a time in this process.

    A simulation is CPU-bound pandas work: concurrent ones only compete for
    the interpreter and halve the throughput. Waiting requests hold no
    server thread, so the pages keep loading meanwhile; more processes
    (uvicorn workers) simulate in parallel. One gate per event loop, as
    asyncio requires.
    """
    loop = asyncio.get_running_loop()
    if loop not in _SIMULATION_GATES:
        _SIMULATION_GATES[loop] = asyncio.Semaphore(1)
    return _SIMULATION_GATES[loop]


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
    """Start filling the caches in the background when the server starts."""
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
    """503 Service Unavailable until the pipeline has built the Data Warehouse."""
    return JSONResponse(status_code=503, content={"detail": str(error)})


@app.exception_handler(SimulationError)
async def invalid_inputs(request: Request, error: SimulationError) -> JSONResponse:
    """422 with the simulator's explanation of the invalid input."""
    return JSONResponse(status_code=422, content={"detail": str(error)})


@app.exception_handler(RequestValidationError)
async def invalid_request(request: Request, error: RequestValidationError) -> JSONResponse:
    """422 with the request's validation errors."""
    # FastAPI's own answer echoes the input, which cannot be encoded when it is
    # NaN or infinity (Python's JSON parser accepts both): those become null.
    return JSONResponse(status_code=422, content={"detail": services.clean(jsonable_encoder(error.errors()))})


class SimulationRequest(BaseModel):
    """Body of ``POST /api/simulate``: only the inputs that differ from the defaults."""

    model_config = ConfigDict(allow_inf_nan=False, extra="forbid")

    center: dict[str, Any] = Field(default_factory=dict)
    assumptions: dict[str, Any] = Field(default_factory=dict)
    weights: dict[str, float] | None = None
    suitability_weight: float = Field(SUITABILITY_WEIGHT, ge=0, le=1)
    start_year: int | None = None
    exclude_high_regulatory_risk: bool = False
    municipality: str | None = None
    top: int = Field(25, ge=1, le=200)

    @field_validator("weights", "suitability_weight", "start_year", "top", mode="before")
    @classmethod
    def no_booleans(cls, value: Any) -> Any:
        """Refuse true and false where a number is expected (Pydantic would read them as 1 and 0)."""
        values = value.values() if isinstance(value, dict) else [value]
        if any(isinstance(item, bool) for item in values):
            raise ValueError("expected a number, not true or false")
        return value


@app.get("/api/overview")
def overview() -> dict:
    """Key figures, the ten most viable municipalities, the domain weights and the forecast headlines."""
    return services.overview()


@app.get("/api/municipalities")
def municipalities() -> list[dict]:
    """Every municipality with its province, region, viability score and rank, best first."""
    return services.municipality_index()


@app.get("/api/municipalities/{code}")
def municipality(code: str) -> dict:
    """Profile of one municipality (5-digit INE code): scores, SHAP drivers, indicators and demand forecast."""
    try:
        return services.municipality_detail(code)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Unknown municipality {code}") from None


@app.get("/api/geo/municipalities")
def boundaries() -> Response:
    """Municipal boundaries for the maps (GeoJSON), with the Canary Islands in an inset."""
    return Response(services.geojson_bytes(), media_type="application/geo+json",
                    headers={"Cache-Control": "public, max-age=86400"})


@app.get("/api/simulator/schema")
def simulator_schema() -> dict:
    """Inputs of the simulator with their labels, units, limits and defaults."""
    return services.simulator_schema()


@app.post("/api/simulate")
async def simulate(request: SimulationRequest) -> dict:
    """Simulate the data center in every municipality.

    Returns its yearly balance and design checks, the feasible municipalities, the recommended
    ranking, the map, and the outlook, checks and territorial impact at one municipality.
    Inputs left out keep their defaults; invalid ones answer 422 with an explanation.
    """
    async with simulation_gate():
        return await run_in_threadpool(
            services.run_simulation,
            request.center, request.assumptions, request.weights, request.suitability_weight, request.start_year,
            request.exclude_high_regulatory_risk, request.municipality, request.top,
        )


@app.get("/api/forecasts")
def forecast_catalog() -> dict:
    """The forecast variables with their scopes and the frequencies each scope offers."""
    return services.forecast_catalog()


@app.get("/api/forecasts/series")
def forecast_series(variable: str, scope: str = "ES", frequency: str = "year") -> dict:
    """One forecast with its history, 80 % and 95 % intervals and the backtest of every candidate method."""
    try:
        return services.forecast_series(variable, scope, frequency)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"No forecast for {variable}, {scope}, {frequency}") from None


INLINE_SCRIPT = re.compile(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", re.DOTALL)


def content_security_policy(html: str) -> str:
    """The Content-Security-Policy of a page: only its own files, and its inline scripts by hash.

    Every resource comes from the application itself. Inline scripts (the
    theme applied before the first paint, Swagger UI's start-up) are
    allowed by their SHA-256 hash, computed from the page served, so they
    can change without editing the policy. Styles may be inline because
    plotly.js and MapLibre inject theirs, and the maps run a worker from a
    blob URL.
    """
    hashes = " ".join(
        "'sha256-" + base64.b64encode(hashlib.sha256(script.encode("utf-8")).digest()).decode("ascii") + "'"
        for script in INLINE_SCRIPT.findall(html)
    )
    return "; ".join([
        "default-src 'self'",
        f"script-src 'self' {hashes}".strip(),
        "style-src 'self' 'unsafe-inline'",
        "img-src 'self' data: blob:",
        "font-src 'self'",
        "connect-src 'self'",
        "worker-src 'self' blob:",
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    ])


def html_page(html: str) -> HTMLResponse:
    """An HTML response with its Content-Security-Policy, revalidated on every visit."""
    return HTMLResponse(html, headers={"Content-Security-Policy": content_security_policy(html),
                                       "Cache-Control": "no-cache"})


@app.get("/api/docs", include_in_schema=False)
def api_docs() -> HTMLResponse:
    """The interactive API documentation (Swagger UI)."""
    # Swagger UI is served by the application itself, so the docs work offline.
    docs = get_swagger_ui_html(
        openapi_url=app.openapi_url,
        title="RackCast API",
        swagger_js_url=f"{SWAGGER_DIR}/swagger-ui-bundle.js",
        swagger_css_url=f"{SWAGGER_DIR}/swagger-ui.css",
        swagger_favicon_url="/static/brand/favicon.svg",
    )
    return html_page(bytes(docs.body).decode("utf-8"))


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> FileResponse:
    """The RackCast icon, for browsers that ask for /favicon.ico."""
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
def index() -> HTMLResponse:
    """The single-page application."""
    return html_page(page().read_text(encoding="utf-8"))


class SecurityHeaders:
    """Headers that harden every response: no MIME sniffing, no framing, no referrer leaks.

    The pages add their Content-Security-Policy themselves (``html_page``).
    A plain ASGI middleware, like ``StaticCacheHeaders``.
    """

    HEADERS: ClassVar[dict[str, str]] = {
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
        "Referrer-Policy": "same-origin",
        "Cross-Origin-Opener-Policy": "same-origin",
        "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=(), usb=()",
    }

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_headers(message: Message) -> None:
            """Add the security headers to the start of the response."""
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in self.HEADERS.items():
                    headers.setdefault(name, value)
            await send(message)

        await self.app(scope, receive, send_with_headers)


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
            """Set Cache-Control on successful responses: long for hashed files, revalidate for the rest."""
            if message["type"] == "http.response.start" and message["status"] == 200:
                MutableHeaders(scope=message)["Cache-Control"] = (
                    "public, max-age=31536000, immutable" if hashed else "no-cache"
                )
            await send(message)

        await self.app(scope, receive, send_with_cache_headers)


app.add_middleware(StaticCacheHeaders)
app.add_middleware(SecurityHeaders)


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
