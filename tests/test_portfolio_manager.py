import pytest
import pandas as pd
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

# Ensure we can import from parent directory
sys.path.append(str(Path(__file__).parent.parent))

from portfolio_manager import PortfolioManager

@pytest.fixture
def mock_provider_factory():
    with patch("portfolio_manager.ProviderFactory") as mock:
        yield mock

def test_manual_assets_processing():
    """Test that manual assets are correctly converted to a DataFrame"""
    config = [
        {"name": "Bitcoin", "asset_class": "Crypto", "weight": 0.1},
        {"name": "Cash", "asset_class": "Liquidità", "weight": 0.2}
    ]
    
    manager = PortfolioManager(config)
    manager.fetch_and_process()
    
    df = manager.holdings
    assert len(df) == 2
    assert df.iloc[0]["name"] == "Bitcoin"
    assert df.iloc[0]["weight"] == 0.1
    assert df.iloc[1]["asset_class"] == "Liquidità"

def test_etf_processing_and_weighting(mock_provider_factory):
    """Test that ETFs are fetched and their weights are scaled by the portfolio allocation"""
    config = [
        {"url": "http://ishares.com/etf1", "weight": 0.5}
    ]
    
    # Mock the provider and its return value
    mock_provider = MagicMock()
    mock_provider.fetch_holdings.return_value = pd.DataFrame([
        {"ticker": "AAPL", "name": "Apple", "asset_class": "Equity", "weight": 0.6}, # 60% of ETF
        {"ticker": "MSFT", "name": "Microsoft", "asset_class": "Equity", "weight": 0.4} # 40% of ETF
    ])
    mock_provider_factory.get_provider.return_value = mock_provider
    
    manager = PortfolioManager(config)
    manager.fetch_and_process()
    
    df = manager.holdings
    
    # Expected: 
    # AAPL weight = 0.6 * 0.5 (portfolio weight) = 0.3
    # MSFT weight = 0.4 * 0.5 (portfolio weight) = 0.2
    
    assert len(df) == 2
    assert df.iloc[0]["ticker"] == "AAPL"
    assert df.iloc[0]["weight"] == 0.3
    assert df.iloc[1]["weight"] == 0.2

def test_aggregation_views(mock_provider_factory):
    """Test that get_aggregated_views returns correct groupings"""
    config = [{"name": "Manual", "asset_class": "Equity", "weight": 1.0}]
    
    manager = PortfolioManager(config)
    # Manually inject holdings to skip fetch logic for this test
    manager.holdings = pd.DataFrame([
        {"ticker": "A", "name": "Asset A", "asset_class": "Azionario", "country": "US", "sector": "Tech", "weight": 0.5},
        {"ticker": "B", "name": "Asset B", "asset_class": "Obbligazionario", "country": "EU", "sector": "Gov", "weight": 0.3},
        {"ticker": "C", "name": "Asset C", "asset_class": "Crypto", "country": "Global", "sector": "Other", "weight": 0.2}
    ])
    
    views = manager.get_aggregated_views()
    
    # Check Global Asset View
    global_asset = views["global_by_asset"]
    assert len(global_asset) == 3
    assert global_asset[global_asset["asset_class"] == "Azionario"]["weight"].values[0] == 0.5
    
    # Check Equity View
    # Note: Logic in manager normalizes equity weights to 100% of equity portion
    # Here we have only 1 equity item, so it should be 1.0 (100%)
    equity_sector = views["equity_by_sector"]
    assert not equity_sector.empty
    assert equity_sector.iloc[0]["weight_norm"] == 1.0
    
    # Check Bond View
    bond_country = views["bond_by_country"]
    assert not bond_country.empty
    assert bond_country.iloc[0]["weight_norm"] == 1.0
