"""Tests for the AEMET climate ETL, with files that mimic AEMET's formats."""

from __future__ import annotations

import gzip
import json
from datetime import date, timedelta
from itertools import pairwise
from pathlib import Path

import pandas as pd
import pytest

from etl import extract_aemet_climate as climate

# Two stations far apart, in the formats AEMET uses: DDMMSS coordinates
# with a hemisphere letter, and numbers with a decimal comma.
STATIONS = [
    {"indicativo": "5783", "nombre": "SEVILLA AEROPUERTO", "latitud": "372500N", "longitud": "055245W",
     "altitud": "34", "provincia": "SEVILLA", "indsinop": "08391"},
    {"indicativo": "2030", "nombre": "SORIA", "latitud": "414630N", "longitud": "022859W",
     "altitud": "1082", "provincia": "SORIA", "indsinop": "08148"},
]
YEARS = range(2024, 2026)


def _day(station: str, day: date, warm: bool) -> dict:
    summer = 6 <= day.month <= 8
    mean = (27.0 if summer else 16.0) if warm else (19.0 if summer else 7.0)
    maximum = mean + (11.0 if warm else 9.0)
    return {
        "fecha": day.isoformat(),
        "indicativo": station,
        "tmed": f"{mean:.1f}".replace(".", ","),
        "tmax": f"{maximum:.1f}".replace(".", ","),
        "hrMedia": "55" if warm else "70",
        "velmedia": "2,5" if warm else "3,5",
    }


def _write_raw(tmp_path: Path, skip_soria_after: date | None = None) -> tuple[Path, list[Path]]:
    stations_path = tmp_path / "stations.json"
    stations_path.write_text(json.dumps(STATIONS), encoding="utf-8")
    paths = []
    day = date(YEARS.start, 1, 1)
    end = date(YEARS.stop - 1, 12, 31)
    while day <= end:
        window_end = min(day + timedelta(days=14), end)
        records = []
        current = day
        while current <= window_end:
            records.append(_day("5783", current, warm=True))
            if skip_soria_after is None or current <= skip_soria_after:
                records.append(_day("2030", current, warm=False))
            current += timedelta(days=1)
        path = tmp_path / f"{day}_{window_end}.json.gz"
        path.write_bytes(gzip.compress(json.dumps(records).encode("utf-8")))
        paths.append(path)
        day = window_end + timedelta(days=1)
    return stations_path, paths


def _write_geography(tmp_path: Path) -> Path:
    path = tmp_path / "municipality_geography.parquet"
    pd.DataFrame(
        {
            "municipality_code": ["41091", "42173", "28079"],
            "latitude": [37.41667, 41.775, 40.4653],
            "longitude": [-5.87917, -2.48306, -3.6965],
            "area_km2": [140.8, 271.8, 605.0],
        }
    ).to_parquet(path, index=False)
    return path


@pytest.fixture(autouse=True)
def few_stations(monkeypatch: pytest.MonkeyPatch) -> None:
    """The fixtures have two stations instead of the ~900 of the real network."""
    monkeypatch.setattr(climate, "MIN_STATIONS_PER_YEAR", 1)


@pytest.mark.parametrize(
    ("value", "expected"),
    [("394924N", 39 + 49 / 60 + 24 / 3600), ("025309E", 2 + 53 / 60 + 9 / 3600), ("134125W", -(13 + 41 / 60 + 25 / 3600))],
)
def test_coordinates_are_converted_to_degrees(value: str, expected: float) -> None:
    assert climate._coordinate(value) == pytest.approx(expected)


def test_invalid_coordinate_is_rejected() -> None:
    with pytest.raises(ValueError):
        climate._coordinate("39.82N")


def test_daily_windows_cover_the_period_without_gaps() -> None:
    windows = climate.daily_windows()
    assert windows[0][0] == date(2016, 1, 1)
    assert windows[-1][1] == date(2025, 12, 31)
    assert all((end - start).days < climate.CHUNK_DAYS for start, end in windows)
    assert all(nxt[0] - prev[1] == timedelta(days=1) for prev, nxt in pairwise(windows))


def test_daily_values_are_cleaned(tmp_path: Path) -> None:
    records = [
        {"fecha": "2025-07-01", "indicativo": "5783", "tmed": "29,8", "tmax": "39,1", "hrMedia": "22", "velmedia": "4,2"},
        {"fecha": "2025-07-01", "indicativo": "5783", "tmed": "29,8", "tmax": "39,1", "hrMedia": "22", "velmedia": "4,2"},
        {"fecha": "2025-07-02", "indicativo": "5783", "tmed": "30,1", "tmax": "71,0", "hrMedia": "130"},
    ]
    path = tmp_path / "window.json.gz"
    path.write_bytes(gzip.compress(json.dumps(records).encode("utf-8")))
    daily = climate.read_daily([path])

    assert len(daily) == 2  # the duplicated station-day is dropped
    first, second = daily.iloc[0], daily.iloc[1]
    assert first["mean_temperature_c"] == pytest.approx(29.8)
    assert first["mean_wind_speed_ms"] == pytest.approx(4.2)
    assert pd.isna(second["max_temperature_c"])  # 71 °C is implausible
    assert pd.isna(second["relative_humidity_pct"])  # 130 % is impossible
    assert pd.isna(second["mean_wind_speed_ms"])  # the field was missing


def test_station_years_need_enough_valid_days(tmp_path: Path) -> None:
    _, paths = _write_raw(tmp_path, skip_soria_after=date(2025, 6, 30))
    summary = climate.station_years(climate.read_daily(paths)).set_index(["station_code", "year"])

    seville_2025 = summary.loc[("5783", 2025)]
    assert seville_2025["extreme_heat_days"] == 92  # every day of June, July and August
    assert seville_2025["max_temperature_c"] == pytest.approx(38.0)
    # Soria stopped reporting in July 2025: that year is incomplete and left empty.
    assert summary.loc[("2030", 2024), "mean_temperature_c"] == pytest.approx(10.0, abs=0.1)
    assert pd.isna(summary.loc[("2030", 2025), "mean_temperature_c"])


def test_transform_interpolates_every_municipality_and_year(tmp_path: Path) -> None:
    stations_path, paths = _write_raw(tmp_path)
    result = climate.transform(
        stations_path, paths, _write_geography(tmp_path), years=YEARS, check_reference_municipalities=False
    )
    result = result.set_index(["municipality_code", "year"])

    assert len(result) == 3 * len(YEARS)
    assert list(result.columns) == climate.OUTPUT_COLUMNS[2:]
    seville, soria, madrid = (result.loc[(code, 2024)] for code in ("41091", "42173", "28079"))
    assert seville["mean_temperature_c"] > madrid["mean_temperature_c"] > soria["mean_temperature_c"]
    assert seville["extreme_heat_days"] > 85
    assert soria["extreme_heat_days"] == 0


def test_validation_rejects_missing_years(tmp_path: Path) -> None:
    stations_path, paths = _write_raw(tmp_path)
    with pytest.raises(ValueError, match="expected years"):
        climate.transform(
            stations_path, paths, _write_geography(tmp_path), years=range(2023, 2026),
            check_reference_municipalities=False,
        )


def test_validation_checks_known_climate_contrasts() -> None:
    frame = pd.DataFrame(
        {
            "municipality_code": ["41091", "42173", "35016"],
            "year": [2025] * 3,
            "mean_temperature_c": [12.0, 11.0, 21.0],  # Seville barely warmer than Soria
            "max_temperature_c": [40.0, 35.0, 34.0],
            "relative_humidity_pct": [60.0, 65.0, 70.0],
            "extreme_heat_days": [50, 1, 0],
            "mean_wind_speed_ms": [2.5, 3.0, 5.0],
        }
    )
    with pytest.raises(ValueError, match="Seville"):
        climate.validate(frame, years=range(2025, 2026))


def test_missing_api_key_gives_clear_instructions(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(climate, "STATIONS_RAW_PATH", tmp_path / "stations.json")
    monkeypatch.setattr(climate, "DAILY_RAW_DIR", tmp_path / "daily")
    monkeypatch.delenv(climate.API_KEY_VARIABLE, raising=False)
    with pytest.raises(RuntimeError, match="AEMET_API_KEY"):
        climate.extract()


class _Response:
    def __init__(self, status: int, payload: dict | None = None, content: bytes = b"") -> None:
        self.status_code = status
        self._payload = payload
        self.content = content

    def json(self) -> dict:
        return self._payload

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise AssertionError(f"unexpected status {self.status_code}")


def test_client_follows_data_url_and_waits_on_usage_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(climate.time, "sleep", lambda seconds: None)
    answers = iter(
        [
            _Response(200, {"estado": 429, "descripcion": "limit"}),
            _Response(200, {"estado": 200, "datos": "https://opendata.aemet.es/opendata/sh/x"}),
            _Response(200, content='[{"nombre": "SÓLLER"}]'.encode("iso-8859-15")),
        ]
    )
    calls = []
    client = climate.AemetClient("secret")
    monkeypatch.setattr(client, "_get", lambda url, params=None: calls.append(url) or next(answers))

    assert json.loads(client.fetch("/endpoint")) == [{"nombre": "SÓLLER"}]
    assert calls[-1] == "https://opendata.aemet.es/opendata/sh/x"


def test_client_treats_no_data_as_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    client = climate.AemetClient("secret")
    monkeypatch.setattr(client, "_get", lambda url, params=None: _Response(200, {"estado": 404}))
    assert client.fetch("/endpoint") == "[]"


@pytest.mark.skipif(not climate.OUTPUT_PATH.exists(), reason="run the climate ETL first to test the real data")
def test_real_climate_table() -> None:
    frame = pd.read_parquet(climate.OUTPUT_PATH)
    assert sorted(frame["year"].unique()) == list(range(2016, 2026))
    assert frame["municipality_code"].nunique() > 8_100
    climate.validate(frame)
