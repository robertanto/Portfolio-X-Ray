import pytest
from unittest.mock import MagicMock, patch
import pandas as pd
import sys
from pathlib import Path

# Ensure we can import from parent directory
sys.path.append(str(Path(__file__).parent.parent))

from providers.ishares import ISharesProvider

@pytest.fixture
def provider():
    return ISharesProvider()

def test_can_handle(provider):
    assert provider.can_handle("https://www.ishares.com/it/products/123")
    assert provider.can_handle("https://www.blackrock.com/us/products/456")
    assert not provider.can_handle("https://www.google.com")
    assert not provider.can_handle("https://www.vanguard.com")

@patch("providers.ishares.requests.get")
def test_get_csv_url_italian(mock_get, provider):
    # Mock the HTML response for an Italian page
    html_content = """
    <html>
        <body>
            <a href="/link/to/holdings.csv">Informazioni dettagliate sulle partecipazioni</a>
        </body>
    </html>
    """
    mock_get.return_value.status_code = 200
    mock_get.return_value.text = html_content

    url = "https://www.ishares.com/it/product"
    csv_url = provider._get_csv_url_from_page(url)
    
    assert csv_url == "https://www.ishares.com/link/to/holdings.csv"

@patch("providers.ishares.requests.get")
def test_get_csv_url_english(mock_get, provider):
    # Mock the HTML response for an English page
    html_content = """
    <html>
        <body>
            <a href="/link/to/holdings.csv">Detailed Holdings and Analytics</a>
        </body>
    </html>
    """
    mock_get.return_value.status_code = 200
    mock_get.return_value.text = html_content

    url = "https://www.ishares.com/us/product"
    csv_url = provider._get_csv_url_from_page(url)
    
    assert csv_url == "https://www.ishares.com/link/to/holdings.csv"

@patch("providers.ishares.requests.get")
def test_get_csv_url_not_found(mock_get, provider):
    mock_get.return_value.status_code = 200
    mock_get.return_value.text = "<html><body><a href='/other'>Other Link</a></body></html>"

    with pytest.raises(RuntimeError, match="CSV link not found"):
        provider._get_csv_url_from_page("https://www.ishares.com/fail")

def test_parse_raw(provider):
    # Sample CSV content (bytes)
    csv_content = b"""
Ticker dell'emittente,Nome,Settore,Area geografica,Asset Class,Ponderazione (%)
AAPL,Apple Inc,Tecnologia,Stati Uniti,Azionario,5.50
MSFT,Microsoft Corp,Tecnologia,Stati Uniti,Azionario,4.20
    """
    
    df = provider._parse_raw(csv_content)
    
    assert not df.empty
    assert len(df) == 2
    assert "ticker" in df.columns
    assert "weight" in df.columns
    assert df.iloc[0]["ticker"] == "AAPL"
    assert df.iloc[0]["weight"] == 0.055

def test_parse_raw_english(provider):
    # Sample CSV content (English headers)
    csv_content = b"""
Issuer Ticker,Name,Sector,Location,Asset Class,Weight (%)
NVDA,Nvidia Corp,Technology,United States,Equity,3.10
    """
    
    df = provider._parse_raw(csv_content)
    
    assert not df.empty
    assert len(df) == 1
    assert df.iloc[0]["ticker"] == "NVDA"
    assert df.iloc[0]["weight"] == 0.031
