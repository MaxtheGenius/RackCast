"""Tests for the socioeconomic, population structure and unemployment ETLs."""

from __future__ import annotations

import gzip
from pathlib import Path

import pandas as pd
import pytest

from etl import extract_ine_population_structure as structure
from etl import extract_ine_socioeconomic as socioeconomic
from etl import extract_sepe_unemployment as sepe
from etl import utils

MASTER = {"28079", "08019"}


def _write_gzip(path: Path, lines: list[str]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8") as file:
        file.write("\n".join(lines) + "\n")
    return path


# --------------------------------------------------------------------------
# Shared helpers
# --------------------------------------------------------------------------


def test_parse_spanish_number() -> None:
    values = utils.parse_spanish_number(pd.Series(["17.698", "44,5", "1.234,5", "..", "<5", "", "-"]))
    assert values[:3].tolist() == [17698.0, 44.5, 1234.5]
    assert values[3:].isna().all()


class _FakeResponse:
    def __init__(self, lines: list[bytes]) -> None:
        self._lines = lines

    def __enter__(self):
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def raise_for_status(self) -> None:
        return None

    def iter_lines(self):
        return iter(self._lines)


def test_download_filtered_lines_keeps_header_and_matches(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lines = ["Municipios;Distritos;Secciones;Indicador;Periodo;Total", "28079 Madrid;;;Renta;2024;20.000",
             "28079 Madrid;2807901;;Renta;2024;25.000", "28079 Madrid;2807901;2807901001;Renta;2024;30.000"]
    monkeypatch.setattr(utils.requests, "get", lambda *args, **kwargs: _FakeResponse([(line + "\r").encode() for line in lines]))
    path = utils.download_filtered_lines("https://example.org/x.csv", tmp_path / "x.csv.gz",
                                         lambda line: bool(socioeconomic.ADRH_MUNICIPAL_ROW.match(line)))
    with gzip.open(path, "rt", encoding="utf-8") as file:
        assert file.read().splitlines() == lines[:2]


# --------------------------------------------------------------------------
# Income and companies
# --------------------------------------------------------------------------


def _socioeconomic_inputs(tmp_path: Path) -> tuple[Path, Path]:
    income = _write_gzip(tmp_path / "income.csv.gz", [
        "Municipios;Distritos;Secciones;Indicadores de renta media;Periodo;Total",
        "28079 Madrid;;;Renta neta media por persona;2024;20.500",
        "28079 Madrid;;;Renta bruta media por persona;2024;26.100",
        "28079 Madrid;;;Renta neta media por hogar;2024;52.000",
        "28079 Madrid;;;Mediana de la renta por unidad de consumo;2024;24.300",
        "28079 Madrid;;;Media de la renta por unidad de consumo;2024;30.000",  # not kept
        "08019 Barcelona;;;Renta neta media por persona;2024;19.800",
        "08019 Barcelona;;;Renta bruta media por persona;2024;\"\"",
        "15026 Cesuras;;;Renta neta media por persona;2024;12.000",  # merged municipality
    ])
    companies = _write_gzip(tmp_path / "companies.csv.gz", [
        "Totales Territoriales;Provincias;Municipios;Grupos CNAE;Periodo;Total",
        "Total Nacional;28 Madrid;28079 Madrid;Total;2025;340.000",
        "Total Nacional;28 Madrid;28079 Madrid;Industria;2025;8.000",
        "Total Nacional;28 Madrid;28079 Madrid;J Información y comunicaciones;2025;15.000",
        "Total Nacional;08 Barcelona;08019 Barcelona;Total;2025;200.000",
        "Total Nacional;08 Barcelona;08019 Barcelona;Industria;2025;.",  # hidden by INE
    ])
    return income, companies


def test_socioeconomic_transform(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(socioeconomic, "MIN_MUNICIPALITIES", 1)
    monkeypatch.setattr(socioeconomic, "MIN_COMPANY_MUNICIPALITIES", 1)
    monkeypatch.setattr(socioeconomic, "MEDIAN_INCOME_RANGE", (10_000, 30_000))
    result = socioeconomic.transform(*_socioeconomic_inputs(tmp_path), master_codes=MASTER).set_index(["municipality_code", "year"])
    madrid = result.loc[("28079", 2024)]
    assert madrid["net_income_per_person_eur"] == 20_500 and madrid["gross_income_per_person_eur"] == 26_100
    assert madrid["median_income_per_unit_eur"] == 24_300
    assert pd.isna(result.loc[("08019", 2024), "gross_income_per_person_eur"])
    assert result.loc[("28079", 2025), "ict_companies"] == 15_000
    assert ("15026", 2024) not in result.index
    assert pd.isna(result.loc[("08019", 2025), "industry_companies"])


def test_socioeconomic_validation_rejects_sector_above_total(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(socioeconomic, "MIN_MUNICIPALITIES", 1)
    monkeypatch.setattr(socioeconomic, "MIN_COMPANY_MUNICIPALITIES", 1)
    monkeypatch.setattr(socioeconomic, "MEDIAN_INCOME_RANGE", (10_000, 30_000))
    frame = socioeconomic.transform(*_socioeconomic_inputs(tmp_path), master_codes=MASTER)
    frame.loc[frame["companies"].notna(), "ict_companies"] = 10**7
    with pytest.raises(ValueError, match="more companies in a sector"):
        socioeconomic.validate(frame)


# --------------------------------------------------------------------------
# Population structure and education
# --------------------------------------------------------------------------


def test_population_structure_and_education(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(structure, "MIN_MUNICIPALITIES", 1)
    structure_path = _write_gzip(tmp_path / "structure.csv.gz", [
        "Municipios;Distritos;Secciones;Indicadores demográficos;Periodo;Total",
        "28079 Madrid;;;Edad media de la población;2024;44,1",
        "28079 Madrid;;;Porcentaje de población menor de 18 años;2024;15,2",
        "28079 Madrid;;;Porcentaje de población de 65 y más años;2024;20,8",
        "28079 Madrid;;;Tamaño medio del hogar;2024;2,5",
        "28079 Madrid;;;Porcentaje de hogares unipersonales;2024;30,1",
        "28079 Madrid;;;Población;2024;3.400.000",  # not kept
    ])
    education_path = tmp_path / "education.csv"
    education_rows = [
        "Nacionalidad (española/extranjera);Total Nacional;Municipios;Sexo;Nivel de estudios (grado);Unidades de medida;Total",
        "TOTAL;Total Nacional;;Ambos sexos;TOTAL;Personas;47.400.798",
        "TOTAL;Total Nacional;28079 Madrid;Ambos sexos;TOTAL;Personas;1.000",
        "TOTAL;Total Nacional;28079 Madrid;Ambos sexos;No aplicable (menor de 15 años);Personas;100",
        "TOTAL;Total Nacional;28079 Madrid;Ambos sexos;Educación primaria e inferior;Personas;90",
        "TOTAL;Total Nacional;28079 Madrid;Ambos sexos;Primera etapa de Educación Secundaria y similar;Personas;180",
        "TOTAL;Total Nacional;28079 Madrid;Ambos sexos;Segunda etapa de Educación Secundaria y Educación Postsecundaria no Superior;Personas;225",
        "TOTAL;Total Nacional;28079 Madrid;Ambos sexos;Educación Superior;Personas;405",
        "TOTAL;Total Nacional;28079 Madrid;Hombres;Educación Superior;Personas;200",  # not kept
    ]
    education_path.write_text("\n".join(education_rows) + "\n", encoding="utf-8")

    population, schooling = structure.transform(structure_path, education_path, master_codes=MASTER)
    madrid = population.set_index(["municipality_code", "year"]).loc[("28079", 2024)]
    assert madrid["mean_age"] == pytest.approx(44.1) and madrid["aged_65_plus_pct"] == pytest.approx(20.8)
    assert madrid["household_size"] == pytest.approx(2.5)
    education = schooling.set_index("municipality_code").loc["28079"]
    assert education["higher_education_pct"] == pytest.approx(45.0)  # 405 of 900 residents aged 15 or over
    assert education["census_year"] == 2021


# --------------------------------------------------------------------------
# Registered unemployment
# --------------------------------------------------------------------------


def _sepe_file(path: Path, rows: list[tuple[str, str, str]], encoding: str = "latin-1") -> None:
    header = "Código mes ;mes;Código de CA;Comunidad Autónoma;Codigo Provincia;Provincia;Codigo Municipio;Municipio;total Paro Registrado;Paro hombre edad < 25"
    lines = ["PARO REGISTRADO POR MUNICIPIOS DESGLOSADO POR SEXO, TRAMOS DE EDAD Y SECTOR DE LA ACTIVIDAD ECONÓMICA", header]
    lines += [f"{month};Mes;13;Madrid;28;Madrid;{code};Municipio;{value};0" for month, code, value in rows]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes("\r\n".join(lines).encode(encoding))


def test_sepe_yearly_mean_estimates_hidden_months(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sepe, "MIN_MUNICIPALITIES", 1)
    monkeypatch.setattr(sepe, "NATIONAL_RANGE", (0, 10**9))
    monkeypatch.setattr(sepe, "FIRST_YEAR", 2025)
    rows = [(f"2025{month:02d}", "28079", "150.000" if month <= 6 else "130.000") for month in range(1, 13)]
    rows += [(f"2025{month:02d}", "08019", "<5" if month <= 3 else "7") for month in range(1, 13)]
    _sepe_file(tmp_path / "unemployment_2025.csv", rows)

    result = sepe.transform(tmp_path, reference_year=2026, master_codes=MASTER).set_index("municipality_code")
    assert result.loc["28079", "registered_unemployed"] == pytest.approx(140_000)
    assert result.loc["28079", "months_below_five"] == 0
    # Three months hidden as "<5" count as 2.5 each.
    assert result.loc["08019", "registered_unemployed"] == pytest.approx((3 * 2.5 + 9 * 7) / 12, abs=0.05)
    assert result.loc["08019", "months_below_five"] == 3


def test_sepe_year_uses_every_published_month(tmp_path: Path) -> None:
    path = tmp_path / "unemployment_2020.csv"
    rows = [(f"2020{month:02d}", "28079", "110" if month == 1 else "100") for month in range(1, 12)]  # no December
    rows += [(f"2020{month:02d}", "08019", "50") for month in range(2, 12)]  # January also missing
    _sepe_file(path, rows)
    result = sepe.yearly(sepe.read_year(path), 2020).set_index("municipality_code")
    assert result.loc["28079", "registered_unemployed"] == pytest.approx(1110 / 11, abs=0.05)
    assert pd.isna(result.loc["08019", "registered_unemployed"])


def test_sepe_reads_utf8_files(tmp_path: Path) -> None:
    path = tmp_path / "unemployment_2024.csv"
    _sepe_file(path, [("202401", "28079", "1.000")], encoding="utf-8")
    frame = sepe.read_year(path)
    assert frame.iloc[0]["unemployed"] == 1000 and frame.iloc[0]["month"] == "202401"


@pytest.mark.skipif(not socioeconomic.OUTPUT_PATH.exists(), reason="run the socioeconomic ETL first to test the real data")
def test_real_socioeconomic_tables() -> None:
    frame = pd.read_parquet(socioeconomic.OUTPUT_PATH)
    latest = frame[frame["year"] == frame.loc[frame["companies"].notna(), "year"].max()]
    assert latest["companies"].sum() > 3_000_000
    structure_frame = pd.read_parquet(structure.STRUCTURE_OUTPUT_PATH)
    assert structure_frame["aged_65_plus_pct"].dropna().between(0, 100).all()
