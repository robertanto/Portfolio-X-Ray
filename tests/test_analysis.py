import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.append(str(Path(__file__).parent.parent))

from analysis import exposure_by_fund, fund_overlap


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
