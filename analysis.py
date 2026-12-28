"""Questions asked of the combined holdings (PortfolioManager's "all_holdings" view)."""
from typing import List

import numpy as np
import pandas as pd

from portfolio_manager import _stock_keys, is_equity_class


def fund_overlap(holdings: pd.DataFrame, funds: List[str]) -> pd.DataFrame:
    """
    Square matrix of how much each pair of equity funds has in common: for every stock,
    the smaller of its two weights, summed. 1.0 means identical, 0.0 nothing shared.
    Funds that are mostly not equity (e.g. bond funds) are left out.
    """
    in_funds = holdings[holdings["fund"].isin(funds)]
    equities = in_funds[is_equity_class(in_funds["asset_class"])]
    equity_share = equities.groupby("fund")["weight"].sum() / in_funds.groupby("fund")["weight"].sum()
    equity_funds = [f for f in dict.fromkeys(funds) if equity_share.get(f, 0) > 0.5]

    weights = (
        equities[equities["fund"].isin(equity_funds)]
        .pivot_table(index="stock", columns="fund", values="weight", aggfunc="sum", fill_value=0.0)
        .reindex(columns=equity_funds)
        .clip(lower=0)
    )
    weights = weights / weights.sum()
    return pd.DataFrame(
        [[np.minimum(weights[a], weights[b]).sum() for b in equity_funds] for a in equity_funds],
        index=equity_funds, columns=equity_funds, dtype=float,
    )


def exposure_by_fund(holdings: pd.DataFrame, dimension: str, value: str) -> pd.DataFrame:
    """Which positions an exposure comes from, as shares of the whole portfolio."""
    matching = holdings[holdings[dimension] == value]
    if dimension == "sector":  # a bond's "sector" is its type, not an industry
        matching = matching[is_equity_class(matching["asset_class"])]
    return (
        matching.groupby("fund")["weight"].sum().reset_index()
        .query("weight != 0").sort_values("weight", ascending=False)
    )


def compare_exposure(before: pd.DataFrame, after: pd.DataFrame, dimension: str,
                     equity_only: bool = False) -> pd.DataFrame:
    """
    Weight of each country/sector/stock/... in two sets of holdings, biggest change first.
    Stocks and sectors always look at equities only. With equity_only, weights are shares
    of each side's equity instead of the whole portfolio.
    """
    both = pd.concat({"before": before, "after": after}, names=["side"]).reset_index(level="side")
    both = both.reset_index(drop=True)
    if equity_only or dimension in ("stock", "sector"):
        both = both[is_equity_class(both["asset_class"])].copy()
    if equity_only:
        both["weight"] = both["weight"] / both.groupby("side")["weight"].transform("sum")
    if dimension == "stock":
        # Each side picked its own spelling for display, so match them up again
        both["stock"] = both.groupby(_stock_keys(both))["name"].transform("first")

    result = (
        both.groupby([dimension, "side"])["weight"].sum().unstack("side")
        .reindex(columns=["before", "after"]).fillna(0.0)
    )
    result["change"] = result["after"] - result["before"]
    result = result.sort_values("change", key=abs, ascending=False)
    return result.rename_axis(columns=None).reset_index()
