"""Tests for the INE population ETL."""

from __future__ import annotations

import math
from pathlib import Path

import pandas as pd
import pytest

from etl import extract_ine_population as population

# Same layout as the INE bulk CSV: semicolons, "." as thousands separator,
# empty values for years in which a municipality did not exist.
SAMPLE_CSV = """Municipios;Sexo;Periodo;Total
28079 Madrid;Total;2026;3.486.621
28079 Madrid;Total;2016;3.165.541
28079 Madrid;Hombres;2026;1.640.000
28079 Madrid;Mujeres;2026;1.846.621
44001 Ababuj;Total;2026;80
44001 Ababuj;Total;2016;76
99999 Dissolved;Total;2026;120
08905 New town;Total;2026;500
08905 New town;Total;2016;""
"""


@pytest.fixture()
def sample_csv(tmp_path: Path) -> Path:
    path = tmp_path / "population.csv"
    path.write_text(SAMPLE_CSV, encoding="utf-8")
    return path


def _transform(path: Path, codes: set[str] | None = None) -> pd.DataFrame:
    return population.transform(path, municipality_codes=codes, check_national_total=False)


def test_parses_thousands_separator_and_keeps_totals_only(sample_csv: Path) -> None:
    frame = _transform(sample_csv).set_index(["municipality_code", "year"])
    assert frame.loc[("28079", 2026), "population"] == 3_486_621
    # Only the "Total" rows are kept: one row per municipality and year.
    assert not frame.index.duplicated().any()


def test_drops_years_without_data(sample_csv: Path) -> None:
    frame = _transform(sample_csv)
    new_town = frame[frame["municipality_code"] == "08905"]
    assert list(new_town["year"]) == [2026]


def test_filters_codes_not_in_master_table(sample_csv: Path) -> None:
    frame = _transform(sample_csv, codes={"28079", "44001", "08905"})
    assert "99999" not in set(frame["municipality_code"])


def test_population_change_over_ten_years(sample_csv: Path) -> None:
    frame = _transform(sample_csv).set_index(["municipality_code", "year"])
    expected = round((3_486_621 - 3_165_541) / 3_165_541 * 100, 2)
    assert frame.loc[("28079", 2026), "population_change_pct"] == pytest.approx(expected)
    # No value ten years earlier: the change is unknown, not zero.
    assert math.isnan(frame.loc[("08905", 2026), "population_change_pct"])


def test_national_total_check_rejects_partial_data(sample_csv: Path) -> None:
    with pytest.raises(ValueError, match="national totals"):
        population.transform(sample_csv)


@pytest.mark.skipif(
    not population.OUTPUT_PATH.exists(), reason="run the population ETL first to test the real data"
)
def test_real_population_table() -> None:
    """Checks on the real INE data once the pipeline has been run."""
    frame = pd.read_parquet(population.OUTPUT_PATH)
    latest = frame[frame["year"] == frame["year"].max()]
    assert latest["municipality_code"].nunique() > 8_100
    assert population.NATIONAL_POPULATION_RANGE[0] < latest["population"].sum() < population.NATIONAL_POPULATION_RANGE[1]
    madrid = latest.set_index("municipality_code").loc["28079", "population"]
    assert madrid > 3_000_000
