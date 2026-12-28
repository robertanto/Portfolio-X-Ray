import sys
from datetime import date
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pytest

sys.path.append(str(Path(__file__).parent.parent))

import market
from market import GOLD, SP500, WORLD, Market, asset_key, extend, manual_kind, monthly_returns, to_euro
from providers.amundi import AmundiProvider
from providers.base import adjust_splits
from providers.ishares import ISharesProvider
from providers.xtrackers import XtrackersProvider

TODAY = date(2026, 12, 29)


def daily(*values, start="2026-06-01"):
    return pd.Series(values, index=pd.bdate_range(start, periods=len(values)), dtype=float)


# --- Repairing prices

@pytest.mark.parametrize("before, after, expected", [
    (559.07, 5.624, 5.5907),   # 100 for 1, on a day the market moved too
    (10.0, 20.1, 20.0),        # reverse split, 1 for 2
    (163.06, 142.63, 163.06),  # 16 March 2020 really was a bad day
])
def test_splits_are_undone_but_crashes_are_not(before, after, expected):
    prices = adjust_splits([["2026-01-01", before], ["2026-01-02", after]])
    assert prices[0][1] == pytest.approx(expected)
    assert prices[1][1] == after


def test_two_splits_add_up():
    prices = adjust_splits([["a", 1000.0], ["b", 100.0], ["c", 50.0]])
    assert [p for _, p in prices] == pytest.approx([50.0, 50.0, 50.0])


def test_prices_are_converted_to_euro():
    assert list(to_euro(daily(110, 120), "USD", daily(1.1, 1.2))) == pytest.approx([100, 100])
    assert list(to_euro(daily(110, 120), "EUR", None)) == [110, 120]


def test_silent_switch_from_euro_to_dollars_is_undone():
    prices = daily(100, 101, 101 * 1.15, 102 * 1.15)
    world = daily(50, 50.5, 50.5, 51)
    assert list(to_euro(prices, "USD", daily(1.15, 1.15, 1.15, 1.15), world)) == pytest.approx([100, 101, 101, 102])


def test_big_move_shared_with_the_market_is_not_a_currency_switch():
    prices = daily(100, 115)
    assert list(to_euro(prices, "USD", daily(1.15, 1.15), daily(50, 57))) == pytest.approx([100 / 1.15, 100])


def test_exchange_rate_before_a_holiday_is_used():
    rate = daily(1.1, 1.2)
    assert to_euro(daily(120, start="2026-06-05"), "USD", rate).iloc[0] == pytest.approx(100)


# --- Months

def test_current_and_half_empty_months_are_left_out():
    days = {"2026-08-31": 100, "2026-09-30": 110, "2026-10-12": 500, "2026-11-30": 121, "2026-12-24": 900}
    returns = monthly_returns(pd.Series(days.values(), index=pd.to_datetime(list(days)), dtype=float), TODAY)
    assert returns["2026-09"] == pytest.approx(0.1)
    assert returns[["2026-10", "2026-11"]].isna().all()  # nothing is known about October's end
    assert str(returns.index[-1]) == "2026-11"


def months(values, end="2026-11"):
    return pd.Series(values, index=pd.period_range(end=end, periods=len(values), freq="M"), dtype=float)


MOVES = [0.01, -0.02, 0.03, 0.015, -0.01, 0.02, -0.03, 0.04, 0.0, 0.01, -0.015, 0.025] * 3


def test_young_fund_is_extended_with_what_moved_like_it():
    young = months([m * 1.02 for m in MOVES[-14:]])
    opposite = months([-m for m in MOVES])
    longer, name = extend(young, {"the opposite": opposite, "a twin": months(MOVES)})
    assert name == "a twin"
    assert len(longer) == len(MOVES)
    assert longer.iloc[-1] == young.iloc[-1] and longer.iloc[0] == MOVES[0]


def test_young_fund_like_nothing_else_stays_short():
    young = months(MOVES[-14:])
    longer, name = extend(young, {"the opposite": months([-m for m in MOVES])})
    assert name is None and len(longer) == 14


def test_a_few_months_are_not_enough_to_find_a_twin():
    assert extend(months(MOVES[-5:]), {"a twin": months(MOVES)})[1] is None


# --- What each provider publishes

ISHARES_PAGE = """
<div class="product-data-item col-priceEarnings"><div class="caption">Rapporto P/E <div>al 24/12/2026</div></div><div class="data">27,36</div></div>
<div class="product-data-item col-priceBook"><div class="data">-</div></div>
<div class="product-data-item col-emeaMgt"><div class="data">0,07%</div></div>
<div class="product-data-item col-yieldToMaturity"><div class="data">9,99%</div></div>
<div class="product-data-item col-fxHedgedYieldShareClass"><div class="data">4.09%</div></div>
<div class="product-data-item col-seriesBaseCurrencyCode"><div class="data">USD</div></div>
<div class="product-data-item col-useOfProfitsCode"><div class="data">A Distribuzione</div></div>
<script>var navData = [{x:Date.UTC(2026,0,2),y:Number((5.5).toFixed(2)),formattedX: "02/01/2026"}];CHARTS</script>
"""


def test_ishares_facts_and_prices():
    growth = 'var performanceData = [{x:Date.UTC(2026,11,24),y:Number((10000.5).toFixed(2)),formattedX: "x"}];'
    data = ISharesProvider._parse_market(ISHARES_PAGE.replace("CHARTS", growth))
    assert (data["pe"], data["pb"], data["ter"]) == (27.36, None, 0.0007)
    assert data["yield"] == 0.0409  # the hedged one
    assert (data["currency"], data["as_of"]) == ("USD", "2026-12-24")
    assert data["prices"] == [["2026-12-24", 10000.5]]  # months count from 0
    assert data["distributing"] is False


def test_ishares_price_without_dividends_says_so():
    data = ISharesProvider._parse_market(ISHARES_PAGE.replace("CHARTS", ""))
    assert data["prices"] == [["2026-01-02", 5.5]]
    assert data["distributing"] is True


def test_amundi_facts_and_prices():
    data = AmundiProvider._parse_market({"products": [{
        "characteristics": {"TER": 0.05, "CURRENCY": "USD", "DISTRIBUTION_POLICY": "Capitalisation"},
        "historics": [{"indicator": "officialNav", "historicalData": [{"date": 1609718400000, "data": 203.5}]}],
    }]})
    assert data == {"currency": "USD", "ter": 0.0005, "distributing": False, "prices": [["2021-01-04", 203.5]]}


def test_xtrackers_prices():
    answer = {
        "seriesConfiguration": [{"identifier": "S&P 500 INDEX (USD)"}, {"identifier": "NAV (USD)"}],
        "values": [[1654646400000, [[7600.55, 7600.55, 0], [7.6, 7.6, 0]]]],
    }
    data = XtrackersProvider._parse_market(answer, "IE000Z9SJA06-s-p-500-ucits-etf-1d")
    assert data == {"currency": "USD", "distributing": True, "prices": [["2022-06-08", 7.6]]}
    with pytest.raises(ValueError):
        XtrackersProvider._parse_market({}, "x")


# --- Putting it together

@pytest.mark.parametrize("position, kind", [
    ({"name": "Gold", "asset_class": "Commodity"}, "gold"),
    ({"name": "Goldman loan", "asset_class": "Bond"}, "bond"),
    ({"name": "Bitcoin", "asset_class": "Crypto"}, "bitcoin"),
    ({"name": "Ethereum", "asset_class": "Crypto"}, "other"),
    ({"name": "Conto", "asset_class": "Liquidità"}, "cash"),
    ({"name": "BTP", "asset_class": "Obbligazionario"}, "bond"),
    ({"name": "Eni", "asset_class": "Azionario"}, "equity"),
])
def test_manual_assets_are_recognised(position, kind):
    assert manual_kind(position) == kind


def _prices(scale=1.0, wobble=0.0, start="2010-01-01"):
    """Daily euro prices up to 24 December 2026 that move with a common market."""
    days = pd.bdate_range("2010-01-01", "2026-12-24")
    price, rows = 100.0, []
    for i, day in enumerate(days):
        price *= 1 + scale * (0.012 if (i // 21) % 3 else -0.02) / 21 + wobble * (1 if (i // 21) % 2 else -1) / 21
        if str(day.date()) >= start:
            rows.append([str(day.date()), price])
    return rows


FUND = "https://www.ishares.com/products/1/my-fund"
FUNDS = {
    WORLD: {"currency": "EUR", "pe": 25.0, "prices": _prices(wobble=0.01)},
    SP500: {"currency": "EUR", "pe": 27.0, "prices": _prices(wobble=-0.01)},
    GOLD: {"currency": "EUR", "prices": _prices(0.1)},
    FUND: {"currency": "EUR", "prices": _prices(wobble=-0.01, start="2024-01-15")},
}


@pytest.fixture
def describe(monkeypatch):
    def fetch(self, url, cache_dir, use_cache=True):
        if url not in funds:
            raise RuntimeError("503")
        return funds[url]

    def ecb(name, series, use_cache):
        if name in broken:
            raise RuntimeError("ECB is down")
        return pd.Series(2.4, index=pd.date_range("2010-01-31", "2026-11-30", freq="ME"))

    funds, broken = dict(FUNDS), set()
    monkeypatch.setattr(market, "_ecb", ecb)

    def run(positions, profiles=None, without=(), ecb_without=()):
        for url in without:
            funds.pop(url)
        broken.update(ecb_without)
        with patch.object(ISharesProvider, "fetch_market", fetch):
            return Market(today=TODAY).describe(positions, profiles or {FUND: {"equity": 1.0}})
    return run


def test_everything_lines_up_by_month(describe):
    result = describe([{"url": FUND, "weight": 0.5}, {"name": "Cash", "asset_class": "Liquidità", "weight": 0.5}])
    assert (result["months"][0], result["months"][-1], len(result["months"])) == ("2016-12", "2026-11", 120)
    assert all(len(a["returns"]) == 120 for a in result["assets"].values())
    assert result["cash"] == pytest.approx([0.002] * 120)
    assert result["cash_rate"] == pytest.approx(0.024)
    assert result["issues"] == []


def test_young_fund_says_what_stands_in_for_it(describe):
    asset = describe([{"url": FUND, "weight": 1}])["assets"][FUND]
    assert (asset["since"], asset["stand_in"]) == ("2024-02", "the S&P 500")
    assert None not in asset["returns"]


def test_missing_pe_is_borrowed_from_the_index_the_fund_follows(describe):
    result = describe([{"url": FUND, "weight": 1}, {"name": "Eni", "asset_class": "Azionario", "weight": 0}])
    assert result["assets"][FUND]["valued_like"] == SP500
    assert result["assets"][SP500]["pe"] == 27.0
    assert result["assets"]["Eni|Azionario|"]["valued_like"] == WORLD
    assert result["assets"][WORLD]["valued_like"] is None


def test_what_cannot_be_loaded_is_reported_and_the_rest_still_works(describe):
    result = describe([{"url": FUND, "weight": 1}, {"name": "Gold", "asset_class": "Commodity", "weight": 1}],
                      without=[FUND], ecb_without=["ecb_euribor"])
    assert result["cash_rate"] is None and set(result["cash"]) == {None}
    assert set(result["assets"][FUND]["returns"]) == {None}
    assert None not in result["assets"]["Gold|Commodity|"]["returns"]
    assert any("My Fund" in i and "503" in i for i in result["issues"])
    assert any("cash rate" in i for i in result["issues"])


def test_market_files_are_cached_and_survive_a_failed_refresh(tmp_path):
    good = {"currency": "EUR", "prices": [["2026-01-01", 1.0], ["2026-01-02", 0]]}
    provider = ISharesProvider()
    with patch.object(ISharesProvider, "_download_market", return_value=good) as download:
        first = provider.fetch_market(FUND, tmp_path)
        assert first["prices"] == [["2026-01-01", 1.0]]  # a zero is a gap, not a price
        assert provider.fetch_market(FUND, tmp_path) == first
        assert download.call_count == 1
    with patch.object(ISharesProvider, "_download_market", side_effect=RuntimeError("503")):
        assert provider.fetch_market(FUND, tmp_path, use_cache=False) == first


def test_key_ignores_the_weight():
    assert asset_key({"url": FUND, "weight": 1}) == FUND
    assert asset_key({"name": "Gold", "asset_class": "Commodity", "weight": 0.1}) == "Gold|Commodity|"
