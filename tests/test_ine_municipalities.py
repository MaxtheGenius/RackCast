"""Tests for the INE municipalities ETL and the reference data it relies on."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
from openpyxl import Workbook

from etl import extract_ine_municipalities as ine
from etl.reference import PROVINCES, REGIONS, to_display_name

# A miniature copy of the INE file: a title row, the header row, then data.
SAMPLE_ROWS = [
    ("01", "04", "13", "9", "Almería"),
    ("09", "08", "101", "1", "Hospitalet de Llobregat, L'"),
    ("05", "35", "016", "5", "Palmas de Gran Canaria, Las"),
    ("13", "28", "079", "6", "Madrid"),
    ("10", "03", "014", "3", "Alicante/Alacant"),
]


def _write_ine_file(path: Path, rows: list[tuple[str, ...]]) -> Path:
    """Write an Excel file with the same layout as the INE publication."""
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["Relación de municipios y códigos por comunidades autónomas y provincias a 1-1-2026"])
    sheet.append(["CODAUTO", "CPRO", "CMUN", "DC", "NOMBRE"])
    for row in rows:
        sheet.append(list(row))
    workbook.save(path)
    return path


def _write_per_province_file(path: Path) -> Path:
    """Write an Excel file with the current INE layout: one sheet per province."""
    workbook = Workbook()
    workbook.remove(workbook.active)
    provinces = {
        "08": ("Barcelona", [("08", "019", "3", "Barcelona"), ("08", "101", "1", "Hospitalet de Llobregat, L'")]),
        "28": ("Madrid", [("28", "079", "6", "Madrid")]),
    }
    for code, (name, rows) in provinces.items():
        sheet = workbook.create_sheet(code)
        sheet.append(["Relación de municipios y códigos a 1 de enero de 2026"])
        sheet.append([name])
        sheet.append(["CPRO", "CMUN", "DC", "NOMBRE"])
        for row in rows:
            sheet.append(list(row))
    workbook.save(path)
    return path


@pytest.fixture()
def sample_file(tmp_path: Path) -> Path:
    return _write_ine_file(tmp_path / "municipalities_2026.xlsx", SAMPLE_ROWS)


def test_reference_has_every_province_and_region() -> None:
    assert len(PROVINCES) == 52
    assert len(REGIONS) == 19
    assert {region for _, _, region in PROVINCES.values()} == set(REGIONS)


@pytest.mark.parametrize(
    ("official", "display"),
    [
        ("Palmas de Gran Canaria, Las", "Las Palmas de Gran Canaria"),
        ("Hospitalet de Llobregat, L'", "L'Hospitalet de Llobregat"),
        ("Coruña, A", "A Coruña"),
        ("Alicante/Alacant", "Alicante/Alacant"),
        ("Madrid", "Madrid"),
    ],
)
def test_display_name(official: str, display: str) -> None:
    assert to_display_name(official) == display


def test_transform_builds_codes_and_names(sample_file: Path) -> None:
    frame = ine.transform(sample_file, year=2026, check_row_count=False)

    assert list(frame["municipality_code"]) == ["03014", "04013", "08101", "28079", "35016"]
    madrid = frame.set_index("municipality_code").loc["28079"]
    assert madrid["municipality_name"] == "Madrid"
    assert madrid["province_display_name"] == "Madrid"
    assert madrid["region_display_name"] == "Comunidad de Madrid"
    assert madrid["reference_year"] == 2026

    hospitalet = frame.set_index("municipality_code").loc["08101"]
    assert hospitalet["municipality_display_name"] == "L'Hospitalet de Llobregat"


def test_transform_reads_one_sheet_per_province(tmp_path: Path) -> None:
    """The current INE file has one sheet per province and no region column."""
    path = _write_per_province_file(tmp_path / "per_province.xlsx")
    frame = ine.transform(path, check_row_count=False).set_index("municipality_code")

    assert list(frame.index) == ["08019", "08101", "28079"]
    assert frame.loc["08019", "region_code"] == "09"
    assert frame.loc["08019", "region_display_name"] == "Cataluña"
    assert frame.loc["28079", "region_display_name"] == "Comunidad de Madrid"
    assert frame.loc["08101", "municipality_display_name"] == "L'Hospitalet de Llobregat"


def test_transform_pads_numeric_codes(tmp_path: Path) -> None:
    """Codes stored as numbers in Excel must keep their leading zeros."""
    path = tmp_path / "numeric.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["CODAUTO", "CPRO", "CMUN", "DC", "NOMBRE"])
    sheet.append([1, 4, 13, 9, "Almería"])
    workbook.save(path)

    frame = ine.transform(path, check_row_count=False)
    assert frame.loc[0, "municipality_code"] == "04013"
    assert frame.loc[0, "region_code"] == "01"


def test_validation_rejects_duplicates(tmp_path: Path) -> None:
    path = _write_ine_file(tmp_path / "duplicates.xlsx", SAMPLE_ROWS + [SAMPLE_ROWS[0]])
    with pytest.raises(ValueError, match="duplicate"):
        ine.transform(path, check_row_count=False)


def test_validation_rejects_wrong_region(tmp_path: Path) -> None:
    path = _write_ine_file(tmp_path / "wrong_region.xlsx", [("02", "04", "013", "9", "Almería")])
    with pytest.raises(ValueError, match="province/region mismatch"):
        ine.transform(path, check_row_count=False)


def test_validation_rejects_too_few_rows(sample_file: Path) -> None:
    with pytest.raises(ValueError, match="expected"):
        ine.transform(sample_file)


@pytest.mark.skipif(
    not ine.OUTPUT_PATH.exists(), reason="run the INE ETL first to test the real data"
)
def test_real_municipality_table() -> None:
    """Checks on the real INE data once the pipeline has been run."""
    frame = pd.read_parquet(ine.OUTPUT_PATH)
    assert ine.EXPECTED_MIN_ROWS <= len(frame) <= ine.EXPECTED_MAX_ROWS
    assert frame["municipality_code"].is_unique
    assert frame["province_code"].nunique() == 52
    assert frame["region_code"].nunique() == 19
    assert "28079" in set(frame["municipality_code"])  # Madrid
