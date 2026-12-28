import pytest
from unittest.mock import MagicMock, patch
import pandas as pd
import sys
from datetime import datetime, timedelta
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

def test_parse_raw_bond_maturity(provider):
    # iShares bond CSVs include a "Scadenza" (maturity date, DD/MM/YYYY) column
    date_5y = (datetime.now() + timedelta(days=365 * 5)).strftime("%d/%m/%Y")
    date_10y = (datetime.now() + timedelta(days=365 * 10)).strftime("%d/%m/%Y")
    csv_content = f"""
Ticker dell'emittente,Nome,Settore,Area Geografica,Asset Class,Ponderazione (%),Scadenza
TNOTE,TREASURY NOTE,Buoni Del Tesoro,Stati Uniti,Obbligazionario,0.24,{date_5y}
FNFS,FNMA 30YR,Agency Fixed Rate,Stati Uniti,Obbligazionario,0.24,{date_10y}
    """.encode("utf-8")

    df = provider._parse_raw(csv_content)

    assert "years_to_maturity" in df.columns
    assert df.iloc[0]["years_to_maturity"] == pytest.approx(5.0, abs=0.02)
    assert df.iloc[1]["years_to_maturity"] == pytest.approx(10.0, abs=0.02)

def test_parse_raw_maturity_placeholder_becomes_nan(provider):
    # Non-bond rows (e.g. money market instruments) export "-" instead of a date
    csv_content = b"""
Ticker dell'emittente,Nome,Settore,Area Geografica,Asset Class,Ponderazione (%),Scadenza
-,BLK ICS USD LEAF AGENCY DIST,Liquidita,Irlanda,Money Market,2.20,-
    """

    df = provider._parse_raw(csv_content)

    assert "years_to_maturity" in df.columns
    assert pd.isna(df.iloc[0]["years_to_maturity"])

def test_parse_raw_equity_has_no_maturity_column(provider):
    # Equity CSVs simply don't carry a maturity column at all
    csv_content = b"""
Ticker dell'emittente,Nome,Settore,Area geografica,Asset Class,Ponderazione (%)
AAPL,Apple Inc,Tecnologia,Stati Uniti,Azionario,5.50
    """

    df = provider._parse_raw(csv_content)
    assert "years_to_maturity" not in df.columns


HEADER_IT = "Ticker dell'emittente,Nome,Settore,Area Geografica,Asset Class,Valore di mercato,Ponderazione (%)\n"

def test_weights_come_from_market_value_when_published_ones_round_to_zero(provider):
    """Regression: 0.00-rounded rows made ~24% of Global Aggregate disappear"""
    rows = ['T,TREASURY,Buoni Del Tesoro,Stati Uniti,Obbligazionario,"600.000,00","60,00"']
    rows += ['X,CORP BOND,Elettrico,Stati Uniti,Obbligazionario,"4,00","0,00"'] * 100_000
    df = provider._parse_raw((HEADER_IT + "\n".join(rows)).encode("utf-8"))

    assert df["weight"].sum() == pytest.approx(1.0)
    assert df["weight"].iloc[1:].sum() == pytest.approx(0.4)

def test_published_weights_kept_when_market_value_disagrees(provider):
    csv = HEADER_IT + 'A,A,IT,Italia,Azionario,"100,00","80,00"\nB,B,IT,Italia,Azionario,"100,00","20,00"\n'
    df = provider._parse_raw(csv.encode("utf-8"))
    assert list(df["weight"]) == pytest.approx([0.8, 0.2])

def test_english_market_values_use_english_number_format(provider):
    csv = (
        "Issuer Ticker,Name,Sector,Location,Asset Class,Market Value,Weight (%)\n"
        'A,A,IT,Italy,Equity,"1,500.50",75.01\nB,B,IT,Italy,Equity,"500.00",24.99\n'
    )
    df = provider._parse_raw(csv.encode("utf-8"))
    assert list(df["weight"]) == pytest.approx([1500.5 / 2000.5, 500 / 2000.5])

def test_parse_raw_rejects_non_holdings_file(provider):
    with pytest.raises(ValueError, match="no weight column"):
        provider._parse_raw(b"<html>maintenance</html>")

def test_currency_is_read_from_italian_and_english_files(provider):
    it = "Ticker dell'emittente,Nome,Ponderazione (%),Valuta di mercato\nA,A,5.0,JPY\n"
    en = "Issuer Ticker,Name,Weight (%),Market Currency\nA,A,5.0,JPY\n"
    for csv in (it, en):
        assert provider._parse_raw(csv.encode())["currency"].tolist() == ["JPY"]
