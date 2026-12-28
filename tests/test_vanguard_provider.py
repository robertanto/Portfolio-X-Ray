import pytest
import json
from unittest.mock import MagicMock, patch
import pandas as pd
import sys
from datetime import datetime, timedelta
from pathlib import Path

# Ensure we can import from parent directory
sys.path.append(str(Path(__file__).parent.parent))

from providers.vanguard import VanguardProvider

@pytest.fixture
def provider():
    return VanguardProvider()

def test_can_handle(provider):
    assert provider.can_handle("https://www.it.vanguard/investitori-privati/prodotti/etf/azionario/E038/foo")
    assert not provider.can_handle("https://www.amundietf.it/it/privati/products/equity/foo/lu1681043599")
    assert not provider.can_handle("https://www.google.com")

def test_extract_portid(provider):
    url = "https://www.it.vanguard/investitori-privati/prodotti/etf/azionario/E038/esg-emerging-markets-all-cap-ucits-etf-usd-accumulating"
    assert provider._extract_portid(url) == "E038"

def test_extract_portid_trailing_slash(provider):
    url = "https://www.it.vanguard/investitori-privati/prodotti/etf/obbligazionario/E043/esg-eur-corporate-bond-ucits/"
    assert provider._extract_portid(url) == "E043"

def test_asset_class_for_security_type(provider):
    assert provider._asset_class_for("EQ.STOCK") == "Equity"
    assert provider._asset_class_for("EQ.REIT") == "Equity"
    assert provider._asset_class_for("FI.CORP") == "Bond"
    assert provider._asset_class_for("CRNY") == "Liquidità"
    assert provider._asset_class_for("DE.IND") == "Other"

def test_years_to_maturity_parses_iso_date(provider):
    future_date = (datetime.now() + timedelta(days=365 * 5)).strftime("%Y-%m-%d")
    result = provider._years_to_maturity(future_date)
    assert result == pytest.approx(5.0, abs=0.02)

def test_years_to_maturity_none_for_missing_date(provider):
    assert provider._years_to_maturity(None) is None

@patch("providers.vanguard.requests.post")
def test_download_raw_paginates_until_all_holdings_fetched(mock_post, provider):
    page1 = MagicMock(status_code=200)
    page1.json.return_value = {
        "data": {"borHoldings": [{"holdings": {
            "items": [{"ticker": "A"}], "totalHoldings": 2, "lastItemKey": "cursor-1"
        }}]}
    }
    page2 = MagicMock(status_code=200)
    page2.json.return_value = {
        "data": {"borHoldings": [{"holdings": {
            "items": [{"ticker": "B"}], "totalHoldings": 2, "lastItemKey": None
        }}]}
    }
    mock_post.side_effect = [page1, page2]

    url = "https://www.it.vanguard/investitori-privati/prodotti/etf/azionario/E038/foo"
    raw = provider._download_raw(url)

    items = json.loads(raw)
    assert len(items) == 2
    assert mock_post.call_count == 2
    # second call must carry the pagination cursor from the first response
    _, second_kwargs = mock_post.call_args_list[1]
    assert second_kwargs["json"]["variables"]["lastItemKey"] == "cursor-1"

@patch("providers.vanguard.requests.post")
def test_download_raw_raises_on_api_error(mock_post, provider):
    mock_post.return_value.status_code = 200
    mock_post.return_value.json.return_value = {"errors": [{"message": "x-consumer-id must be provided"}]}

    with pytest.raises(RuntimeError, match="Vanguard API error"):
        provider._download_raw("https://www.it.vanguard/investitori-privati/prodotti/etf/azionario/E038/foo")

def test_parse_raw_equity_and_bond_mapping(provider):
    items = [
        {
            "issuerName": "Taiwan Semiconductor Manufacturing Co Ltd", "sedol1": "6889106", "ticker": "2330",
            "gicsSectorDescription": "Information Technology", "bloombergIsoCountry": "TW",
            "securityType": "EQ.STOCK", "marketValuePercentage": 18.61656, "finalMaturity": None
        },
        {
            "issuerName": "UBS Group AG", "sedol1": "BNHSZ68", "ticker": "UBS",
            "gicsSectorDescription": "Financials", "bloombergIsoCountry": "CH",
            "securityType": "FI.CORP", "marketValuePercentage": 0.36579, "finalMaturity": "2032-04-02"
        },
        {
            "issuerName": None, "sedol1": None, "ticker": "EUR",
            "gicsSectorDescription": None, "bloombergIsoCountry": "XE",
            "securityType": "CRNY", "marketValuePercentage": 1.08687, "finalMaturity": None
        },
    ]
    df = provider._parse_raw(json.dumps(items).encode("utf-8"))

    assert len(df) == 3
    assert df.iloc[0]["ticker"] == "6889106"
    assert df.iloc[0]["asset_class"] == "Equity"
    assert df.iloc[0]["weight"] == pytest.approx(0.1861656)
    assert df.iloc[1]["asset_class"] == "Bond"
    assert df.iloc[1]["years_to_maturity"] is not None and df.iloc[1]["years_to_maturity"] > 0
    assert df.iloc[2]["asset_class"] == "Liquidità"
    assert df.iloc[2]["ticker"] == "EUR"  # falls back to ticker when sedol1 is missing

def test_parse_raw_equity_has_no_maturity(provider):
    items = [{
        "issuerName": "Some Co", "sedol1": "ABC123", "ticker": "SOM",
        "gicsSectorDescription": "Industrials", "bloombergIsoCountry": "US",
        "securityType": "EQ.STOCK", "marketValuePercentage": 1.0, "finalMaturity": None
    }]
    df = provider._parse_raw(json.dumps(items).encode("utf-8"))
    assert pd.isna(df.iloc[0]["years_to_maturity"])


def test_refused_download_is_explained():
    with patch("providers.vanguard.requests.post") as post:
        post.return_value.status_code = 403
        with pytest.raises(RuntimeError, match="refuses automated downloads"):
            VanguardProvider()._download_raw("https://www.it.vanguard/etf/azionario/E038/some-fund")
