"""Tests for the Catastro land ETL, with tables in the format of the municipal statistics."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from etl import extract_catastro_land as catastro


def _plots() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "AREF": [2026, 2026],
            "COD_INE_MUNI": ["28079", "2003"],  # the second code lost its leading zero
            "PARCELAS_URB": [136_259, 20_030],
            "SOLAR_URB": [9_000, 2_200],
            "SOLAR10000": [700, 926],
            "SOLARREST": [120, 103],
            "SUP_SOLAR": [25_000_000, 5_259_907],
            "SUP_CONST": [212_000_575, 24_123_310],
            "SUPERF_URB": [237_000_575, 29_383_217],
        }
    )


def _urban() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "AREF": [2026, 2026],
            "COD_INE_MUNI": ["28079", "02003"],
            "ULT_REVISION": [2012, 2009],
            "UURBANAS": [2_284_259, 150_000],
            "V_SUELO": [209_723_205_683.01, 2_000_000_000.0],
            "SUPERF_URB": [237_000_575, 29_383_217],
            "PARCELAS_URB": [136_259, 20_030],
            "UU_INDUSTRIAL": [11_718, 3_000],
        }
    )


def test_land_indicators() -> None:
    plots, urban = _plots(), _urban()
    plots["COD_INE_MUNI"] = plots["COD_INE_MUNI"].str.zfill(5)
    result = catastro.land(plots, urban, 2026).set_index("municipality_code")
    madrid = result.loc["28079"]
    assert madrid["urban_land_km2"] == pytest.approx(237.001)
    assert madrid["vacant_land_ha"] == pytest.approx(2_500.0)
    assert madrid["vacant_plots_over_1ha"] == 120
    assert madrid["industrial_share_pct"] == pytest.approx(100 * 11_718 / 2_284_259, abs=0.01)
    assert madrid["land_cadastral_value_eur_m2"] == pytest.approx(209_723_205_683.01 / 237_000_575, abs=0.01)
    assert madrid["cadastral_valuation_year"] == 2012
    assert result.loc["02003", "cadastre_year"] == 2026


def test_transform_reads_files_and_drops_unknown_codes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    tables = {"parcelas_2026.xls": _plots(), "urbana_2026.xls": _urban()}
    # The real files are Excel 97-2003 workbooks; the reader is replaced to keep the test self-contained.
    monkeypatch.setattr(catastro.pd, "read_excel", lambda path, dtype=None: tables[Path(path).name].copy())
    monkeypatch.setattr(catastro, "MIN_MUNICIPALITIES", 1)
    master = pd.DataFrame({"municipality_code": ["28079", "01001"]})  # 02003 is not in this master

    result = catastro.transform(2026, raw_dir=tmp_path, master=master)
    assert list(result["municipality_code"]) == ["28079"]


def test_validation_flags_inconsistent_plots() -> None:
    result = catastro.land(_plots().assign(COD_INE_MUNI=["28079", "02003"]), _urban(), 2026)
    result.loc[0, "vacant_plots"] = 10**9
    with pytest.raises(ValueError, match="more vacant plots"):
        catastro.validate(result, {"28079", "02003"})


def test_missing_foral_municipalities_are_expected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(catastro, "MIN_MUNICIPALITIES", 1)
    result = catastro.land(_plots().assign(COD_INE_MUNI=["28079", "02003"]), _urban(), 2026)
    # Álava (01) and Navarre (31) have their own cadastres: no error.
    catastro.validate(result, {"28079", "02003", "01001", "31201"})


def test_is_xls_detects_html_pages(tmp_path: Path) -> None:
    html = tmp_path / "page.xls"
    html.write_bytes(b"<!doctype html><html></html>")
    real = tmp_path / "real.xls"
    real.write_bytes(catastro.XLS_SIGNATURE + b"\x00" * 16)
    assert not catastro._is_xls(html) and catastro._is_xls(real)


@pytest.mark.skipif(not catastro.OUTPUT_PATH.exists(), reason="run the Catastro land ETL first to test the real data")
def test_real_land_table() -> None:
    frame = pd.read_parquet(catastro.OUTPUT_PATH).set_index("municipality_code")
    assert len(frame) > 7_500
    assert frame.loc["28079", "industrial_properties"] > 5_000
    assert "48020" not in frame.index  # Bilbao: foral cadastre
