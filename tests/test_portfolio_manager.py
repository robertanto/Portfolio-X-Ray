import pytest
import pandas as pd
import sys
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

# Ensure we can import from parent directory
sys.path.append(str(Path(__file__).parent.parent))

from portfolio_manager import PortfolioManager, NO_CURRENCY, _fund_label, _hedge_currency, is_equity_class, is_bond_class

@pytest.fixture
def mock_provider_factory():
    with patch("portfolio_manager.ProviderFactory") as mock:
        yield mock

def test_is_equity_class_does_not_match_obbligazionario():
    """Regression test: "Obbligazionario" (Italian for Bond) contains "azionario" as a
    literal substring, so a naive .str.contains("azionario") check wrongly flags bonds
    as equity. This must be an exact match instead."""
    series = pd.Series(["Azionario", "Obbligazionario", "Equity", "Bond", "Crypto"])
    result = is_equity_class(series)
    assert list(result) == [True, False, True, False, False]

def test_is_bond_class_matches_bond_and_obbligazionario():
    series = pd.Series(["Azionario", "Obbligazionario", "Equity", "Bond", "Crypto"])
    result = is_bond_class(series)
    assert list(result) == [False, True, False, True, False]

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
        {"ticker": "A", "name": "Asset A", "asset_class": "Azionario", "country": "US", "sector": "Tech", "weight": 0.5, "years_to_maturity": pd.NA},
        {"ticker": "B", "name": "Asset B", "asset_class": "Obbligazionario", "country": "EU", "sector": "Gov", "weight": 0.3, "years_to_maturity": pd.NA},
        {"ticker": "C", "name": "Asset C", "asset_class": "Crypto", "country": "Global", "sector": "Other", "weight": 0.2, "years_to_maturity": pd.NA}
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

def test_bond_maturity_distribution(mock_provider_factory):
    """Test that bonds are bucketed by time-to-maturity, with unknowns falling into 'N/A'"""
    manager = PortfolioManager([])
    manager.holdings = pd.DataFrame([
        {"ticker": "B1", "name": "Short Bond", "asset_class": "Bond", "country": "US", "sector": "Gov", "weight": 0.2, "years_to_maturity": 0.5},
        {"ticker": "B2", "name": "Mid Bond", "asset_class": "Bond", "country": "US", "sector": "Gov", "weight": 0.3, "years_to_maturity": 4.0},
        {"ticker": "B3", "name": "Long Bond", "asset_class": "Bond", "country": "US", "sector": "Gov", "weight": 0.2, "years_to_maturity": 25.0},
        {"ticker": "B4", "name": "Unknown Maturity Bond", "asset_class": "Bond", "country": "EU", "sector": "Gov", "weight": 0.3, "years_to_maturity": pd.NA},
    ])

    views = manager.get_aggregated_views()
    maturity = views["bond_by_maturity"].set_index("maturity_bucket")["weight_norm"]

    assert maturity["0-1y"] == pytest.approx(0.2)
    assert maturity["3-5y"] == pytest.approx(0.3)
    assert maturity["20y+"] == pytest.approx(0.2)
    assert maturity["N/A"] == pytest.approx(0.3)
    # Buckets should follow chronological order, not weight order
    assert list(views["bond_by_maturity"]["maturity_bucket"]) == ["0-1y", "3-5y", "20y+", "N/A"]

def test_bond_maturity_distribution_missing_column(mock_provider_factory):
    """Manual-assets-only portfolios never populate a 'years_to_maturity' column at all"""
    manager = PortfolioManager([])
    manager.holdings = pd.DataFrame([
        {"ticker": "GOLD", "name": "Gold", "asset_class": "Commodity", "country": None, "sector": None, "weight": 1.0},
    ])

    views = manager.get_aggregated_views()
    assert views["bond_by_maturity"].empty


def _stock_view(rows):
    manager = PortfolioManager([])
    manager.holdings = pd.DataFrame(
        rows, columns=["ticker", "name", "country", "weight"]
    ).assign(asset_class="Equity", sector="Tech")
    return manager.get_aggregated_views()["equity_by_stock"]

def test_same_stock_with_different_spellings_is_merged():
    view = _stock_view([
        ("AAPL", "APPLE INC", "United States", 0.4),
        ("AAPL", "APPLE", "United States", 0.2),
        ("US0378331005", "Apple Inc.", "United States", 0.4),
    ])
    assert len(view) == 1
    assert view.iloc[0]["weight_norm"] == pytest.approx(1.0)

def test_shared_ticker_merges_truncated_names_across_all_providers():
    view = _stock_view([
        ("CTSH", "COGNIZANT TECHNOLOGY SOLUTIONS COR", "United States", 0.4),
        ("CTSH", "COGNIZANT TECHNOLOGY SOLUTIONS CLA", "United States", 0.3),
        ("ISIN1", "Cognizant Technology Solutions Cla", "United States", 0.3),
    ])
    assert len(view) == 1

def test_different_stocks_are_not_merged():
    view = _stock_view([
        ("GOOGL", "ALPHABET INC CLASS A", "United States", 0.2),
        ("GOOG", "ALPHABET INC CLASS C", "United States", 0.2),
        ("8001", "ITOCHU CORP", "Japan", 0.2),
        ("8001", "OTHER 8001", "Hong Kong", 0.2),
        ("-", "NO TICKER ONE", "Italy", 0.1),
        ("-", "NO TICKER TWO", "Italy", 0.1),
    ])
    assert len(view) == 6

def _run_with_fund(mock_provider_factory, weights=(1.0,), attrs=None, error=None):
    provider = MagicMock()
    df = pd.DataFrame({"ticker": "A", "name": "A", "asset_class": "Equity", "weight": list(weights)})
    df.attrs.update(attrs or {})
    provider.fetch_holdings.return_value = df
    provider.fetch_holdings.side_effect = error
    mock_provider_factory.get_provider.return_value = provider
    manager = PortfolioManager([{"url": "http://x.com/my-fund/ie00b4l5y983", "weight": 0.29}])
    manager.fetch_and_process()
    return manager

def test_healthy_fund_raises_no_issue(mock_provider_factory):
    manager = _run_with_fund(mock_provider_factory, attrs={"downloaded_at": datetime.now()})
    assert manager.issues == []
    assert manager.sources[0]["fund"] == "My Fund"

def test_failed_fund_is_reported(mock_provider_factory):
    issues = _run_with_fund(mock_provider_factory, error=RuntimeError("503")).issues
    assert len(issues) == 1
    assert "My Fund" in issues[0] and "29.0%" in issues[0] and "503" in issues[0]

def test_incomplete_weights_are_reported(mock_provider_factory):
    issues = _run_with_fund(mock_provider_factory, weights=(0.5, 0.26)).issues
    assert len(issues) == 1 and "76.0%" in issues[0]

def test_old_data_is_reported(mock_provider_factory):
    attrs = {"downloaded_at": datetime.now() - timedelta(days=45)}
    issues = _run_with_fund(mock_provider_factory, attrs=attrs).issues
    assert len(issues) == 1 and "45 days old" in issues[0]

def test_failed_refresh_is_reported(mock_provider_factory):
    attrs = {"downloaded_at": datetime.now(), "refresh_error": "403 Forbidden"}
    issues = _run_with_fund(mock_provider_factory, attrs=attrs).issues
    assert len(issues) == 1 and "403 Forbidden" in issues[0]

def test_names_equal_only_without_suffix_stay_apart_across_countries():
    view = _stock_view([
        ("EQT", "EQT CORP", "United States", 0.5),
        ("EQT", "EQT", "Sweden", 0.5),
    ])
    assert len(view) == 2

def test_identical_names_merge_even_if_providers_disagree_on_country():
    view = _stock_view([
        ("LIN", "LINDE PLC", "United States", 0.5),
        ("IE000S9YS762", "Linde Plc", "Ireland", 0.5),
    ])
    assert len(view) == 1

@pytest.mark.parametrize("url, label", [
    ("https://www.blackrock.com/it/products/253743/ishares-sp-500-b-ucits-etf-acc-fund", "iShares S&P 500 B"),
    ("https://www.amundietf.it/it/equity/amundi-core-sp-500-swap-ucits-etf-acc/lu1135865084", "Amundi Core S&P 500 Swap"),
    ("https://etf.dws.com/en-lu/IE000Z9SJA06-s-p-500-ucits-etf-4c/", "Xtrackers S&P 500"),
])
def test_fund_labels_are_readable(url, label):
    assert _fund_label(url) == label

def test_different_funds_never_share_a_label():
    manager = PortfolioManager([])
    urls = ["http://x.com/1/world-ucits-acc", "http://x.com/2/world-ucits-dist"]
    assert [manager._label(u) for u in urls + urls] == ["World", "World (2)"] * 2

@pytest.mark.parametrize("item, expected", [
    ({"url": "http://x.com/world-ucits"}, None),
    ({"url": "http://x.com/bond-eur-hedged-ucits"}, "EUR"),
    ({"url": "http://x.com/global-bond", "currency": "eur"}, "EUR"),
])
def test_hedge_currency(item, expected):
    assert _hedge_currency(item) == expected

def test_currency_view_covers_hedged_funds_and_manual_assets(mock_provider_factory):
    provider = MagicMock()
    provider.fetch_holdings.side_effect = lambda **kwargs: pd.DataFrame({
        "ticker": ["A", "B"], "name": ["A", "B"], "asset_class": "Equity", "country": "Japan",
        "sector": "Energy", "currency": ["USD", "JPY"], "weight": [0.5, 0.5],
    })
    mock_provider_factory.get_provider.return_value = provider
    manager = PortfolioManager([
        {"url": "http://x.com/plain", "weight": 0.4},
        {"url": "http://x.com/hedged", "weight": 0.3, "currency": "EUR"},
        {"name": "Gold", "asset_class": "Commodity", "weight": 0.1},
        {"name": "Cash", "asset_class": "Liquidità", "weight": 0.1, "currency": "EUR"},
        {"name": "Other cash", "asset_class": "Liquidità", "weight": 0.1},
    ])
    manager.fetch_and_process()
    view = manager.get_aggregated_views()["global_by_currency"].set_index("currency")["weight"]
    assert view.to_dict() == pytest.approx({"USD": 0.2, "JPY": 0.2, "EUR": 0.4, NO_CURRENCY: 0.1, "Unknown": 0.1})

@pytest.mark.parametrize("one, other", [
    ("ELI LILLY", "ELI LILLY & CO"),
    ("VISA CLASS A", "VISA INC-CLASS A SHARES"),
    ("CROWDSTRIKE HOLDINGS CLASS A", "CROWDSTRIKE HOLDINGS INC - A"),
    ("AMPHENOL CORP CLASS A", "Amphenol Corp"),
    ("TEXAS INSTRUMENT", "TEXAS INSTRUMENTS  COM USD1"),
    ("PROLOGIS REIT", "PROLOGIS INC"),
])
def test_provider_spellings_of_one_stock_are_merged(one, other):
    assert len(_stock_view([("T1", one, "United States", 0.5), ("T2", other, "United States", 0.5)])) == 1

def test_name_without_class_is_not_guessed_when_there_are_several():
    view = _stock_view([
        ("GOOGL", "ALPHABET INC CLASS A", "United States", 0.4),
        ("GOOG", "ALPHABET INC-CL C", "United States", 0.3),
        ("X", "ALPHABET INC", "United States", 0.3),
    ])
    assert len(view) == 3
