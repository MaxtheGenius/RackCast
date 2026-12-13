"""Time series forecasts: how the context of a data center will evolve.

The simulator and the dashboard need to know how the variables that drive
a data center's operation will evolve over its first ten years:

=========================  ==========  =====================================
Variable                   Frequency   Scopes
=========================  ==========  =====================================
electricity_demand_mwh     month/year  Spain (monthly), Spain and the 19
                                       regions (yearly)
electricity_price_eur_mwh  month/year  Spain (wholesale final price)
renewable_share_pct        year        Spain (share of generation)
co2_intensity_t_per_mwh    year        The five electricity systems
                                       (peninsular, Balearic, Canary,
                                       Ceuta, Melilla)
population                 year        Spain and the 19 regions
=========================  ==========  =====================================

Method:

1. Every series is modeled on a scale where its changes are additive: the
   logarithm for quantities that grow by percentages (demand, price,
   population, carbon intensity) and the logit for shares, so forecasts
   never leave their valid range.
2. Several candidate methods compete. Monthly demand: seasonal naive (each
   month repeats last year), ETS (exponential smoothing) and SARIMA, both
   from statsmodels. Yearly series: naive, drift (the average yearly
   change continues), ETS and ARIMA. Within ETS and (S)ARIMA the
   specification (trend, damping, seasonality, orders) is chosen by AICc on
   the training data. (S)ARIMA fits with a moving-average coefficient that
   cannot be told apart from the invertibility boundary (its 95 %
   confidence interval reaches an absolute value of 1, or the estimate is
   0.98 or more) are discarded. Such a coefficient cancels the
   differencing: the model turns into a fixed trend line through the past
   decade, with intervals that barely widen, so a ten-year forecast would
   extrapolate the decade's average slope with false confidence. With only
   about ten yearly cycles this happens easily to seasonal MA terms. The
   electricity price is the exception: wholesale
   prices revert to the cost of the marginal technology instead of
   wandering without bound, so only mean-reverting models compete for it
   (the historical mean and a stationary SARIMA); a random walk would give
   ten-year intervals from almost zero to thousands of euros.
3. Rolling-origin backtesting picks the method: every candidate is trained
   on the data up to three past origins and forecasts the following years
   (24 months, or 3 years), which are then compared with what happened. The
   method with the lowest mean absolute percentage error (MAPE) is kept for
   the whole group of series, so one region does not get a method that
   only won by chance; the backtest also measures how often the 80 % and
   95 % intervals contained the actual value.
4. The kept method is refitted on the full history and simulated 1,000
   times. The intervals are the quantiles of the simulated paths, so they
   stay valid when months are added up into years. Point forecasts are
   medians: the back-transformed forecast for each month or year, and the
   median of the simulated totals (or means) for the years of a monthly
   series.
5. The regional forecasts are reconciled with the national one: each year
   they are scaled so that they add up to it (top-down proportional
   reconciliation), as the historical regional series do.

These are statistical extrapolations of the past decade, not policy
scenarios: they cannot anticipate a crisis such as 2022, or a new
interconnection. The intervals show how uncertain they are.

Outputs:
    ``data/processed/fact_forecast.parquet`` (one row per variable, scope
    and period) and ``data/processed/fact_forecast_accuracy.parquet`` (the
    backtest of every method); ``models/artifacts/forecast_metrics.json``.
Both tables are also replaced in the Data Warehouse.

Usage:
    python -m models.forecast
"""

from __future__ import annotations

import json
import warnings
import zlib
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from etl.config import PROCESSED_DIR, ROOT_DIR, WAREHOUSE_PATH
from etl.utils import get_logger, write_parquet

MODEL_VERSION = "forecast-1.0"
NATIONAL_SCOPE = "ES"
PENINSULAR_SYSTEM = "PEN"
# Regions with an electricity system of their own; the others share the
# peninsular system.
NON_PENINSULAR_SYSTEMS = ("04", "05", "18", "19")

HORIZON_YEARS = 10
SEASON_LENGTH = 12
N_PATHS = 1000
RANDOM_SEED = 20261208
INTERVALS = (80, 95)

# Rolling-origin backtest: train up to each origin, then forecast the
# following horizon. Origins are counted in years before the end of the data.
BACKTEST = {
    "month": {"origins_years_back": (4, 3, 2), "horizon": 24},
    "year": {"origins_years_back": (5, 4, 3), "horizon": 3},
}

# Specifications tried inside each statsmodels family (chosen by AICc).
ETS_SPECS = {
    "month": [
        {"trend": None, "damped_trend": False, "seasonal": "add"},
        {"trend": "add", "damped_trend": True, "seasonal": "add"},
        {"trend": None, "damped_trend": False, "seasonal": None},
        {"trend": "add", "damped_trend": True, "seasonal": None},
    ],
    "year": [
        {"trend": None, "damped_trend": False, "seasonal": None},
        {"trend": "add", "damped_trend": False, "seasonal": None},
        {"trend": "add", "damped_trend": True, "seasonal": None},
    ],
}
ARMA_ORDERS = [(p, q) for p in (0, 1) for q in (0, 1)]
# A moving-average coefficient this close to -1 or 1, or whose 95 %
# confidence interval reaches it, means the model is over-differenced (the
# MA term cancels a difference); such fits are skipped.
MAX_ABS_MA_COEFFICIENT = 0.98
MA_CONFIDENCE_Z = 1.96
SEASONAL_ARMA_ORDERS = [(p, q) for p in (0, 1) for q in (0, 1)]
# A moving-average coefficient this close to -1 or 1, or whose 95 %
# confidence interval reaches it, means the model is over-differenced (the
# MA term cancels a difference); such fits are skipped.
MAX_ABS_MA_COEFFICIENT = 0.98
MA_CONFIDENCE_Z = 1.96

FORECAST_OUTPUT_PATH = PROCESSED_DIR / "fact_forecast.parquet"
ACCURACY_OUTPUT_PATH = PROCESSED_DIR / "fact_forecast_accuracy.parquet"
ARTIFACTS_DIR = ROOT_DIR / "models" / "artifacts"

# Validation thresholds.
MAX_DEMAND_MAPE_PCT = 5.0  # monthly national demand, best method
MAX_FIRST_YEAR_CHANGE = {"electricity_demand_mwh": 0.15, "population": 0.05}

logger = get_logger("forecast")


class ForecastError(RuntimeError):
    """A method could not produce a forecast for a series."""


# --------------------------------------------------------------------------
# Series groups
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class SeriesGroup:
    """Series forecast with the same variable, frequency and method.

    ``reconcile_to`` names the group whose national yearly forecast the
    series of this group must add up to; ``aggregate`` says how a monthly
    forecast becomes a yearly one (``sum`` of flows, ``mean`` of prices).
    ``arima_structure`` chooses the SARIMA family: ``seasonal_drift``
    (seasonal differences and a drift, for series with a stable yearly
    pattern and a trend) or ``stationary`` (an ARMA around a constant
    mean, for mean-reverting series).
    """

    name: str
    variable: str
    frequency: str
    transform: str
    methods: tuple[str, ...]
    aggregate: str | None = None
    reconcile_to: str | None = None
    arima_structure: str = "seasonal_drift"
    description: str = field(default="", compare=False)


MONTHLY_METHODS = ("seasonal_naive", "ets", "sarima")
YEARLY_METHODS = ("naive", "drift", "ets", "arima")

GROUPS = [
    SeriesGroup(
        "electricity_demand_national",
        "electricity_demand_mwh",
        "month",
        "log",
        MONTHLY_METHODS,
        aggregate="sum",
        description="National electricity demand, month by month (REE)",
    ),
    SeriesGroup(
        "electricity_demand_regional",
        "electricity_demand_mwh",
        "year",
        "log",
        YEARLY_METHODS,
        reconcile_to="electricity_demand_national",
        description="Electricity demand of each region, reconciled with the national forecast",
    ),
    SeriesGroup(
        "electricity_price",
        "electricity_price_eur_mwh",
        "month",
        "log",
        ("mean", "sarima"),
        aggregate="mean",
        arima_structure="stationary",
        description="Final price of wholesale electricity, month by month (REE)",
    ),
    SeriesGroup(
        "renewable_share",
        "renewable_share_pct",
        "year",
        "logit",
        YEARLY_METHODS,
        description="Share of renewable generation in Spain",
    ),
    SeriesGroup(
        "co2_intensity",
        "co2_intensity_t_per_mwh",
        "year",
        "log",
        YEARLY_METHODS,
        description="Carbon intensity of each electricity system",
    ),
    SeriesGroup(
        "population_national",
        "population",
        "year",
        "log",
        YEARLY_METHODS,
        description="Population of Spain (municipal register)",
    ),
    SeriesGroup(
        "population_regional",
        "population",
        "year",
        "log",
        YEARLY_METHODS,
        reconcile_to="population_national",
        description="Population of each region, reconciled with the national forecast",
    ),
]
GROUP_BY_NAME = {group.name: group for group in GROUPS}


# --------------------------------------------------------------------------
# Input series
# --------------------------------------------------------------------------


def _yearly_index(years) -> pd.DatetimeIndex:
    return pd.to_datetime([f"{int(year)}-01-01" for year in years])


def _monthly_index(years, months) -> pd.DatetimeIndex:
    return pd.to_datetime([f"{int(year)}-{int(month):02d}-01" for year, month in zip(years, months, strict=True)])


def contiguous_years(frame: pd.DataFrame) -> pd.DataFrame:
    """The longest run of consecutive complete years that ends at the last year.

    The municipal register has gaps (there is no 1997), and a forecast
    method assumes evenly spaced observations.
    """
    frame = frame.dropna().sort_index()
    years = frame.index.year.to_numpy()
    start = len(years) - 1
    while start > 0 and years[start - 1] == years[start] - 1:
        start -= 1
    return frame.iloc[start:]


def prepare_series(tables: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    """The input series of each group: one column per scope, indexed by period.

    ``tables`` holds the warehouse tables (or the same columns from any
    other source): ``monthly`` (fact_electricity_monthly), ``regional``
    (fact_electricity_region), ``price`` (fact_electricity_price),
    ``emissions`` (fact_emissions_region) and ``population`` (region_code,
    year, population, summed from fact_demographics).
    """
    series: dict[str, pd.DataFrame] = {}

    monthly = tables["monthly"]
    monthly = monthly[monthly["scope_code"] == NATIONAL_SCOPE].sort_values(["year", "month"])
    index = _monthly_index(monthly["year"], monthly["month"])
    series["electricity_demand_national"] = pd.DataFrame({NATIONAL_SCOPE: monthly["demand_mwh"].to_numpy()}, index=index)

    regional = tables["regional"]
    demand = regional.pivot(index="year", columns="region_code", values="demand_mwh")
    demand.index = _yearly_index(demand.index)
    series["electricity_demand_regional"] = contiguous_years(demand)

    price = tables["price"].sort_values(["year", "month"])
    index = _monthly_index(price["year"], price["month"])
    series["electricity_price"] = pd.DataFrame({NATIONAL_SCOPE: price["final_price_eur_mwh"].to_numpy()}, index=index)

    generation = monthly.groupby("year")[["renewable_generation_mwh", "non_renewable_generation_mwh"]].sum()
    complete = monthly.groupby("year")["month"].nunique() == SEASON_LENGTH
    generation = generation[complete]
    share = 100 * generation["renewable_generation_mwh"] / generation.sum(axis=1)
    series["renewable_share"] = pd.DataFrame({NATIONAL_SCOPE: share.to_numpy()}, index=_yearly_index(share.index))

    emissions = tables["emissions"]
    systems = emissions.assign(
        system=np.where(emissions["region_code"].isin(NON_PENINSULAR_SYSTEMS), emissions["region_code"], PENINSULAR_SYSTEM)
    )
    # Every peninsular region carries the same system intensity.
    intensity = systems.groupby(["system", "year"])["system_co2_intensity_t_per_mwh"].mean().unstack("system")
    intensity.index = _yearly_index(intensity.index)
    series["co2_intensity"] = contiguous_years(intensity[[PENINSULAR_SYSTEM, *NON_PENINSULAR_SYSTEMS]])

    population = tables["population"].pivot(index="year", columns="region_code", values="population")
    population.index = _yearly_index(population.index)
    population = contiguous_years(population)
    series["population_regional"] = population
    series["population_national"] = pd.DataFrame({NATIONAL_SCOPE: population.sum(axis=1)}, index=population.index)
    return series


POPULATION_QUERY = """
SELECT m.region_code, d.year, SUM(d.population) AS population
FROM fact_demographics AS d
JOIN dim_municipality AS m USING (municipality_code)
WHERE d.population IS NOT NULL
GROUP BY m.region_code, d.year
"""


def load_tables(warehouse_path: Path = WAREHOUSE_PATH) -> dict[str, pd.DataFrame]:
    """The historical series, read from the warehouse file."""
    if not warehouse_path.exists():
        raise FileNotFoundError(f"{warehouse_path} not found. Run python -m etl.run_pipeline first.")
    import duckdb

    with duckdb.connect(str(warehouse_path), read_only=True) as connection:
        return {
            "monthly": connection.execute("SELECT * FROM fact_electricity_monthly").df(),
            "regional": connection.execute("SELECT * FROM fact_electricity_region").df(),
            "price": connection.execute("SELECT * FROM fact_electricity_price").df(),
            "emissions": connection.execute("SELECT * FROM fact_emissions_region").df(),
            "population": connection.execute(POPULATION_QUERY).df(),
        }


# --------------------------------------------------------------------------
# Transforms
# --------------------------------------------------------------------------


def to_model_scale(values: np.ndarray, transform: str) -> np.ndarray:
    """Values on the scale the models work on: log for positive series, logit for shares in percent.

    Raises ``ValueError`` when a value cannot be transformed.
    """
    values = np.asarray(values, dtype=float)
    if transform == "log":
        if (values <= 0).any():
            raise ValueError("the log transform needs positive values")
        return np.log(values)
    if transform == "logit":
        share = values / 100
        if ((share <= 0) | (share >= 1)).any():
            raise ValueError("the logit transform needs shares strictly between 0 and 100 %")
        return np.log(share / (1 - share))
    if transform == "none":
        return values
    raise ValueError(f"unknown transform {transform!r}")


def from_model_scale(values: np.ndarray, transform: str) -> np.ndarray:
    """The inverse of ``to_model_scale``: back from the model scale to the original units."""
    values = np.asarray(values, dtype=float)
    if transform == "log":
        return np.exp(values)
    if transform == "logit":
        return 100 / (1 + np.exp(-values))
    if transform == "none":
        return values
    raise ValueError(f"unknown transform {transform!r}")


# --------------------------------------------------------------------------
# Methods. Each returns the point forecast and N_PATHS simulated paths,
# both on the model scale.
# --------------------------------------------------------------------------


@dataclass
class MethodForecast:
    """A method's forecast of one series.

    ``point`` is the forecast, ``paths`` the simulated paths behind its
    intervals and ``specification`` the fitted model.
    """
    point: np.ndarray  # (horizon,)
    paths: np.ndarray  # (n_paths, horizon)
    specification: str


def _residual_sd(residuals: np.ndarray) -> float:
    residuals = residuals[np.isfinite(residuals)]
    if len(residuals) < 2:
        raise ForecastError("too few observations to estimate the error")
    return float(np.std(residuals, ddof=1))


def naive(y: np.ndarray, horizon: int, period: int, n_paths: int, rng: np.random.Generator) -> MethodForecast:
    """Random walk: the last value continues."""
    sigma = _residual_sd(np.diff(y))
    paths = y[-1] + np.cumsum(rng.normal(0, sigma, (n_paths, horizon)), axis=1)
    return MethodForecast(np.full(horizon, y[-1]), paths, "random walk")


def drift(y: np.ndarray, horizon: int, period: int, n_paths: int, rng: np.random.Generator) -> MethodForecast:
    """Random walk with drift: the average change continues.

    The paths also draw the drift itself from its sampling distribution, so
    the variance grows as h·σ²·(1 + h/(T-1)), the textbook interval.
    """
    if len(y) < 3:
        raise ForecastError("too few observations for the drift method")
    steps = np.diff(y)
    slope = steps.mean()
    sigma = _residual_sd(steps - slope)
    slopes = rng.normal(slope, sigma / np.sqrt(len(steps)), (n_paths, 1))
    paths = y[-1] + np.cumsum(slopes + rng.normal(0, sigma, (n_paths, horizon)), axis=1)
    return MethodForecast(y[-1] + slope * np.arange(1, horizon + 1), paths, "random walk with drift")


def mean(y: np.ndarray, horizon: int, period: int, n_paths: int, rng: np.random.Generator) -> MethodForecast:
    """Historical mean: every future value is a draw around the average.

    The paths also draw the mean itself from its sampling distribution.
    """
    sigma = _residual_sd(y - y.mean())
    centers = rng.normal(y.mean(), sigma / np.sqrt(len(y)), (n_paths, 1))
    paths = centers + rng.normal(0, sigma, (n_paths, horizon))
    return MethodForecast(np.full(horizon, y.mean()), paths, "historical mean")


def seasonal_naive(y: np.ndarray, horizon: int, period: int, n_paths: int, rng: np.random.Generator) -> MethodForecast:
    """Each period repeats the same period of the last season."""
    if len(y) < 2 * period:
        raise ForecastError("too few observations for the seasonal naive method")
    sigma = _residual_sd(y[period:] - y[:-period])
    history = np.tile(y[-period:], (n_paths, 1))
    paths = np.empty((n_paths, horizon))
    point = np.empty(horizon)
    last_season = y[-period:]
    for step in range(horizon):
        reference = history[:, step] if step < period else paths[:, step - period]
        paths[:, step] = reference + rng.normal(0, sigma, n_paths)
        point[step] = last_season[step % period]
    return MethodForecast(point, paths, "seasonal naive")


def _best_by_aicc(candidates):
    """Fit every (label, builder) candidate and keep the lowest finite AICc."""
    best, best_label, best_aicc = None, None, np.inf
    errors = []
    for label, build in candidates:
        try:
            # statsmodels warns about convergence on short series; the AICc
            # comparison and the backtest judge the result instead.
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                result = build()
            aicc = float(result.aicc)
        except Exception as error:  # noqa: BLE001 - a failed specification is skipped
            errors.append(f"{label}: {error}")
            continue
        if np.isfinite(aicc) and aicc < best_aicc:
            best, best_label, best_aicc = result, label, aicc
    if best is None:
        raise ForecastError("no specification could be fitted (" + "; ".join(errors[:3]) + ")")
    return best, best_label


def _simulate(result, horizon: int, n_paths: int, rng: np.random.Generator) -> np.ndarray:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        simulated = result.simulate(horizon, anchor="end", repetitions=n_paths, rng=rng)
    # (horizon, repetitions) or (horizon, 1, repetitions) depending on the model.
    paths = np.asarray(simulated, dtype=float).reshape(horizon, -1).T
    if paths.shape != (n_paths, horizon) or not np.isfinite(paths).all():
        raise ForecastError("the simulation returned invalid paths")
    return paths


def ets(y: np.ndarray, horizon: int, period: int, n_paths: int, rng: np.random.Generator) -> MethodForecast:
    """Exponential smoothing (ETS, additive errors on the model scale)."""
    from statsmodels.tsa.exponential_smoothing.ets import ETSModel

    frequency = "month" if period > 1 else "year"
    candidates = []
    for spec in ETS_SPECS[frequency]:
        if spec["seasonal"] and len(y) < 2 * period + 2:
            continue
        label = f"ETS(A,{'Ad' if spec['damped_trend'] else ('A' if spec['trend'] else 'N')},{'A' if spec['seasonal'] else 'N'})"

        def build(spec=spec):
            """Fit this ETS specification to the series."""
            model = ETSModel(
                y,
                error="add",
                trend=spec["trend"],
                damped_trend=spec["damped_trend"],
                seasonal=spec["seasonal"],
                seasonal_periods=period if spec["seasonal"] else None,
            )
            return model.fit(disp=False)

        candidates.append((label, build))
    result, label = _best_by_aicc(candidates)
    point = np.asarray(result.forecast(horizon), dtype=float)
    return MethodForecast(point, _simulate(result, horizon, n_paths, rng), label)


def check_invertible_ma(
    params, standard_errors, names, limit: float = MAX_ABS_MA_COEFFICIENT, z: float = MA_CONFIDENCE_Z
) -> None:
    """Raise ``ForecastError`` if a moving-average coefficient may be at the
    invertibility boundary.

    ``names`` are statsmodels' parameter names: regular MA terms are called
    ``ma.L<k>`` and seasonal ones ``ma.S.L<k>``. A coefficient is rejected
    when its estimate reaches ``limit``, when its ``z``-standard-error
    confidence interval reaches an absolute value of 1, or when its standard
    error cannot be computed (which statsmodels reports at the boundary).
    Such a coefficient cancels a (seasonal) difference, so the fit is
    skipped and the next specification by AICc is used instead.
    """
    values = np.asarray(params, dtype=float)
    errors = np.asarray(standard_errors, dtype=float)
    for name, value, error in zip(names, values, errors):
        if not name.startswith("ma."):
            continue
        if abs(value) >= limit or not np.isfinite(error) or abs(value) + z * error >= 1:
            raise ForecastError(
                f"{name} = {value:.3f} (standard error {error:.3f}) may be at the invertibility "
                "boundary (over-differenced)"
            )


def _arima_candidates(y: np.ndarray, period: int, structure: str):
    from statsmodels.tsa.statespace.sarimax import SARIMAX

    candidates = []
    if period > 1:
        for (p, q) in ARMA_ORDERS:
            for (sp, sq) in SEASONAL_ARMA_ORDERS:
                if structure == "seasonal_drift":
                    # The constant of the seasonally differenced series is
                    # the yearly growth.
                    order, seasonal = (p, 0, q), (sp, 1, sq, period)
                    label = f"SARIMA{order}{seasonal[:3]}[{period}] with drift"
                elif structure == "stationary":
                    # At least one autoregressive term, so the series
                    # returns gradually to its mean.
                    order, seasonal = (p + 1, 0, q), (sp, 0, sq, period)
                    label = f"SARIMA{order}{seasonal[:3]}[{period}] with mean"
                else:
                    raise ValueError(f"unknown ARIMA structure {structure!r}")
                candidates.append((label, order, seasonal, "c"))
    else:
        for (p, q) in ARMA_ORDERS:
            candidates.append((f"ARIMA({p},1,{q}) with drift", (p, 1, q), (0, 0, 0, 0), "c"))

    def builder(order, seasonal, trend):
        """A function that fits this (S)ARIMA specification (one closure per candidate)."""
        def build():
            """Fit the specification and reject a non-invertible moving-average term."""
            result = SARIMAX(y, order=order, seasonal_order=seasonal, trend=trend).fit(disp=False)
            check_invertible_ma(result.params, result.bse, result.model.param_names)
            return result

        return build

    return [(label, builder(order, seasonal, trend)) for label, order, seasonal, trend in candidates]


def _arima(
    y: np.ndarray,
    horizon: int,
    period: int,
    n_paths: int,
    rng: np.random.Generator,
    structure: str = "seasonal_drift",
) -> MethodForecast:
    """(Seasonal) ARIMA; the orders are chosen by AICc."""
    result, label = _best_by_aicc(_arima_candidates(y, period, structure))
    point = np.asarray(result.forecast(horizon), dtype=float)
    return MethodForecast(point, _simulate(result, horizon, n_paths, rng), label)


METHODS = {
    "mean": mean,
    "naive": naive,
    "drift": drift,
    "seasonal_naive": seasonal_naive,
    "ets": ets,
    "sarima": _arima,
    "arima": _arima,
}
# Methods that need statsmodels (skipped with a warning if it is missing).
STATSMODELS_METHODS = {"ets", "sarima", "arima"}


def forecast_series(
    y: np.ndarray, method: str, horizon: int, group: SeriesGroup, rng: np.random.Generator, n_paths: int = N_PATHS
) -> MethodForecast:
    """Forecast one series (on the model scale) with one method."""
    period = SEASON_LENGTH if group.frequency == "month" else 1
    function = METHODS[method]
    if method in ("sarima", "arima"):
        forecast = function(y, horizon, period, n_paths, rng, structure=group.arima_structure)
    else:
        forecast = function(y, horizon, period, n_paths, rng)
    if not np.isfinite(forecast.point).all():
        raise ForecastError(f"{method} returned a non-finite forecast")
    return forecast


def _rng(*key) -> np.random.Generator:
    """A generator seeded by the key, so every run gives the same paths."""
    return np.random.default_rng([RANDOM_SEED, zlib.crc32("|".join(map(str, key)).encode())])


def _quantiles(paths: np.ndarray) -> dict[str, np.ndarray]:
    bounds = {}
    for level in INTERVALS:
        tail = (100 - level) / 2
        bounds[f"lower_{level}"] = np.percentile(paths, tail, axis=0)
        bounds[f"upper_{level}"] = np.percentile(paths, 100 - tail, axis=0)
    return bounds


# --------------------------------------------------------------------------
# Backtest and selection
# --------------------------------------------------------------------------


def backtest(group: SeriesGroup, frame: pd.DataFrame, methods: tuple[str, ...] | None = None) -> pd.DataFrame:
    """Errors of every method at every origin, horizon and scope.

    Returns one row per method with its MAPE, the coverage of its
    intervals and the number of forecasts compared; a method that fails on
    any series of the group is reported with ``failed`` set.
    """
    settings = BACKTEST[group.frequency]
    steps_per_year = SEASON_LENGTH if group.frequency == "month" else 1
    rows = []
    for method in methods or group.methods:
        errors, inside = [], {level: [] for level in INTERVALS}
        failure = None
        for scope in frame.columns:
            actual = frame[scope].to_numpy(dtype=float)
            y = to_model_scale(actual, group.transform)
            for years_back in settings["origins_years_back"]:
                n_train = len(y) - years_back * steps_per_year
                horizon = min(settings["horizon"], len(y) - n_train)
                if n_train < 3 or horizon < 1:
                    continue
                try:
                    forecast = forecast_series(y[:n_train], method, horizon, group, _rng(group.name, scope, method, n_train))
                except Exception as error:  # noqa: BLE001 - recorded as a failed method
                    failure = f"{scope}, origin {n_train}: {error}"
                    break
                truth = actual[n_train : n_train + horizon]
                predicted = from_model_scale(forecast.point, group.transform)
                errors.extend(np.abs(predicted - truth) / np.abs(truth) * 100)
                paths = from_model_scale(forecast.paths, group.transform)
                for level, bounds in zip(INTERVALS, _interval_pairs(_quantiles(paths)), strict=True):
                    lower, upper = bounds
                    inside[level].extend((truth >= lower) & (truth <= upper))
            if failure:
                break
        rows.append(
            {
                "series_group": group.name,
                "variable": group.variable,
                "frequency": group.frequency,
                "method": method,
                "mape_pct": float(np.mean(errors)) if errors and not failure else np.nan,
                **{
                    f"coverage_{level}_pct": float(np.mean(inside[level]) * 100) if inside[level] and not failure else np.nan
                    for level in INTERVALS
                },
                "forecasts": 0 if failure else len(errors),
                "failed": failure,
            }
        )
    return pd.DataFrame(rows)


def _interval_pairs(bounds: dict[str, np.ndarray]):
    return [(bounds[f"lower_{level}"], bounds[f"upper_{level}"]) for level in INTERVALS]


def select_method(scores: pd.DataFrame) -> str:
    """The method with the lowest backtest MAPE (the first one listed on a tie)."""
    valid = scores[scores["mape_pct"].notna()]
    if valid.empty:
        raise ForecastError(f"every method failed for {scores['series_group'].iloc[0]}")
    return str(valid.loc[valid["mape_pct"].idxmin(), "method"])


def available_methods(group: SeriesGroup) -> tuple[str, ...]:
    """The group's methods, without the statsmodels ones if it is missing."""
    try:
        import statsmodels  # noqa: F401
    except ImportError:
        logger.warning("statsmodels is not installed: %s is forecast with the baseline methods only", group.name)
        return tuple(method for method in group.methods if method not in STATSMODELS_METHODS)
    return group.methods


# --------------------------------------------------------------------------
# Final forecasts
# --------------------------------------------------------------------------


def _future_periods(last: pd.Timestamp, frequency: str, horizon: int) -> pd.DatetimeIndex:
    offset = pd.DateOffset(months=1) if frequency == "month" else pd.DateOffset(years=1)
    return pd.date_range(last + offset, periods=horizon, freq="MS" if frequency == "month" else "YS")


def _rows(group, scope, method, specification, periods, frequency, point, paths) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "variable": group.variable,
            "scope_code": scope,
            "frequency": frequency,
            "period": periods,
            "model_version": MODEL_VERSION,
            "method": method,
            "specification": specification,
            "value": point,
            **_quantiles(paths),
        }
    )


def forecast_group(group: SeriesGroup, frame: pd.DataFrame, method: str) -> pd.DataFrame:
    """Forecast every scope of the group with the chosen method.

    Monthly groups also get their yearly totals (or means), computed from
    the simulated paths so the yearly intervals are consistent.
    """
    steps = HORIZON_YEARS * (SEASON_LENGTH if group.frequency == "month" else 1)
    periods = _future_periods(frame.index[-1], group.frequency, steps)
    frames = []
    for scope in frame.columns:
        y = to_model_scale(frame[scope].to_numpy(dtype=float), group.transform)
        forecast = forecast_series(y, method, steps, group, _rng(group.name, scope, method, "final"))
        point = from_model_scale(forecast.point, group.transform)
        paths = from_model_scale(forecast.paths, group.transform)
        frames.append(_rows(group, scope, method, forecast.specification, periods, group.frequency, point, paths))
        if group.aggregate:
            if frame.index[-1].month != SEASON_LENGTH:
                raise ValueError(f"{group.name} must end in December to add up whole years")
            combine = np.sum if group.aggregate == "sum" else np.mean
            years = periods.year.to_numpy()
            yearly_periods = _yearly_index(np.unique(years))
            year_paths = np.column_stack([combine(paths[:, years == year], axis=1) for year in np.unique(years)])
            # The median of the simulated yearly values, like the monthly
            # point forecast (the back-transformed forecast is a median too).
            # Adding up monthly medians would understate a skewed series.
            year_point = np.median(year_paths, axis=0)
            frames.append(_rows(group, scope, method, forecast.specification, yearly_periods, "year", year_point, year_paths))
    return pd.concat(frames, ignore_index=True)


VALUE_COLUMNS = ["value", "lower_80", "upper_80", "lower_95", "upper_95"]


def reconcile(regional: pd.DataFrame, national: pd.DataFrame) -> pd.DataFrame:
    """Scale the regional forecasts so that every year they add up to the national one.

    The point forecasts and the bounds are multiplied by the same factor,
    which keeps each region's share and the relative width of its interval.
    """
    national_yearly = national[(national["frequency"] == "year") & (national["scope_code"] == NATIONAL_SCOPE)]
    target = national_yearly.set_index("period")["value"]
    total = regional.groupby("period")["value"].sum()
    missing = total.index.difference(target.index)
    if len(missing):
        raise ValueError(f"no national forecast for {list(missing.year)}")
    factor = (target / total).reindex(regional["period"]).to_numpy()
    reconciled = regional.copy()
    reconciled[VALUE_COLUMNS] = reconciled[VALUE_COLUMNS].mul(factor, axis=0)
    return reconciled


def build_forecasts(series: dict[str, pd.DataFrame], groups: list[SeriesGroup] = GROUPS) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Backtest, select and forecast every group.

    Returns the forecast table and the accuracy table.
    """
    forecasts: dict[str, pd.DataFrame] = {}
    accuracy = []
    for group in groups:
        frame = series[group.name]
        methods = available_methods(group)
        logger.info("Backtesting %s: %d series, methods %s", group.name, frame.shape[1], ", ".join(methods))
        scores = backtest(group, frame, methods)
        method = select_method(scores)
        scores["selected"] = scores["method"] == method
        accuracy.append(scores)
        best = scores[scores["selected"]].iloc[0]
        logger.info(
            "%s: %s selected (backtest MAPE %.2f %%, 95 %% interval coverage %.0f %%, %d forecasts)",
            group.name,
            method,
            best["mape_pct"],
            best["coverage_95_pct"],
            best["forecasts"],
        )
        for failed in scores[scores["failed"].notna()].itertuples():
            logger.warning("%s: %s failed in the backtest (%s)", group.name, failed.method, failed.failed)
        result = forecast_group(group, frame, method)
        if group.reconcile_to:
            result = reconcile(result, forecasts[group.reconcile_to])
        forecasts[group.name] = result

    table = pd.concat(forecasts.values(), ignore_index=True)
    # Shares stay in range after the transform; round to sensible precision.
    table[VALUE_COLUMNS] = table[VALUE_COLUMNS].round(6)
    table["period"] = pd.to_datetime(table["period"]).dt.date
    accuracy_table = pd.concat(accuracy, ignore_index=True)
    accuracy_table["model_version"] = MODEL_VERSION
    accuracy_table = accuracy_table.drop(columns="failed")
    return table, accuracy_table


# --------------------------------------------------------------------------
# Validation, outputs
# --------------------------------------------------------------------------


def validate(table: pd.DataFrame, accuracy: pd.DataFrame, series: dict[str, pd.DataFrame]) -> None:
    """Raise ``ValueError`` unless the forecasts are complete and consistent.

    Every series must cover the horizon at each frequency, the intervals must contain the forecast,
    nothing may be negative, shares must stay within 0-100 %, the regions must add up to Spain, the
    first forecast year must stay close to the last observed one, and the national demand must be
    forecast by a working statistical model within ``MAX_DEMAND_MAPE_PCT``.
    """
    errors = []

    for group in GROUPS:
        expected_scopes = set(series[group.name].columns)
        rows = table[(table["variable"] == group.variable) & table["scope_code"].isin(expected_scopes)]
        for frequency in {group.frequency, "year" if group.aggregate else group.frequency}:
            steps = HORIZON_YEARS * (SEASON_LENGTH if frequency == "month" else 1)
            counts = rows[rows["frequency"] == frequency].groupby("scope_code").size()
            if set(counts.index) != expected_scopes or (counts != steps).any():
                errors.append(f"{group.name}: {frequency} forecasts incomplete")

    ordered = (
        (table["lower_95"] <= table["lower_80"] + 1e-9)
        & (table["lower_80"] <= table["value"] + 1e-9)
        & (table["value"] <= table["upper_80"] + 1e-9)
        & (table["upper_80"] <= table["upper_95"] + 1e-9)
    )
    if not ordered.all():
        errors.append(f"{int((~ordered).sum())} rows with intervals that do not contain the forecast")
    if (table[VALUE_COLUMNS] < 0).any().any():
        errors.append("negative forecasts")
    shares = table[table["variable"] == "renewable_share_pct"]
    if not shares[VALUE_COLUMNS].stack().between(0, 100).all():
        errors.append("renewable shares outside 0-100 %")

    for group in GROUPS:
        if not group.reconcile_to:
            continue
        yearly = table[(table["variable"] == group.variable) & (table["frequency"] == "year")]
        regions = yearly[yearly["scope_code"] != NATIONAL_SCOPE].groupby("period")["value"].sum()
        national = yearly[yearly["scope_code"] == NATIONAL_SCOPE].set_index("period")["value"]
        gap = (regions / national.reindex(regions.index) - 1).abs().max()
        if not gap < 1e-6:
            errors.append(f"{group.name} does not add up to the national forecast (gap {gap:.2e})")

    for variable, limit in MAX_FIRST_YEAR_CHANGE.items():
        group = next(g for g in GROUPS if g.variable == variable and g.reconcile_to is None)
        history = series[group.name][NATIONAL_SCOPE]
        last_year = history.index[-1].year
        observed = history[history.index.year == last_year]
        observed = observed.sum() if group.aggregate == "sum" else observed.mean()
        first = table[
            (table["variable"] == variable) & (table["scope_code"] == NATIONAL_SCOPE) & (table["frequency"] == "year")
        ].sort_values("period")["value"].iloc[0]
        if abs(first / observed - 1) > limit:
            errors.append(f"{variable}: first forecast year {first:,.0f} versus {observed:,.0f} observed")

    demand = accuracy[(accuracy["series_group"] == "electricity_demand_national")]
    statistical = demand[demand["method"].isin(STATSMODELS_METHODS)]
    if not statistical.empty and statistical["mape_pct"].isna().all():
        errors.append("every statsmodels method failed on the national demand")
    best = demand.loc[demand["selected"], "mape_pct"].iloc[0]
    if best > MAX_DEMAND_MAPE_PCT:
        errors.append(f"national demand backtest MAPE {best:.1f} % over {MAX_DEMAND_MAPE_PCT} %")

    if errors:
        raise ValueError("Forecast validation failed: " + "; ".join(errors))
    logger.info("Validation passed: %d forecasts for %d series groups", len(table), len(GROUPS))


def summary(table: pd.DataFrame, accuracy: pd.DataFrame) -> dict:
    """The headline numbers, for the log and the metrics file."""
    national = table[(table["scope_code"].isin([NATIONAL_SCOPE, PENINSULAR_SYSTEM])) & (table["frequency"] == "year")]
    headline = {}
    for variable, rows in national.groupby("variable"):
        rows = rows.sort_values("period")
        last = rows.iloc[-1]
        headline[variable] = {
            "scope": last["scope_code"],
            "method": last["method"],
            "specification": last["specification"],
            "first_year": {"year": rows.iloc[0]["period"].year, "value": rows.iloc[0]["value"]},
            "last_year": {
                "year": last["period"].year,
                "value": last["value"],
                "interval_95": [last["lower_95"], last["upper_95"]],
            },
        }
    return {
        "model_version": MODEL_VERSION,
        "horizon_years": HORIZON_YEARS,
        "paths": N_PATHS,
        "backtest": BACKTEST,
        "groups": {group.name: group.description for group in GROUPS},
        "selected": accuracy[accuracy["selected"]][["series_group", "method", "mape_pct", "coverage_80_pct", "coverage_95_pct"]]
        .round(3)
        .to_dict(orient="records"),
        "headline": headline,
    }


def save_artifacts(report: dict, accuracy: pd.DataFrame) -> None:
    """Write the forecast metrics (JSON) and the backtest of every method (CSV) to ``models/artifacts``."""
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    (ARTIFACTS_DIR / "forecast_metrics.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False, default=str), encoding="utf-8"
    )
    accuracy.to_csv(ARTIFACTS_DIR / "forecast_backtest.csv", index=False)
    logger.info("Saved the forecast metrics to %s", ARTIFACTS_DIR)


def load_into_warehouse(table: pd.DataFrame, accuracy: pd.DataFrame, warehouse_path: Path = WAREHOUSE_PATH) -> None:
    """Replace this model version's rows in the warehouse tables."""
    import duckdb

    from warehouse.build_warehouse import load_fact_table

    with duckdb.connect(str(warehouse_path)) as connection:
        for name, frame in (("fact_forecast", table), ("fact_forecast_accuracy", accuracy)):
            connection.execute(f"DELETE FROM {name} WHERE model_version = ?", [MODEL_VERSION])
            load_fact_table(connection, name, frame, source=name)


def run(warehouse_path: Path = WAREHOUSE_PATH) -> pd.DataFrame:
    """Forecast every series group, validate the result and store it.

    Reads the observed series from the warehouse, selects a method per group by backtesting, writes
    the forecasts and the backtest to the processed zone and the warehouse, and logs the headlines.
    Returns the forecast table.
    """
    series = prepare_series(load_tables(warehouse_path))
    table, accuracy = build_forecasts(series)
    validate(table, accuracy, series)
    write_parquet(table, FORECAST_OUTPUT_PATH)
    write_parquet(accuracy, ACCURACY_OUTPUT_PATH)
    report = summary(table, accuracy)
    save_artifacts(report, accuracy)
    load_into_warehouse(table, accuracy, warehouse_path)
    for variable, item in report["headline"].items():
        logger.info(
            "%s (%s): %s in %d, %s in %d (95 %% interval %s-%s)",
            variable,
            item["scope"],
            f"{item['first_year']['value']:,.3f}",
            item["first_year"]["year"],
            f"{item['last_year']['value']:,.3f}",
            item["last_year"]["year"],
            f"{item['last_year']['interval_95'][0]:,.3f}",
            f"{item['last_year']['interval_95'][1]:,.3f}",
        )
    return table


if __name__ == "__main__":
    run()
