import pytest
import json
from unittest.mock import MagicMock, patch
import pandas as pd
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).parent.parent))

from providers.ubs import UBSProvider


@pytest.fixture
def provider():
    return UBSProvider()


def _mock_playwright(mock_sync_playwright, evaluate_return):
    mock_page = MagicMock()
    mock_page.evaluate.return_value = evaluate_return
    mock_browser = MagicMock()
    mock_browser.new_page.return_value = mock_page
    mock_p = MagicMock()
    mock_p.chromium.launch.return_value = mock_browser
    mock_sync_playwright.return_value.__enter__.return_value = mock_p
    return mock_page, mock_browser


def test_can_handle(provider):
    assert provider.can_handle("https://www.ubs.com/it/it/assetmanagement/funds/etf/ie00bd34dk07-ubs-core-s-p-500-ucits-etf-pd001.html")
    assert not provider.can_handle("https://www.ubs.com/it/it/assetmanagement/other-product.html")
    assert not provider.can_handle("https://etf.dws.com/en-lu/IE000Z9SJA06-s-p-500-ucits-etf-4c/")


def test_extract_isin(provider):
    url = "https://www.ubs.com/it/it/assetmanagement/funds/etf/ie00bd34dk07-ubs-core-s-p-500-ucits-etf-pd001.html"
    assert provider._extract_isin(url) == "IE00BD34DK07"


def test_extract_isin_raises_when_not_found(provider):
    with pytest.raises(ValueError, match="Could not extract ISIN"):
        provider._extract_isin("https://www.ubs.com/it/it/assetmanagement/funds/etf/not-an-isin.html")


@patch("providers.ubs.sync_playwright")
def test_download_raw_returns_rows_json(mock_sync_playwright, provider):
    rows = [{"type": "header", "cell": []}, {"type": "data", "cell": [{"id": "Security", "data": "APPLE INC"}]}]
    mock_page, mock_browser = _mock_playwright(mock_sync_playwright, {"rows": rows})

    raw = provider._download_raw("https://www.ubs.com/it/it/assetmanagement/funds/etf/ie00bd34dk07-ubs-core-s-p-500-ucits-etf-pd001.html")

    assert json.loads(raw) == rows
    mock_page.goto.assert_called_once()
    mock_browser.close.assert_called_once()


@patch("providers.ubs.sync_playwright")
def test_download_raw_raises_on_api_error(mock_sync_playwright, provider):
    _mock_playwright(mock_sync_playwright, {"error": "No instId resolved for this ISIN/market"})

    with pytest.raises(RuntimeError, match="UBS API error"):
        provider._download_raw("https://www.ubs.com/it/it/assetmanagement/funds/etf/ie00bd34dk07-ubs-core-s-p-500-ucits-etf-pd001.html")


def _row(cells):
    return {"type": "data", "position": "1", "cell": [{"id": k, "data": v, "position": i} for i, (k, v) in enumerate(cells.items())]}


def test_parse_raw_equity_mapping(provider):
    rows = [
        {"type": "header", "cell": []},
        _row({"Security": "APPLE INC", "P_ISIN": "US0378331005", "Currency": "USD", "Price": "338,19", "Weight": "7,95061"}),
    ]
    df = provider._parse_raw(json.dumps(rows).encode("utf-8"))

    assert len(df) == 1
    assert df.iloc[0]["ticker"] == "US0378331005"
    assert df.iloc[0]["name"] == "APPLE INC"
    assert df.iloc[0]["asset_class"] == "Equity"
    assert df.iloc[0]["weight"] == pytest.approx(0.0795061)
    assert pd.isna(df.iloc[0]["years_to_maturity"])


def test_parse_raw_bond_mapping_has_maturity(provider):
    rows = [
        {"type": "header", "cell": []},
        _row({"Security": "FRTR 1 3/4 06/25/39", "P_ISIN": "FR0013234333", "MaturityDate": "25.06.2039", "Weight": "0,84810"}),
    ]
    df = provider._parse_raw(json.dumps(rows).encode("utf-8"))

    assert df.iloc[0]["asset_class"] == "Bond"
    assert df.iloc[0]["years_to_maturity"] > 0


def test_parse_italian_number(provider):
    assert provider._parse_italian_number("7,95061") == pytest.approx(7.95061)
    assert provider._parse_italian_number("1.234,5") == pytest.approx(1234.5)
    assert provider._parse_italian_number(None) == 0.0
