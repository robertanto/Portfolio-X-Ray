"""
Price history and fund facts, for questions about value, return and risk.

Everything is in euro and monthly: funds publish prices at different times of day, which
would make daily moves look less related than they are.
"""
import csv
import io
import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from typing import Callable, Dict, List, Optional, Tuple

import pandas as pd
import requests

from portfolio_manager import DATA_DIR, _fund_label
from providers.factory import ProviderFactory

logger = logging.getLogger(__name__)

MARKET_DIR = DATA_DIR / "market"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; PortfolioBot/1.0)"}
ECB_URL = "https://data-api.ecb.europa.eu/service/data/{series}?format=csvdata&detail=dataonly&startPeriod=2010-01-01"
BITCOIN_URL = "https://api.binance.com/api/v3/klines?symbol=BTCUSDT&interval=1M&limit=1000&startTime=0"

_BLACKROCK = "https://www.blackrock.com/it/investitori-privati/products/"
WORLD = _BLACKROCK + "251882/ishares-msci-world-ucits-etf-acc-fund"
SP500 = _BLACKROCK + "253743/ishares-sp-500-b-ucits-etf-acc-fund"
GLOBAL_BONDS = _BLACKROCK + "291770/ishares-core-global-aggregate-bond-ucits-etf"
GOLD = _BLACKROCK + "258441/ishares-physical-gold-etc"

MONTHS = 120            # history sent to the app
LONG_ENOUGH = 84        # months of its own prices from which a fund needs no stand-in
MIN_OVERLAP = 12        # months a stand-in must be compared over...
MIN_CORRELATION = 0.95  # ...and how closely it must have moved with the fund
SAME_INDEX = 0.99       # correlation from which two funds can be said to follow the same index
US_SHARE = 0.68         # of MSCI World, about its average since 2020
MONTH_END_GAP = 10      # days: a month whose last price is older than this is incomplete


def _cached(name: str, use_cache: bool, download: Callable[[], List]) -> List:
    """A small download kept as JSON. The previous copy survives a failed refresh."""
    path = MARKET_DIR / f"{name}.json"
    if use_cache and path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    try:
        rows = download()
        if not rows:
            raise ValueError(f"{name}: no data")
    except Exception as e:
        if not path.exists():
            raise
        logger.warning(f"Could not refresh {name}, using the previous copy. Error: {e}")
        return json.loads(path.read_text(encoding="utf-8"))
    MARKET_DIR.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rows), encoding="utf-8")
    return rows


def _series(rows: List) -> pd.Series:
    series = pd.Series({pd.Timestamp(day): float(value) for day, value in rows}, dtype=float)
    return series.sort_index()


def _ecb(name: str, series: str, use_cache: bool) -> pd.Series:
    def download():
        response = requests.get(ECB_URL.format(series=series), headers=HEADERS, timeout=60)
        response.raise_for_status()
        rows = csv.DictReader(io.StringIO(response.text))
        return [[r["TIME_PERIOD"], float(r["OBS_VALUE"])] for r in rows if r["OBS_VALUE"]]
    return _series(_cached(name, use_cache, download))


def _exchange_rate(currency: str, use_cache: bool) -> pd.Series:
    """Units of the currency per euro."""
    if not re.fullmatch(r"[A-Z]{3}", currency):
        raise ValueError(f"unknown price currency {currency!r}")
    return _ecb(f"ecb_{currency.lower()}", f"EXR/D.{currency}.EUR.SP00.A", use_cache)


def _bitcoin(use_cache: bool) -> pd.Series:
    """Month-end price in US dollars (in fact in USDT, a token kept at one dollar)."""
    def download():
        response = requests.get(BITCOIN_URL, headers=HEADERS, timeout=60)
        response.raise_for_status()
        # Each row opens a month; its close belongs to that month's last day
        return [[str((pd.Timestamp(r[0], unit="ms") + pd.offsets.MonthEnd(0)).date()), float(r[4])] for r in response.json()]
    return _series(_cached("bitcoin", use_cache, download))


def _at(rate: pd.Series, days: pd.DatetimeIndex) -> pd.Series:
    """The rate on each day, or the latest before it."""
    return rate.reindex(rate.index.union(days)).ffill().reindex(days)


def to_euro(prices: pd.Series, currency: str, rate: Optional[pd.Series], world: Optional[pd.Series] = None) -> pd.Series:
    """
    Convert to euro. Some funds switched their published price from euro to another
    currency without saying so: it shows as a jump the size of the exchange rate on a day
    when world markets barely moved. Prices before such a jump are already in euro.
    """
    if currency == "EUR" or rate is None:
        return prices
    rates = _at(rate, prices.index)
    in_euro = prices / rates
    if world is not None:
        jump = prices / prices.shift()
        market = _at(world, prices.index)
        rest = jump / (market / market.shift())
        switched = ((jump - 1).abs() > 0.06) & ((rest - 1).abs() > 0.08) & ((rest / rates - 1).abs() < 0.03)
        if switched.any():
            first = switched[switched].index[-1]
            in_euro[in_euro.index < first] = prices[prices.index < first]
    return in_euro.dropna()


def monthly_returns(prices: pd.Series, today: Optional[date] = None) -> pd.Series:
    """Return of every complete month, indexed by month."""
    if prices.empty:
        return pd.Series(dtype=float)
    this_month = pd.Period(today or date.today(), "M")
    months = prices.index.to_period("M")
    last_day = pd.Series(prices.index, index=months).groupby(level=0).max()
    last = pd.Series(prices.values, index=months).groupby(level=0).last()
    complete = [m < this_month and (m.end_time - last_day[m]).days <= MONTH_END_GAP for m in last.index]
    last = last[complete]
    if last.empty:
        return pd.Series(dtype=float)
    return last.reindex(pd.period_range(last.index[0], last.index[-1], freq="M")).pct_change(fill_method=None).iloc[1:]


def extend(returns: pd.Series, candidates: Dict[str, pd.Series]) -> Tuple[pd.Series, Optional[str]]:
    """
    Fill the months before a young fund started with whichever candidate moved most like
    it since. Returns the longer series and the candidate's name, or None if none is close.
    """
    if returns.count() >= LONG_ENOUGH:
        return returns, None
    best, name = MIN_CORRELATION, None
    for label, other in candidates.items():
        both = pd.concat([returns, other], axis=1).dropna()
        if len(both) >= MIN_OVERLAP and (correlation := both.corr().iloc[0, 1]) >= best:
            best, name = correlation, label
    if name is None or returns.empty:
        return returns, None
    earlier = candidates[name]
    earlier = earlier[earlier.index < returns.index[0]].dropna()
    return (pd.concat([earlier, returns]), name) if len(earlier) else (returns, None)


def asset_key(position: Dict) -> str:
    """Same key as the web app's: what a position is, whatever its weight."""
    return position.get("url") or "|".join(str(position.get(k) or "") for k in ("name", "asset_class", "currency"))


def manual_kind(position: Dict) -> str:
    """What to treat an asset without a fund page as."""
    name, asset_class = str(position.get("name", "")).lower(), str(position.get("asset_class", "")).lower()
    if re.search(r"\b(gold|oro)\b", name):
        return "gold"
    if re.search(r"\b(bitcoin|btc)\b", name):
        return "bitcoin"
    if re.search(r"liquidit|cash|money market", asset_class):
        return "cash"
    if re.search(r"obbligazionario|bond", asset_class):
        return "bond"
    if re.search(r"azionario|equity", asset_class):
        return "equity"
    return "other"


def _fund_kind(profile: Dict) -> str:
    for kind in ("equity", "bond", "cash"):
        if profile.get(kind, 0) > 0.5:
            return kind
    return "other"


FACTS = ("ter", "pe", "pb", "yield", "duration", "coupon", "as_of")


class Market:
    """Collects what is known about a set of positions. Weights play no part."""

    def __init__(self, use_cache: bool = True, today: Optional[date] = None):
        self.use_cache = use_cache
        self.today = today or date.today()
        self.issues: List[str] = []
        self._funds: Dict[str, Dict] = {}
        self._rates: Dict[str, pd.Series] = {}

    def describe(self, positions: List[Dict], profiles: Dict[str, Dict]) -> Dict:
        """
        profiles: per fund URL, its share of equities, bonds and cash, and the average
        maturity of its bonds (see PortfolioManager.profiles).
        """
        unique = {asset_key(p): p for p in positions}
        self._load([p["url"] for p in unique.values() if "url" in p])
        world = self._fund_prices(WORLD)
        self._world = world
        cash = self._optional("the euro cash rate", lambda: _ecb("ecb_euribor", "FM/M.U2.EUR.RT.MM.EURIBOR3MD_.HSTA", self.use_cache))
        curve = self._optional("euro bond yields", lambda: _ecb("ecb_yield_7y", "YC/B.U2.EUR.4F.G_N_C.SV_C_YM.SR_7Y", self.use_cache))
        cash_returns = None
        if cash is not None:
            cash_returns = pd.Series(cash.values / 1200, index=cash.index.to_period("M"))

        assets = {}
        for key, position in unique.items():
            assets[key] = self._asset(position, profiles, cash_returns)
        # Always there, to compare with and to stand in for funds that publish no P/E
        for index in (WORLD, SP500):
            if index not in assets and (index == WORLD or any(a["valued_like"] == index for a in assets.values())):
                assets[index] = self._asset({"url": index}, {index: {"equity": 1.0}}, cash_returns)

        end = pd.Period(self.today, "M") - 1
        months = pd.period_range(end - MONTHS + 1, end, freq="M")

        def values(series):
            if series is None:
                return [None] * len(months)
            return [None if pd.isna(v) else round(float(v), 7) for v in series.reindex(months)]

        for asset in assets.values():
            asset["returns"] = values(asset["returns"])
        return {
            "months": [str(m) for m in months],
            "cash": values(cash_returns.reindex(months).ffill() if cash_returns is not None else None),
            "cash_rate": None if cash is None else float(cash.iloc[-1]) / 100,
            "euro_yield": None if curve is None else float(curve.iloc[-1]) / 100,
            "assets": assets,
            "world": WORLD,
            "issues": self.issues,
        }

    def _optional(self, what: str, load: Callable):
        try:
            return load()
        except Exception as e:
            logger.error(f"Error loading {what}: {e}")
            self.issues.append(f"Could not load {what}. ({e})")
            return None

    def _load(self, urls: List[str]):
        """Download in parallel; each fund has its own file."""
        def fetch(url):
            try:
                return ProviderFactory.get_provider(url).fetch_market(url, MARKET_DIR, self.use_cache)
            except Exception as e:
                logger.error(f"Error loading prices for {url}: {e}")
                return {"error": str(e)}
        missing = [u for u in dict.fromkeys([*urls, WORLD]) if u not in self._funds]
        with ThreadPoolExecutor(4) as pool:
            for url, fund in zip(missing, pool.map(fetch, missing)):
                self._funds[url] = fund
                if "error" in fund:
                    self.issues.append(f"No price history or valuation for {_fund_label(url)}. ({fund['error']})")

    def _rate(self, currency: str) -> Optional[pd.Series]:
        if currency == "EUR":
            return None
        if currency not in self._rates:
            self._rates[currency] = _exchange_rate(currency, self.use_cache)
        return self._rates[currency]

    def _fund_prices(self, url: str, world: Optional[pd.Series] = None) -> Optional[pd.Series]:
        if url not in self._funds:
            self._load([url])
        fund = self._funds[url]
        if not fund.get("prices"):
            return None
        return self._optional(f"prices for {_fund_label(url)}", lambda: to_euro(
            _series(fund["prices"]), fund["currency"], self._rate(fund["currency"]), world))

    def _returns(self, url: str) -> pd.Series:
        prices = self._fund_prices(url, None if url == WORLD else self._world)
        return pd.Series(dtype=float) if prices is None else monthly_returns(prices, self.today)

    def _candidates(self, kind: str) -> Dict[str, pd.Series]:
        if kind == "equity":
            world, us = self._returns(WORLD), self._returns(SP500)
            return {"MSCI World": world, "the S&P 500": us, "MSCI World minus the US": (world - US_SHARE * us) / (1 - US_SHARE)}
        if kind == "bond":
            return {"global bonds hedged to euro": self._returns(GLOBAL_BONDS)}
        return {}

    def _most_like(self, returns: pd.Series) -> str:
        """Whose P/E to borrow for a fund that publishes none: the index it follows, or the world's."""
        us, world = self._returns(SP500), self._returns(WORLD)
        both = pd.concat([returns, us, world], axis=1).dropna()
        if len(both) >= MIN_OVERLAP:
            similar = both.corr().iloc[0]
            if similar.iloc[1] >= SAME_INDEX and similar.iloc[1] > similar.iloc[2]:
                return SP500
        return WORLD

    def _asset(self, position: Dict, profiles: Dict[str, Dict], cash: Optional[pd.Series]) -> Dict:
        asset = {**dict.fromkeys(FACTS), "maturity": None, "distributing": False,
                 "stand_in": None, "since": None, "valued_like": None}
        returns = None
        if url := position.get("url"):
            fund, profile = self._funds[url], profiles.get(url, {})
            asset.update({k: fund.get(k) for k in FACTS}, kind=_fund_kind(profile), maturity=profile.get("maturity"),
                         distributing=bool(fund.get("distributing")))
            own = self._returns(url)
            if own.count():
                asset["since"] = str(own.index[0])
                returns = own
                if own.count() < LONG_ENOUGH:
                    returns, asset["stand_in"] = extend(own, self._candidates(asset["kind"]))
            if asset["kind"] == "equity" and asset["pe"] is None:
                asset["valued_like"] = self._most_like(own)
        else:
            asset["kind"] = manual_kind(position)
            if asset["kind"] == "equity":
                asset["valued_like"] = WORLD
            if asset["kind"] == "gold":
                returns = self._returns(GOLD)
            elif asset["kind"] == "bitcoin":
                prices = self._optional("the Bitcoin price", lambda: to_euro(_bitcoin(self.use_cache), "USD", self._rate("USD")))
                returns = None if prices is None else monthly_returns(prices, self.today)
            elif asset["kind"] == "cash":
                returns = cash
            if returns is not None and returns.count():
                asset["since"] = str(returns.index[0])
        asset["returns"] = returns
        return asset
