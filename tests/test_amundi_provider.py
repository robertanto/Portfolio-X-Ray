import pytest
import json
from unittest.mock import MagicMock, patch
import pandas as pd
import sys
from pathlib import Path

# Ensure we can import from parent directory
sys.path.append(str(Path(__file__).parent.parent))

from providers.amundi import AmundiProvider

@pytest.fixture
def provider():
    return AmundiProvider()

def test_can_handle(provider):
    assert provider.can_handle("https://www.amundietf.it/it/privati/products/equity/foo/lu1681043599")
    assert provider.can_handle("https://www.amundietf.fr/fr/particuliers/produits/equity/foo/lu1681043599")
    assert not provider.can_handle("https://www.ishares.com/it/products/123")
    assert not provider.can_handle("https://www.google.com")

def test_extract_isin(provider):
    url = "https://www.amundietf.it/it/privati/products/equity/amundi-msci-world-swap-ucits-etf-eur-acc/lu1681043599"
    assert provider._extract_isin(url) == "LU1681043599"

def test_extract_isin_trailing_slash(provider):
    url = "https://www.amundietf.it/it/privati/products/equity/foo/lu1681043599/"
    assert provider._extract_isin(url) == "LU1681043599"

@patch("providers.amundi.requests.post")
def test_download_raw_posts_expected_payload(mock_post, provider):
    mock_post.return_value.status_code = 200
    mock_post.return_value.content = b'{"products": []}'

    url = "https://www.amundietf.it/it/privati/products/equity/foo/lu1681043599"
    provider._download_raw(url)

    args, kwargs = mock_post.call_args
    assert args[0] == provider.API_URL
    assert kwargs["json"]["productIds"] == ["LU1681043599"]
    assert "compositionFields" in kwargs["json"]["composition"]

def test_parse_raw_equity_and_bond_mapping(provider):
    payload = {
        "products": [{
            "composition": {
                "totalNumberOfInstruments": 3,
                "compositionData": [
                    {
                        "compositionCharacteristics": {
                            "isin": "NL0000235190", "name": "AIRBUS SE PARIS",
                            "sector": "Industrials", "countryOfRisk": "France",
                            "type": "EQUITY_ORDINARY", "weight": 0.0909
                        },
                        "weight": 0.0909
                    },
                    {
                        "compositionCharacteristics": {
                            "isin": "FR0013286192", "name": "FRANCE OAT 0.75% 25May28",
                            "sector": "Government", "countryOfRisk": "France",
                            "type": "GOVERNMENT", "weight": 0.0347
                        },
                        "weight": 0.0347
                    },
                    {
                        "compositionCharacteristics": {
                            "isin": None, "name": None,
                            "sector": None, "countryOfRisk": None,
                            "type": "CASH", "weight": -0.0002
                        },
                        "weight": -0.0002
                    }
                ]
            }
        }]
    }
    df = provider._parse_raw(json.dumps(payload).encode("utf-8"))

    assert len(df) == 3
    assert df.iloc[0]["ticker"] == "NL0000235190"
    assert df.iloc[0]["asset_class"] == "Equity"
    assert df.iloc[1]["asset_class"] == "Bond"
    assert df.iloc[2]["asset_class"] == "Liquidità"
    assert df.iloc[0]["weight"] == 0.0909

def test_parse_raw_bond_maturity_extracted_from_name(provider):
    # Amundi's API has no structured maturity field - it's embedded in the bond name.
    payload = {
        "products": [{
            "composition": {
                "totalNumberOfInstruments": 2,
                "compositionData": [
                    {
                        "compositionCharacteristics": {
                            "isin": "FR0013286192", "name": "FRANCE OAT 0.75% 25May28",
                            "sector": "Government", "countryOfRisk": "France",
                            "type": "GOVERNMENT", "weight": 0.0347
                        },
                        "weight": 0.0347
                    },
                    {
                        "compositionCharacteristics": {
                            "isin": "US912828XXXX", "name": "DBR 2.6 05/15/41",
                            "sector": "Government", "countryOfRisk": "Germany",
                            "type": "GOVERNMENT", "weight": 0.02
                        },
                        "weight": 0.02
                    }
                ]
            }
        }]
    }
    df = provider._parse_raw(json.dumps(payload).encode("utf-8"))

    # May 2028 and May 2041 are both several years out - just check the right decade
    assert df.iloc[0]["years_to_maturity"] > 0
    assert df.iloc[1]["years_to_maturity"] > df.iloc[0]["years_to_maturity"]

def test_parse_raw_equity_has_no_maturity_even_with_digits_in_name(provider):
    payload = {
        "products": [{
            "composition": {
                "totalNumberOfInstruments": 1,
                "compositionData": [{
                    "compositionCharacteristics": {
                        "isin": "US0378331005", "name": "3M CO",
                        "sector": "Industrials", "countryOfRisk": "United States",
                        "type": "EQUITY_ORDINARY", "weight": 0.01
                    },
                    "weight": 0.01
                }]
            }
        }]
    }
    df = provider._parse_raw(json.dumps(payload).encode("utf-8"))

    assert pd.isna(df.iloc[0]["years_to_maturity"])

def test_parse_raw_no_products_raises(provider):
    with pytest.raises(RuntimeError, match="No product data"):
        provider._parse_raw(b'{"products": []}')
