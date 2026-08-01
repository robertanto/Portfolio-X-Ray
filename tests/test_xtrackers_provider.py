import pytest
from io import BytesIO
from unittest.mock import MagicMock, patch
import pandas as pd
import openpyxl
import sys
from pathlib import Path

# Ensure we can import from parent directory
sys.path.append(str(Path(__file__).parent.parent))

from providers.xtrackers import XtrackersProvider


@pytest.fixture
def provider():
    return XtrackersProvider()


def _build_xlsx(rows):
    """Mimics the real DWS export layout: title row, disclaimer row, blank row,
    then a header row, then data rows."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append([None] * 11)
    ws.append(["disclaimer..."] + [None] * 10)
    ws.append([None] * 11)
    ws.append([None, "Name", "ISIN", "Country", "Currency", "Exchange",
               "Type of Security", "Rating", "Primary Listing", "Industry Classification", "Weighting"])
    for i, row in enumerate(rows, start=1):
        ws.append([i] + row)
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_can_handle(provider):
    assert provider.can_handle("https://etf.dws.com/en-lu/IE000Z9SJA06-s-p-500-ucits-etf-4c/")
    assert not provider.can_handle("https://www.it.vanguard/investitori-privati/prodotti/etf/azionario/E038/foo")
    assert not provider.can_handle("https://www.google.com")


def test_extract_isin(provider):
    url = "https://etf.dws.com/en-lu/IE000Z9SJA06-s-p-500-ucits-etf-4c/"
    assert provider._extract_isin(url) == "IE000Z9SJA06"


def test_extract_isin_no_trailing_slash(provider):
    url = "https://etf.dws.com/en-gb/LU0478205379-eur-corporate-bond-ucits-etf-1c"
    assert provider._extract_isin(url) == "LU0478205379"


def test_extract_isin_raises_when_not_found(provider):
    with pytest.raises(ValueError, match="Could not extract ISIN"):
        provider._extract_isin("https://etf.dws.com/en-lu/not-an-isin-slug/")


def test_asset_class_for(provider):
    assert provider._asset_class_for("Equities") == "Equity"
    assert provider._asset_class_for("Bond") == "Bond"
    assert provider._asset_class_for("Corporate Bond") == "Bond"
    assert provider._asset_class_for("Cash") == "Liquidità"
    assert provider._asset_class_for("Future") == "Other"


@patch("providers.xtrackers.requests.get")
def test_download_raw_builds_export_url_from_isin(mock_get, provider):
    mock_get.return_value = MagicMock(status_code=200, content=b"xlsx-bytes")
    mock_get.return_value.raise_for_status = MagicMock()

    url = "https://etf.dws.com/en-lu/IE000Z9SJA06-s-p-500-ucits-etf-4c/"
    raw = provider._download_raw(url)

    assert raw == b"xlsx-bytes"
    mock_get.assert_called_once_with(
        "https://etf.dws.com/etfdata/export/LUX/ENG/excel/product/constituent/IE000Z9SJA06/"
    )


def test_parse_raw_equity_mapping(provider):
    raw = _build_xlsx([
        ["APPLE INC", "US0378331005", "United States", "USD", "NASDAQ National Market System",
         "Equities", "Aa1", "NASDAQ Composite Index", "Information Technology", 0.076437886],
        ["EURO CURRENCY", "_CURRENCYEUR", "-", "EUR", "-", "Cash", "-", "-", "unknown", 3.07768e-05],
    ])
    df = provider._parse_raw(raw)

    assert len(df) == 2
    assert df.iloc[0]["ticker"] == "US0378331005"
    assert df.iloc[0]["name"] == "APPLE INC"
    assert df.iloc[0]["sector"] == "Information Technology"
    assert df.iloc[0]["country"] == "United States"
    assert df.iloc[0]["asset_class"] == "Equity"
    assert df.iloc[0]["weight"] == pytest.approx(0.076437886)
    assert "years_to_maturity" not in df.columns
    assert df.iloc[1]["asset_class"] == "Liquidità"


def test_parse_raw_bond_mapping(provider):
    raw = _build_xlsx([
        ["ANHEUSER BUSCH INBEV SA", "BE6285455497", "Belgium", "EUR", "-",
         "Bond", "A3", "-", "unknown", 0.0008848091],
        ["AXA SA", "XS1799611642", "France", "EUR", "-", "Bond", "-", "-", "Financial", 0.0007493948],
    ])
    df = provider._parse_raw(raw)

    assert len(df) == 2
    assert df.iloc[0]["asset_class"] == "Bond"
    assert df.iloc[0]["country"] == "Belgium"
    # No per-holding maturity date is available in this export.
    assert "years_to_maturity" not in df.columns


def test_parse_raw_na_weight_becomes_nan(provider):
    raw = _build_xlsx([
        ["S+P500 EMINI FUT  SEP26", "___ADI2VD0L0", "United States", "USD", "-",
         "Future", "-", "-", "unknown", "N/A"],
    ])
    df = provider._parse_raw(raw)
    assert pd.isna(df.iloc[0]["weight"])
    assert df.iloc[0]["asset_class"] == "Other"


def test_validate_output_fills_missing_maturity_and_normalizes(provider):
    raw = _build_xlsx([
        ["APPLE INC", "US0378331005", "United States", "USD", "NASDAQ National Market System",
         "Equities", "Aa1", "NASDAQ Composite Index", "Information Technology", 0.076437886],
    ])
    df = provider._parse_raw(raw)
    validated = provider._validate_output(df)

    assert pd.isna(validated.iloc[0]["years_to_maturity"])
    assert validated.iloc[0]["asset_class"] == "Equity"
    assert validated.iloc[0]["sector"] == "Information Technology"
    assert validated.iloc[0]["country"] == "United States"
