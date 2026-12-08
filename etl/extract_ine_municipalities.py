"""ETL for the master list of Spanish municipalities (INE).

Source: INE, "Relación de municipios y sus códigos por provincias", the
official list of every municipality registered in the Registro de Entidades
Locales on 1 January of each year.

Output: ``data/processed/dim_municipality.parquet``, the master table that
every other dataset joins to through the 5-digit INE municipality code.

Usage:
    python -m etl.extract_ine_municipalities [--year 2026] [--force]
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd
import requests

from etl.config import PROCESSED_DIR, RAW_DIR, REFERENCE_YEAR
from etl.reference import PROVINCES, REGIONS, to_display_name
from etl.utils import download_file, get_logger, write_parquet

SOURCE_URL = "https://www.ine.es/daco/daco42/codmun/{yy:02d}codmun.xlsx"
RAW_PATH = RAW_DIR / "ine" / "municipalities_{year}.xlsx"
OUTPUT_PATH = PROCESSED_DIR / "dim_municipality.parquet"

# Columns of the INE file and the width each code must have.
CODE_WIDTHS = {"CODAUTO": 2, "CPRO": 2, "CMUN": 3, "DC": 1}

# Spain has had between 8,100 and 8,200 municipalities since the 1980s.
EXPECTED_MIN_ROWS = 8_100
EXPECTED_MAX_ROWS = 8_200

logger = get_logger("ine_municipalities")


def extract(year: int = REFERENCE_YEAR, force: bool = False) -> Path:
    """Download the INE municipality list for ``year`` into the raw zone.

    If the file for ``year`` is not published yet, the previous year's
    list is used instead and a warning is logged.
    """
    for candidate in (year, year - 1):
        url = SOURCE_URL.format(yy=candidate % 100)
        destination = Path(str(RAW_PATH).format(year=candidate))
        try:
            path = download_file(url, destination, force=force)
            if candidate != year:
                logger.warning("List for %d not available; using %d", year, candidate)
            return path
        except requests.HTTPError as error:
            logger.warning("Could not download %s (%s)", url, error)
    raise RuntimeError(f"No INE municipality list found for {year} or {year - 1}.")


def _find_header_row(sheet: pd.DataFrame) -> int | None:
    """Return the index of the row that holds the column names, if any.

    The INE sheets start with title rows, so the header is located by its
    content instead of by a fixed position.
    """
    for index, row in sheet.iterrows():
        values = {str(value).strip().upper() for value in row.dropna()}
        if {"CPRO", "CMUN", "NOMBRE"} <= values:
            return int(index)
    return None


def _read_ine_workbook(raw_path: Path) -> pd.DataFrame:
    """Read every sheet of the INE workbook into one table of raw codes.

    The INE has published the list in two layouts: one sheet per province
    (CPRO, CMUN, DC, NOMBRE) and a single national sheet that also includes
    the region code (CODAUTO). Both are supported. Sheets without a header row
    (notes, for example) are ignored.
    """
    sheets = pd.read_excel(raw_path, sheet_name=None, header=None, dtype=str)
    parts = []
    for sheet_name, sheet in sheets.items():
        header_row = _find_header_row(sheet)
        if header_row is None:
            logger.info("Skipping sheet %r: no CPRO/CMUN/NOMBRE header", sheet_name)
            continue
        part = sheet.iloc[header_row + 1 :].copy()
        part.columns = [str(column).strip().upper() for column in sheet.iloc[header_row]]
        if "CODAUTO" not in part.columns:
            part["CODAUTO"] = None
        parts.append(part[["CODAUTO", "CPRO", "CMUN", "DC", "NOMBRE"]])

    if not parts:
        raise ValueError("No sheet with CPRO, CMUN and NOMBRE columns found in the INE file.")
    frame = pd.concat(parts, ignore_index=True)
    return frame.dropna(subset=["CPRO", "CMUN", "NOMBRE"])


def transform(raw_path: Path, year: int = REFERENCE_YEAR, check_row_count: bool = True) -> pd.DataFrame:
    """Clean the INE file and enrich it with province and region names.

    Steps:
        1. Read every province sheet and keep the code and name columns.
        2. Zero-pad every code to its official width.
        3. Build the 5-digit municipality code (province + municipality).
        4. Add official and display names for provinces and regions. The
           region comes from the province, and is cross-checked against the
           file when the file includes it.
        5. Validate the result (see ``validate``).

    ``check_row_count`` can be disabled for small test files.
    """
    frame = _read_ine_workbook(raw_path)

    for column, width in CODE_WIDTHS.items():
        # Excel may store codes as numbers ("1.0"), so normalize before padding.
        values = frame[column].astype("string").str.strip().str.replace(r"\.0$", "", regex=True)
        frame[column] = values.str.zfill(width)
    frame["NOMBRE"] = frame["NOMBRE"].astype(str).str.strip()

    unknown_provinces = sorted(set(frame["CPRO"]) - set(PROVINCES))
    if unknown_provinces:
        raise ValueError(f"Unknown province codes in the INE file: {unknown_provinces}")

    region_from_province = frame["CPRO"].map(lambda code: PROVINCES[code][2])
    region_in_file = frame["CODAUTO"].where(frame["CODAUTO"].notna(), region_from_province)

    result = pd.DataFrame(
        {
            "municipality_code": frame["CPRO"] + frame["CMUN"],
            "municipality_name": frame["NOMBRE"],
            "municipality_display_name": frame["NOMBRE"].map(to_display_name),
            "check_digit": frame["DC"],
            "province_code": frame["CPRO"],
            "region_code": region_in_file.astype(str),
        }
    )

    result["province_name"] = result["province_code"].map(lambda code: PROVINCES[code][0])
    result["province_display_name"] = result["province_code"].map(lambda code: PROVINCES[code][1])
    result["region_name"] = result["region_code"].map(lambda code: REGIONS.get(code, ("", ""))[0])
    result["region_display_name"] = result["region_code"].map(lambda code: REGIONS.get(code, ("", ""))[1])
    result["reference_year"] = year

    result = result.sort_values("municipality_code").reset_index(drop=True)
    validate(result, check_row_count=check_row_count)
    return result


def validate(frame: pd.DataFrame, check_row_count: bool = True) -> None:
    """Check the integrity of the municipality table and raise if it fails.

    Rules:
        - Municipality codes are unique and have exactly 5 digits.
        - Every province belongs to the region the INE file says it does.
        - No municipality name is empty.
        - The number of municipalities is within the historical range.
    """
    errors = []

    if frame["municipality_code"].duplicated().any():
        duplicates = frame.loc[frame["municipality_code"].duplicated(), "municipality_code"]
        errors.append(f"duplicate municipality codes: {sorted(duplicates)[:10]}")

    if not frame["municipality_code"].str.fullmatch(r"\d{5}").all():
        errors.append("some municipality codes are not 5 digits")

    expected_region = frame["province_code"].map(lambda code: PROVINCES[code][2])
    mismatched = frame.loc[expected_region != frame["region_code"], "municipality_code"]
    if not mismatched.empty:
        errors.append(f"province/region mismatch for {sorted(mismatched)[:10]}")

    if (frame["municipality_name"].str.len() == 0).any():
        errors.append("empty municipality names")

    if check_row_count and not EXPECTED_MIN_ROWS <= len(frame) <= EXPECTED_MAX_ROWS:
        errors.append(
            f"{len(frame)} municipalities, expected {EXPECTED_MIN_ROWS}-{EXPECTED_MAX_ROWS}"
        )

    if errors:
        raise ValueError("Municipality table failed validation: " + "; ".join(errors))
    logger.info(
        "Validation passed: %d municipalities, %d provinces, %d regions",
        len(frame),
        frame["province_code"].nunique(),
        frame["region_code"].nunique(),
    )


def load(frame: pd.DataFrame) -> Path:
    """Write the clean municipality table to the processed zone."""
    return write_parquet(frame, OUTPUT_PATH)


def run(year: int = REFERENCE_YEAR, force: bool = False) -> Path:
    """Run the full extract, transform and load sequence."""
    raw_path = extract(year, force=force)
    reference_year = int(raw_path.stem.rsplit("_", 1)[-1])
    return load(transform(raw_path, year=reference_year))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--year", type=int, default=REFERENCE_YEAR)
    parser.add_argument("--force", action="store_true", help="download again even if cached")
    arguments = parser.parse_args()
    run(arguments.year, force=arguments.force)
