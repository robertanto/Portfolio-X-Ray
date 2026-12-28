import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.append(str(Path(__file__).parent.parent))

from analysis import active_share, breakdown, fund_overlap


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


def side(*rows):
    """Rows of (fund, ticker, name, asset_class, country, sector, weight)"""
    df = pd.DataFrame(rows, columns=["fund", "ticker", "name", "asset_class", "country", "sector", "weight"])
    return df.assign(stock=df["name"], years_to_maturity=None)


BEFORE = side(
    ("World", "AAPL", "APPLE INC", "Equity", "United States", "IT", 0.6),
    ("Bunds", "B", "BUND", "Bond", "Germany", "IT", 0.4),  # a bond's "sector" is its type
)
AFTER = side(
    ("World", "AAPL", "APPLE", "Equity", "United States", "IT", 0.2),
    ("Tech", "AAPL", "APPLE", "Equity", "United States", "IT", 0.1),
    ("World", "SAP", "SAP", "Equity", "Germany", "IT", 0.7),
)


def by_label(entries):
    return {e["label"]: e for e in entries}


def test_breakdown_adds_up_by_fund_and_is_sorted():
    entries = breakdown(AFTER, "stock")
    assert [e["label"] for e in entries] == ["SAP", "APPLE"]
    assert by_label(entries)["APPLE"]["funds"] == pytest.approx({"World": 0.2, "Tech": 0.1})


def test_sector_breakdown_only_counts_equities():
    entries = breakdown(BEFORE, "equity_sector")
    assert entries[0]["funds"] == pytest.approx({"World": 1.0})


def test_breakdown_includes_what_only_one_side_has():
    entries = by_label(breakdown(AFTER, "asset_class", BEFORE))
    assert (entries["Bond"]["weight"], entries["Bond"]["reference"]) == pytest.approx((0.0, 0.4))
    assert (entries["Equity"]["weight"], entries["Equity"]["reference"]) == pytest.approx((1.0, 0.6))


def test_breakdown_matches_stocks_spelled_differently_on_each_side():
    entries = breakdown(AFTER, "stock", BEFORE)
    assert len(entries) == 2
    apple = next(e for e in entries if "APPLE" in e["label"])
    assert (apple["weight"], apple["reference"]) == pytest.approx((0.3, 1.0))


def test_equity_breakdown_rescales_each_side():
    entries = by_label(breakdown(AFTER, "equity_country", BEFORE))
    assert entries["United States"]["reference"] == pytest.approx(1.0)
    assert sum(e["weight"] for e in entries.values()) == pytest.approx(1.0)


def test_active_share():
    assert active_share(AFTER, BEFORE) == pytest.approx(0.7)
    assert active_share(BEFORE, BEFORE) == pytest.approx(0.0)
    assert active_share(BEFORE, BEFORE[BEFORE["asset_class"] == "Bond"]) is None
