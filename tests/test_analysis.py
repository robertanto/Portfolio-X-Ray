import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.append(str(Path(__file__).parent.parent))

from analysis import compare_exposure, exposure_by_fund, fund_overlap


def holdings(*rows):
    """Rows of (fund, stock, asset_class, country, sector, weight)"""
    return pd.DataFrame(rows, columns=["fund", "stock", "asset_class", "country", "sector", "weight"])


HOLDINGS = holdings(
    ("Big", "APPLE", "Equity", "United States", "IT", 0.30),
    ("Big", "SHELL", "Equity", "United Kingdom", "Energy", 0.30),
    ("Small", "APPLE", "Equity", "United States", "IT", 0.05),
    ("Small", "NESTLE", "Equity", "Switzerland", "Staples", 0.15),
    ("Bonds", None, "Bond", "United States", "Corporate", 0.19),
    ("Bonds", "FUND", "Equity", "Ireland", "IT", 0.01),
)


def test_overlap_ignores_how_much_of_each_fund_is_owned():
    matrix = fund_overlap(HOLDINGS, ["Big", "Small", "Bonds"])
    assert list(matrix.columns) == ["Big", "Small"]  # the bond fund is left out
    assert matrix.loc["Big", "Big"] == pytest.approx(1.0)
    assert matrix.loc["Big", "Small"] == pytest.approx(0.25)  # min(50%, 25%) in Apple
    assert matrix.loc["Small", "Big"] == pytest.approx(0.25)


def test_overlap_without_equity_funds_is_empty():
    assert fund_overlap(HOLDINGS, []).empty


def test_exposure_by_fund_adds_up_and_is_sorted():
    parts = exposure_by_fund(HOLDINGS, "stock", "APPLE")
    assert list(parts["fund"]) == ["Big", "Small"]
    assert list(parts["weight"]) == pytest.approx([0.30, 0.05])


def test_sector_exposure_only_counts_equities():
    mixed = pd.concat([HOLDINGS, holdings(("Bonds", None, "Bond", "Italy", "IT", 0.5))])
    assert exposure_by_fund(mixed, "sector", "IT")["weight"].sum() == pytest.approx(0.36)


def side(*rows):
    """Rows of (ticker, name, asset_class, country, weight)"""
    df = pd.DataFrame(rows, columns=["ticker", "name", "asset_class", "country", "weight"])
    return df.assign(stock=df["name"], sector="IT")


BEFORE = side(("AAPL", "APPLE INC", "Equity", "United States", 0.6), ("B", "BUND", "Bond", "Germany", 0.4))
AFTER = side(("AAPL", "APPLE", "Equity", "United States", 0.3), ("SAP", "SAP", "Equity", "Germany", 0.7))


def test_compare_shows_biggest_change_first_including_new_and_removed():
    table = compare_exposure(BEFORE, AFTER, "asset_class").set_index("asset_class")
    assert list(table.columns) == ["before", "after", "change"]
    assert table.loc["Bond"].tolist() == pytest.approx([0.4, 0.0, -0.4])
    assert table.loc["Equity"].tolist() == pytest.approx([0.6, 1.0, 0.4])
    assert compare_exposure(BEFORE, AFTER, "stock")["change"].abs().is_monotonic_decreasing


def test_compare_matches_stocks_spelled_differently_on_each_side():
    table = compare_exposure(BEFORE, AFTER, "stock").set_index("stock")
    assert len(table) == 2
    assert table.loc["APPLE INC", "change"] == pytest.approx(-0.3)


def test_compare_equity_only_rescales_each_side():
    table = compare_exposure(BEFORE, AFTER, "country", equity_only=True).set_index("country")
    assert table.loc["United States", "before"] == pytest.approx(1.0)
    assert table["after"].sum() == pytest.approx(1.0)


def test_comparing_a_portfolio_with_itself_shows_no_change():
    assert (compare_exposure(BEFORE, BEFORE, "country")["change"] == 0).all()
