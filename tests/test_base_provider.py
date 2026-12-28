import pytest
import pandas as pd
from pathlib import Path
import sys
from unittest.mock import MagicMock, patch

# Ensure we can import from parent directory
sys.path.append(str(Path(__file__).parent.parent))

from providers.base import ETFProvider

class MockProvider(ETFProvider):
    """Concrete implementation for testing abstract base class"""
    def can_handle(self, url: str) -> bool:
        return "test" in url

    def _download_raw(self, url: str) -> bytes:
        return b"mock_data"

    def _parse_raw(self, raw_data: bytes) -> pd.DataFrame:
        # Return a DF that might be missing some columns to test validation
        return pd.DataFrame([
            {"ticker": "TEST", "weight": 10.0}
        ])

@pytest.fixture
def provider():
    return MockProvider()

@pytest.fixture
def temp_cache_dir(tmp_path):
    return tmp_path / "cache"

def test_validate_output_adds_missing_columns(provider):
    """Test that _validate_output adds missing columns like 'sector', 'country', etc."""
    df = pd.DataFrame([{"ticker": "TEST", "weight": 10.0}])
    
    validated_df = provider._validate_output(df)
    
    expected_cols = ["ticker", "name", "sector", "country", "asset_class", "weight"]
    for col in expected_cols:
        assert col in validated_df.columns
    
    assert validated_df.iloc[0]["sector"] == "Unknown"
    assert validated_df.iloc[0]["country"] == "Unknown"

def test_validate_output_adds_missing_maturity_as_nan(provider):
    """years_to_maturity is optional: providers that don't supply it get NaN, not a crash"""
    df = pd.DataFrame([{"ticker": "TEST", "weight": 10.0}])

    validated_df = provider._validate_output(df)

    assert "years_to_maturity" in validated_df.columns
    assert pd.isna(validated_df.iloc[0]["years_to_maturity"])

def test_validate_output_coerces_maturity_to_numeric(provider):
    df = pd.DataFrame([{"ticker": "TEST", "weight": 10.0, "years_to_maturity": "4.5"}])

    validated_df = provider._validate_output(df)

    assert validated_df.iloc[0]["years_to_maturity"] == pytest.approx(4.5)

def test_validate_output_handles_nans(provider):
    """Test that NaNs in string columns are converted to 'Unknown'"""
    df = pd.DataFrame([{
        "ticker": "TEST",
        "name": None,  # Should become "Unknown"
        "sector": "Tech",
        "country": None,
        "asset_class": "Equity",
        "weight": "5.5" # String, should be converted
    }])
    
    validated_df = provider._validate_output(df)
    
    assert validated_df.iloc[0]["name"] == "Unknown"
    assert validated_df.iloc[0]["country"] == "Unknown"
    assert validated_df.iloc[0]["weight"] == 5.5

def test_validate_output_normalizes_sector_by_asset_class(provider):
    """_validate_output wires sector values through providers.taxonomy.normalize_sector"""
    df = pd.DataFrame([
        {"ticker": "A", "sector": "Finanziari", "asset_class": "Equity", "weight": 5.0},
        {"ticker": "B", "sector": "Buoni Del Tesoro", "asset_class": "Bond", "weight": 5.0},
    ])

    validated_df = provider._validate_output(df)

    assert validated_df.iloc[0]["sector"] == "Financials"
    assert validated_df.iloc[1]["sector"] == "Government"

def test_validate_output_normalizes_asset_class_across_providers(provider):
    """_validate_output wires asset_class through providers.taxonomy.normalize_asset_class"""
    df = pd.DataFrame([
        {"ticker": "A", "asset_class": "Azionario", "weight": 5.0},
        {"ticker": "B", "asset_class": "Obbligazionario", "weight": 5.0},
        {"ticker": "C", "asset_class": "Equity", "weight": 5.0},
    ])

    validated_df = provider._validate_output(df)

    assert validated_df.iloc[0]["asset_class"] == "Equity"
    assert validated_df.iloc[1]["asset_class"] == "Bond"
    assert validated_df.iloc[2]["asset_class"] == "Equity"

def test_validate_output_normalizes_country_across_providers(provider):
    """_validate_output wires country through providers.taxonomy.normalize_country"""
    df = pd.DataFrame([
        {"ticker": "A", "country": "Stati Uniti", "weight": 5.0},
        {"ticker": "B", "country": "US", "weight": 5.0},
        {"ticker": "C", "country": "United States", "weight": 5.0},
    ])

    validated_df = provider._validate_output(df)

    assert (validated_df["country"] == "United States").all()

def test_fetch_holdings_uses_cache(provider, temp_cache_dir):
    """Test that fetch_holdings uses cached file if available"""
    url = "http://test.com/etf"
    
    # Pre-create cache file
    temp_cache_dir.mkdir(parents=True, exist_ok=True)
    
    # We need to know the safe name to create the file
    # The base class logic is: safe_name = re.sub(r"[^A-Za-z0-9]+", "_", urllib.parse.urlparse(url).path.strip("/"))
    # For "http://test.com/etf", path is "/etf", so safe_name is "etf"
    # But if path is short, it appends hash. Let's just mock the _download_raw method.
    
    with patch.object(provider, '_download_raw', return_value=b"fresh_data") as mock_download:
        # 1. Force download (use_cache=False) to create the file
        provider.fetch_holdings(url, temp_cache_dir, use_cache=False)
        assert mock_download.call_count == 1
        
        # 2. Now call with use_cache=True. Should NOT download again.
        provider.fetch_holdings(url, temp_cache_dir, use_cache=True)
        assert mock_download.call_count == 1 # Still 1, no new call

def test_fetch_holdings_forces_download(provider, temp_cache_dir):
    """Test that use_cache=False forces a download"""
    url = "http://test.com/etf"
    
    with patch.object(provider, '_download_raw') as mock_download:
        mock_download.return_value = b"data"
        
        # First run
        provider.fetch_holdings(url, temp_cache_dir, use_cache=True)
        
        # Second run with force download
        provider.fetch_holdings(url, temp_cache_dir, use_cache=False)
        
        # Should have been called twice (once for first run, once for forced second run)
        assert mock_download.call_count == 2


URL = "http://test.com/some-etf"

def _parse_or_fail(raw):
    if raw == b"bad":
        raise ValueError("bad file")
    return pd.DataFrame([{"ticker": raw.decode(), "weight": 1.0}])

@pytest.fixture
def picky_provider(provider):
    with patch.object(provider, "_parse_raw", side_effect=_parse_or_fail):
        yield provider

def test_bad_download_is_not_cached(picky_provider, temp_cache_dir):
    with patch.object(picky_provider, "_download_raw", side_effect=[b"bad", b"good"]):
        with pytest.raises(ValueError):
            picky_provider.fetch_holdings(URL, temp_cache_dir)
        df = picky_provider.fetch_holdings(URL, temp_cache_dir)
    assert df.iloc[0]["ticker"] == "good"

def test_failed_refresh_falls_back_to_previous_copy(picky_provider, temp_cache_dir):
    with patch.object(picky_provider, "_download_raw", side_effect=[b"good", b"bad"]):
        picky_provider.fetch_holdings(URL, temp_cache_dir)
        df = picky_provider.fetch_holdings(URL, temp_cache_dir, use_cache=False)
        again = picky_provider.fetch_holdings(URL, temp_cache_dir)

    assert df.iloc[0]["ticker"] == "good"
    assert df.attrs["refresh_error"] == "bad file"
    assert again.iloc[0]["ticker"] == "good"  # the good copy was not overwritten

def test_unreadable_cache_is_downloaded_again(picky_provider, temp_cache_dir):
    with patch.object(picky_provider, "_download_raw", side_effect=[b"good", b"new"]):
        picky_provider.fetch_holdings(URL, temp_cache_dir)
        next(temp_cache_dir.iterdir()).write_bytes(b"bad")
        df = picky_provider.fetch_holdings(URL, temp_cache_dir)
    assert df.iloc[0]["ticker"] == "new"

def test_holdings_without_weights_are_an_error(provider, temp_cache_dir):
    with patch.object(provider, "_parse_raw", return_value=pd.DataFrame()):
        with pytest.raises(ValueError, match="No holdings"):
            provider.fetch_holdings(URL, temp_cache_dir)
