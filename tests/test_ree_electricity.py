"""Tests for the REE electricity ETL, with answers in the REData format."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from etl import extract_ree_electricity as ree


def _answer(series: dict[str, list[tuple[str, float]]]) -> dict:
    """An API answer as REData returns it: one ``included`` item per series."""
    return {
        "data": {"type": "Evolución", "id": "x"},
        "included": [
            {
                "type": title,
                "id": str(position),
                "attributes": {
                    "title": title,
                    "values": [
                        {"value": value, "percentage": 1, "datetime": f"{stamp}T00:00:00.000+01:00"}
                        for stamp, value in points
                    ],
                },
            }
            for position, (title, points) in enumerate(series.items())
        ],
    }


def _write_raw(raw_dir: Path, scale: float = 1.0) -> None:
    """Every file of the ETL. Each region demands 13.5 TWh a year; the nation 19 times that."""
    years = range(ree.FIRST_YEAR, ree.LAST_YEAR + 1)
    for region_code in ree.REE_REGIONS:
        # Aragón exports (generates twice its demand); the rest are balanced.
        generation = 27e6 if region_code == "02" else 13.5e6
        for start, end in ree.annual_windows():
            stamps = [f"{year}-01-01" for year in range(start, end + 1)]
            demand = _answer({"Demanda": [(stamp, 13.5e6) for stamp in stamps]})
            mix = _answer(
                {
                    "Renovable": [(stamp, 0.6 * generation) for stamp in stamps],
                    "No renovable": [(stamp, 0.4 * generation) for stamp in stamps],
                }
            )
            for widget, answer in [(ree.DEMAND_WIDGET, demand), (ree.GENERATION_WIDGET, mix)]:
                path = raw_dir / widget.replace("/", "_") / f"{region_code}_{start}_{end}_year.json"
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(answer), encoding="utf-8")
    regions = len(ree.REE_REGIONS)
    for year in years:
        stamps = [f"{year}-{month:02d}-01" for month in range(1, 13)]
        demand = _answer({"Demanda": [(stamp, scale * regions * 13.5e6 / 12) for stamp in stamps]})
        mix = _answer(
            {
                "Renovable": [(stamp, regions * 0.6 * 13.5e6 / 12) for stamp in stamps],
                "No renovable": [(stamp, regions * 0.4 * 13.5e6 / 12) for stamp in stamps],
            }
        )
        for widget, answer in [(ree.DEMAND_WIDGET, demand), (ree.GENERATION_WIDGET, mix)]:
            path = raw_dir / widget.replace("/", "_") / f"ES_{year}_{year}_month.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(answer), encoding="utf-8")


def test_every_region_has_an_ree_filter() -> None:
    from etl.reference import REGIONS

    assert set(ree.REE_REGIONS) == set(REGIONS)
    assert len({geo for geo in ree.REE_REGIONS.values()}) == len(REGIONS)


def test_annual_windows_cover_the_period() -> None:
    windows = ree.annual_windows(2015, 2025)
    assert windows[0][0] == 2015 and windows[-1][1] == 2025
    assert all(end - start < ree.ANNUAL_WINDOW_YEARS for start, end in windows)
    assert [start for start, _ in windows[1:]] == [end + 1 for _, end in windows[:-1]]


def test_parse_series_reads_dates_and_values() -> None:
    frame = ree.parse_series(_answer({"Demanda": [("2025-03-01", 123.5)]}))
    assert frame.to_dict("records") == [{"series": "Demanda", "year": 2025, "month": 3, "value_mwh": 123.5}]


def test_transform_builds_regional_and_monthly_tables(tmp_path: Path) -> None:
    _write_raw(tmp_path)
    regions, monthly = ree.transform(tmp_path)

    years = ree.LAST_YEAR - ree.FIRST_YEAR + 1
    assert len(regions) == 19 * years
    assert len(monthly) == 12 * years and set(monthly["scope_code"]) == {"ES"}
    aragon = regions[(regions["region_code"] == "02") & (regions["year"] == 2025)].iloc[0]
    assert aragon["generation_mwh"] == pytest.approx(27e6)
    assert aragon["renewable_share_pct"] == pytest.approx(60.0)
    assert aragon["generation_demand_ratio"] == pytest.approx(2.0)


def test_validation_rejects_regions_that_do_not_add_up(tmp_path: Path) -> None:
    _write_raw(tmp_path, scale=1.10)  # national demand 10 % above the regional sum
    with pytest.raises(ValueError, match="national total"):
        ree.transform(tmp_path)


def test_validation_rejects_missing_demand(tmp_path: Path) -> None:
    _write_raw(tmp_path)
    path = tmp_path / ree.DEMAND_WIDGET.replace("/", "_") / "ES_2020_2020_month.json"
    answer = json.loads(path.read_text(encoding="utf-8"))
    answer["included"][0]["attributes"]["values"] = answer["included"][0]["attributes"]["values"][:6]
    path.write_text(json.dumps(answer), encoding="utf-8")
    with pytest.raises(ValueError, match="missing values"):
        ree.transform(tmp_path)


def test_fetch_retries_when_ree_is_busy(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ree.time, "sleep", lambda seconds: None)

    class Response:
        def __init__(self, status: int, payload: dict) -> None:
            self.status_code, self._payload = status, payload

        @property
        def ok(self) -> bool:
            return self.status_code < 400

        def json(self) -> dict:
            return self._payload

    answers = iter(
        [
            Response(400, {"errors": [{"detail": "Los datos solicitados no están disponibles en este momento."}]}),
            Response(200, _answer({"Demanda": [("2025-01-01", 1.0)]})),
        ]
    )

    class Session:
        def get(self, url: str, params: dict, timeout: int) -> Response:
            return next(answers)

    answer = ree._fetch(Session(), ree.DEMAND_WIDGET, {})
    assert answer["included"][0]["attributes"]["title"] == "Demanda"


@pytest.mark.skipif(not ree.REGION_OUTPUT_PATH.exists(), reason="run the REE ETL first to test the real data")
def test_real_electricity_tables() -> None:
    regions = pd.read_parquet(ree.REGION_OUTPUT_PATH)
    monthly = pd.read_parquet(ree.MONTHLY_OUTPUT_PATH)
    ree.validate(regions, monthly)
    latest = regions[regions["year"] == ree.LAST_YEAR].set_index("region_code")
    # Madrid imports almost all its electricity; Castilla y León exports.
    assert latest.loc["13", "generation_demand_ratio"] < 0.2
    assert latest.loc["07", "generation_demand_ratio"] > 1.5


def test_absent_generation_series_counts_as_zero(tmp_path: Path) -> None:
    _write_raw(tmp_path)
    # Ceuta's first window has no renewable series at all.
    path = tmp_path / ree.GENERATION_WIDGET.replace("/", "_") / "18_2015_2017_year.json"
    answer = json.loads(path.read_text(encoding="utf-8"))
    answer["included"] = [item for item in answer["included"] if item["attributes"]["title"] != "Renovable"]
    path.write_text(json.dumps(answer), encoding="utf-8")

    regions, _ = ree.transform(tmp_path)
    ceuta = regions[(regions["region_code"] == "18") & (regions["year"] == 2015)].iloc[0]
    assert ceuta["renewable_share_pct"] == 0
