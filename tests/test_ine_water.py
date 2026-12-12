"""Tests for the INE water supply ETL, with a file in the INE format."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from etl import extract_ine_water as water
from etl.reference import REGIONS

INE_NAMES = {
    "01": "Andalucía", "02": "Aragón", "03": "Asturias, Principado de", "04": "Balears, Illes",
    "05": "Canarias", "06": "Cantabria", "07": "Castilla y León", "08": "Castilla-La Mancha",
    "09": "Cataluña", "10": "Comunitat Valenciana", "11": "Extremadura", "12": "Galicia",
    "13": "Madrid, Comunidad de", "14": "Murcia, Región de", "15": "Navarra, Comunidad Foral de",
    "16": "País Vasco", "17": "Rioja, La",
}


def _write(path: Path, extra_region: str | None = None) -> Path:
    lines = ["Comunidades y ciudades autónomas;Principales indicadores;Año;Total"]
    regions = ["España", *INE_NAMES.values(), "Ceuta y Melilla"] + ([extra_region] if extra_region else [])
    for region in regions:
        for year in (2008, 2022, 2024):
            for position, indicator in enumerate(water.INDICATORS):
                value = "16,3" if indicator.startswith("3.") else str(120 + position)
                lines.append(f"{region};{indicator};{year};{value}")
            lines.append(f"{region};1. Volumen de agua disponible potabilizada;{year};300")
    path.write_text("\r\n".join(lines), encoding="utf-8")
    return path


def test_every_ine_region_name_is_recognized() -> None:
    for code, name in INE_NAMES.items():
        assert water.REGION_CODES[water._key(name)] == code


def test_transform_reads_indicators_and_splits_ceuta_and_melilla(tmp_path: Path) -> None:
    supply = water.transform(_write(tmp_path / "48779.csv"))

    assert set(supply["region_code"]) == set(REGIONS)
    assert sorted(supply["year"].unique()) == [2022, 2024]  # 2008 is before FIRST_YEAR
    ceuta = supply[(supply["region_code"] == "18") & (supply["year"] == 2024)].iloc[0]
    melilla = supply[(supply["region_code"] == "19") & (supply["year"] == 2024)].iloc[0]
    assert ceuta["households_l_per_inhabitant_day"] == melilla["households_l_per_inhabitant_day"] == 122
    assert ceuta["real_losses_pct"] == pytest.approx(16.3)


def test_unknown_region_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Unknown regions"):
        water.transform(_write(tmp_path / "48779.csv", extra_region="Atlántida"))


@pytest.mark.skipif(not water.OUTPUT_PATH.exists(), reason="run the INE water ETL first to test the real data")
def test_real_water_supply_table() -> None:
    supply = pd.read_parquet(water.OUTPUT_PATH)
    water.validate(supply)
    assert 2024 in set(supply["year"])
