import pytest
import json
from unittest.mock import MagicMock, patch
import pandas as pd
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).parent.parent))

from providers.invesco import InvescoProvider


@pytest.fixture
def provider():
    return InvescoProvider()


def _mock_playwright(mock_sync_playwright, isin, evaluate_return):
    mock_page = MagicMock()
    mock_page.eval_on_selector.return_value = isin
    mock_page.evaluate.return_value = evaluate_return
    mock_browser = MagicMock()
    mock_browser.new_page.return_value = mock_page
    mock_p = MagicMock()
    mock_p.chromium.launch.return_value = mock_browser
    mock_sync_playwright.return_value.__enter__.return_value = mock_p
    return mock_page, mock_browser


def test_can_handle(provider):
    assert provider.can_handle("https://www.invesco.com/us/financial-products/etfs/product-detail?audienceType=Investor&ticker=RSP")
    assert not provider.can_handle("https://www.invesco.com/us/financial-products/etfs/product-detail")
    assert not provider.can_handle("https://www.ubs.com/it/it/assetmanagement/funds/etf/foo.html")


def test_extract_ticker(provider):
    url = "https://www.invesco.com/us/financial-products/etfs/product-detail?audienceType=Investor&ticker=RSP"
    assert provider._extract_ticker(url) == "RSP"


def test_extract_ticker_raises_when_missing(provider):
    with pytest.raises(ValueError, match="Could not extract ticker"):
        provider._extract_ticker("https://www.invesco.com/us/financial-products/etfs/product-detail")


@patch("providers.invesco.sync_playwright")
def test_download_raw_derives_cusip_from_isin(mock_sync_playwright, provider):
    holdings = [{"ticker": "PYPL", "issuerName": "PayPal Holdings Inc"}]
    mock_page, mock_browser = _mock_playwright(mock_sync_playwright, "US46137V3574", {"holdings": holdings})

    raw = provider._download_raw("https://www.invesco.com/us/financial-products/etfs/product-detail?audienceType=Investor&ticker=RSP")

    assert json.loads(raw) == holdings
    # cusip is the ISIN with the "US" prefix and check digit stripped
    called_args = mock_page.evaluate.call_args[0]
    assert called_args[1] == {"cusip": "46137V357"}
    mock_browser.close.assert_called_once()


@patch("providers.invesco.sync_playwright")
def test_download_raw_raises_on_api_error(mock_sync_playwright, provider):
    _mock_playwright(mock_sync_playwright, "US46137V3574", {"error": "boom"})

    with pytest.raises(RuntimeError, match="Invesco API error"):
        provider._download_raw("https://www.invesco.com/us/financial-products/etfs/product-detail?audienceType=Investor&ticker=RSP")


@patch("providers.invesco.sync_playwright")
def test_download_raw_raises_when_isin_missing(mock_sync_playwright, provider):
    _mock_playwright(mock_sync_playwright, None, {"holdings": []})

    with pytest.raises(RuntimeError, match="Could not find ISIN metadata"):
        provider._download_raw("https://www.invesco.com/us/financial-products/etfs/product-detail?audienceType=Investor&ticker=RSP")


def test_parse_raw_equity_holding(provider):
    holdings = [{
        "ticker": "PYPL", "issuerName": "PayPal Holdings Inc", "percentageOfTotalNetAssets": 0.271909,
        "securityTypeCode": "COM", "coupon": None, "maturityDate": None,
    }]
    df = provider._parse_raw(json.dumps(holdings).encode("utf-8"))

    assert df.iloc[0]["asset_class"] == "Equity"
    assert df.iloc[0]["weight"] == pytest.approx(0.00271909)
    assert pd.isna(df.iloc[0]["years_to_maturity"])


def test_parse_raw_bond_holding_has_maturity(provider):
    holdings = [{
        "ticker": "WBD", "issuerName": "Discovery Global Holdings Inc", "percentageOfTotalNetAssets": 1.850406,
        "securityTypeCode": "FRN", "coupon": 6.14392, "maturityDate": "2033-06-30",
    }]
    df = provider._parse_raw(json.dumps(holdings).encode("utf-8"))

    assert df.iloc[0]["asset_class"] == "Bond"
    assert df.iloc[0]["years_to_maturity"] > 0


def test_parse_raw_cash_holding(provider):
    holdings = [{
        "ticker": "IUGXX", "issuerName": "Invesco Premier US Government Money Portfolio",
        "percentageOfTotalNetAssets": 2.587807, "securityTypeCode": "MMT", "coupon": None, "maturityDate": None,
    }]
    df = provider._parse_raw(json.dumps(holdings).encode("utf-8"))
    assert df.iloc[0]["asset_class"] == "Liquidità"


def test_asset_class_for(provider):
    assert provider._asset_class_for("COM", None, None) == "Equity"
    assert provider._asset_class_for("MMT", None, None) == "Liquidità"
    assert provider._asset_class_for("CURR", None, None) == "Liquidità"
    assert provider._asset_class_for("FRN", 5.0, "2030-01-01") == "Bond"
    assert provider._asset_class_for("LOAN", None, None) == "Other"
