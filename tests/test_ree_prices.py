"""Tests for the REE wholesale electricity price ETL."""

from __future__ import annotations

import json

import pytest

from etl import extract_ree_prices as prices

YEARS = range(2021, 2023)


def _answer(year: int, day_ahead: float, gas_cap: float | None = None, other: float = 0.0) -> dict:
    """A monthly API answer with the same values every month."""
    components = {
        "Mercados": {"Mercado diario": day_ahead, "Mercado intradiario (subastas MIBEL y continuo)": -0.02},
        "Servicios-ajuste": {"Restricciones técnicas PDBF": 1.5, "Servicios de ajuste": 2.4},
        "Servicios-pagos": {"Pagos por capacidad": 2.1},
    }
    if gas_cap is not None:
        components["Servicios-pagos"]["Mecanismo ajuste RD-L 10/2022"] = gas_cap
    total = day_ahead - 0.02 + 2.4 + 2.1 + (gas_cap or 0.0) + other
    components["Precio total"] = {"Precio total (€/MWh)": round(total, 2)}
    components["Energia"] = {"Energía de cierre (MWh)": 21_000_000.0}

    def values(value: float) -> list[dict]:
        return [{"value": value, "datetime": f"{year}-{month:02d}-01T00:00:00.000+01:00"} for month in range(1, 13)]

    return {
        "included": [
            {
                "attributes": {
                    "title": group,
                    "content": [{"attributes": {"title": title, "values": values(value)}} for title, value in series.items()],
                }
            }
            for group, series in components.items()
        ]
    }


def _write(tmp_path, answers: dict[int, dict]) -> None:
    for year, answer in answers.items():
        (tmp_path / f"ES_{year}_{year}_month.json").write_text(json.dumps(answer, ensure_ascii=False), encoding="utf-8")


def test_transform_adds_the_components_up(tmp_path) -> None:
    _write(tmp_path, {2021: _answer(2021, 110.0), 2022: _answer(2022, 165.0, gas_cap=30.0, other=0.5)})
    frame = prices.transform(tmp_path, YEARS)

    assert len(frame) == 24
    first = frame.iloc[0]
    assert first["final_price_eur_mwh"] == pytest.approx(114.48)
    # The gas price cap did not exist in 2021: zero, not missing.
    assert first["gas_cap_adjustment_eur_mwh"] == 0.0
    assert first["other_components_eur_mwh"] == pytest.approx(0.0)
    last = frame.iloc[-1]
    assert last["gas_cap_adjustment_eur_mwh"] == 30.0
    assert last["other_components_eur_mwh"] == pytest.approx(0.5)
    prices.validate(frame, YEARS)


def test_parse_answer_reads_every_series() -> None:
    rows = prices.parse_answer(_answer(2024, 60.0))
    assert len(rows) == 12 * 7
    assert set(prices.SERIES) - {"Mecanismo ajuste RD-L 10/2022"} <= set(rows["series"])


def test_validate_rejects_unexplained_components(tmp_path) -> None:
    _write(tmp_path, {2021: _answer(2021, 110.0, other=9.0), 2022: _answer(2022, 165.0, gas_cap=30.0)})
    with pytest.raises(ValueError, match="unexplained"):
        prices.validate(prices.transform(tmp_path, YEARS), YEARS)


def test_validate_requires_the_2022_crisis(tmp_path) -> None:
    _write(tmp_path, {2021: _answer(2021, 50.0), 2022: _answer(2022, 55.0)})
    with pytest.raises(ValueError, match="2022 mean price"):
        prices.validate(prices.transform(tmp_path, YEARS), YEARS)


def test_validate_rejects_missing_months(tmp_path) -> None:
    _write(tmp_path, {2021: _answer(2021, 110.0), 2022: _answer(2022, 165.0)})
    frame = prices.transform(tmp_path, YEARS).iloc[:-1]
    with pytest.raises(ValueError, match="complete months"):
        prices.validate(frame, YEARS)
