"""Questions asked of the combined holdings (PortfolioManager's "all_holdings" view)."""
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

from portfolio_manager import MATURITY_BUCKET_ORDER, _bucket_maturity, _stock_keys, is_bond_class, is_equity_class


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


# Name -> (holdings column, which part of the portfolio it describes). Equity and bond
# breakdowns are shares of that part, the others of the whole portfolio.
BREAKDOWNS = {
    "asset_class": ("asset_class", None),
    "country": ("country", None),
    "currency": ("currency", None),
    "equity_sector": ("sector", "equity"),
    "equity_country": ("country", "equity"),
    "stock": ("stock", "equity"),
    "bond_type": ("sector", "bond"),
    "bond_country": ("country", "bond"),
    "bond_maturity": ("maturity", "bond"),
}


def _scoped(holdings: pd.DataFrame, scope: Optional[str]) -> pd.DataFrame:
    """The equity or bond part, rescaled to 100%; or everything, unscaled."""
    if scope is None:
        return holdings.copy()
    is_member = is_equity_class if scope == "equity" else is_bond_class
    part = holdings[is_member(holdings["asset_class"])].copy()
    total = part["weight"].sum()
    return part.assign(weight=part["weight"] / total) if total > 0 else part.iloc[0:0]


def breakdown(holdings: pd.DataFrame, name: str, reference: Optional[pd.DataFrame] = None) -> List[Dict]:
    """
    One entry per country/sector/stock/...: its weight, the same weight in the reference
    portfolio (None without one), and how much each fund contributes. Largest first,
    except maturities, which stay in chronological order.
    """
    column, scope = BREAKDOWNS[name]
    sides = {"now": _scoped(holdings, scope)}
    if reference is not None:
        sides["reference"] = _scoped(reference, scope)
    both = pd.concat(sides, names=["side"]).reset_index(level="side").reset_index(drop=True)
    if both.empty:
        return []
    if column == "maturity":
        both["maturity"] = both["years_to_maturity"].apply(_bucket_maturity)
    if column == "stock" and reference is not None:
        both["stock"] = both.groupby(_stock_keys(both))["name"].transform("first")

    now = both[both["side"] == "now"]
    weights = now.groupby(column)["weight"].sum()
    before = both[both["side"] == "reference"].groupby(column)["weight"].sum()
    by_fund: Dict[str, Dict[str, float]] = {}
    for (label, fund), weight in now.groupby([column, "fund"])["weight"].sum().items():
        if abs(weight) >= 1e-6:
            by_fund.setdefault(label, {})[fund] = float(weight)

    entries = [
        {
            "label": label,
            "weight": float(weights.get(label, 0.0)),
            "reference": None if reference is None else float(before.get(label, 0.0)),
            "funds": by_fund.get(label, {}),
        }
        for label in weights.index.union(before.index)
    ]
    entries = [e for e in entries if abs(e["weight"]) >= 5e-5 or abs(e["reference"] or 0) >= 5e-5]
    if column == "maturity":
        return sorted(entries, key=lambda e: MATURITY_BUCKET_ORDER.index(e["label"]))
    return sorted(entries, key=lambda e: max(e["weight"], 0), reverse=True)
