"""
Invents the demo's funds, companies and prices. Fund providers don't allow their data to
be republished, so nothing here is copied: the shapes are plausible, the figures made up.

The same seed always gives the same data.
"""
import json
import math
from pathlib import Path
from typing import Dict, List

import numpy as np
import pandas as pd

from providers.base import ETFProvider

HOST = "https://demo.invalid/funds/"  # ".invalid" can never be a real site
LAST_MONTH = "2026-11"
MONTHS = 121  # month-end prices: ten years of returns

WORLD, SP500, GLOBAL_BONDS, GOLD = (HOST + s for s in (
    "sample-world", "sample-usa-large-caps", "sample-global-bonds", "sample-gold"))
ALL_COUNTRIES = HOST + "sample-all-countries"

# Country: currency, number of companies, share of developed (or emerging) markets
DEVELOPED = {
    "United States": ("USD", 420, .69), "Japan": ("JPY", 130, .06), "United Kingdom": ("GBP", 60, .04),
    "Canada": ("CAD", 60, .033), "France": ("EUR", 45, .03), "Switzerland": ("CHF", 35, .025), "Germany": ("EUR", 45, .025),
    "Australia": ("AUD", 40, .02), "Netherlands": ("EUR", 20, .013), "Sweden": ("SEK", 30, .01), "Spain": ("EUR", 15, .009),
    "Italy": ("EUR", 20, .009), "Denmark": ("DKK", 12, .007), "Hong Kong": ("HKD", 20, .006), "Singapore": ("SGD", 12, .005),
    "Finland": ("EUR", 10, .004), "Belgium": ("EUR", 8, .003), "Norway": ("NOK", 8, .002),
}
EMERGING = {
    "China": ("CNY", 180, .30), "Taiwan": ("TWD", 70, .21), "India": ("INR", 100, .18), "South Korea": ("KRW", 70, .13),
    "Brazil": ("BRL", 35, .05), "Saudi Arabia": ("SAR", 25, .04), "South Africa": ("ZAR", 25, .04), "Mexico": ("MXN", 15, .02),
    "Indonesia": ("IDR", 15, .015), "Thailand": ("THB", 15, .015),
}
SECTORS = {  # share, and the words its company names end with
    "Information Technology": (.24, ["Systems", "Software", "Circuits", "Data"]), "Financials": (.17, ["Bank", "Insurance", "Capital"]),
    "Industrials": (.12, ["Machines", "Freight", "Works"]), "Consumer Discretionary": (.11, ["Motors", "Hotels", "Apparel"]),
    "Health Care": (.10, ["Pharma", "Biologics", "Medical"]), "Communication Services": (.08, ["Media", "Telecom"]),
    "Consumer Staples": (.06, ["Foods", "Drinks"]), "Energy": (.04, ["Energy", "Oil"]), "Materials": (.03, ["Metals", "Chemicals"]),
    "Utilities": (.03, ["Power", "Water"]), "Real Estate": (.02, ["Properties"]),
}

# slug: kind, note, cost, then P/E and P/B
FUNDS = {
    "sample-usa-large-caps": ("equity", "420 American companies", .0007, 27.0, 5.2),
    "sample-global-bonds": ("bond", "Governments and companies worldwide, hedged to euro", .0010),
    "mock-usa-large-caps-swap": ("equity", "Follows American companies through a swap, holding a different basket", .0015, 26.8, 5.1),
    "mock-euro-government-bonds": ("bond", "Euro area governments", .0014),
    "demo-usa-large-caps": ("equity", "The same American companies, from another provider", .0006, 27.1, 5.2),
    "demo-euro-corporate-bonds": ("bond", "Companies borrowing in euro", .0012),
    "sample-world": ("equity", "Developed countries", .0020, 23.5, 3.7),
    "sample-all-countries": ("equity", "Developed and emerging countries", .0020, 21.8, 3.3),
    "sample-world-value": ("equity", "Companies that look cheap", .0025, 13.0, 1.6),
    "sample-world-momentum": ("equity", "Companies whose price has been rising", .0025, 25.5, 4.9),
    "mock-europe": ("equity", "Developed Europe", .0012, 16.2, 2.2),
    "mock-emerging-markets": ("equity", "Emerging countries", .0018, 15.1, 1.9),
    "demo-short-euro-bonds": ("bond", "Euro area governments, up to three years", .0010),
}
PORTFOLIO = [
    *({"url": HOST + slug, "weight": .15, **({"currency": "EUR"} if slug == "sample-global-bonds" else {})} for slug in list(FUNDS)[:6]),
    {"name": "Gold", "asset_class": "Commodity", "weight": .05},
    {"name": "Bitcoin", "asset_class": "Crypto", "weight": .05},
]


def _names(rng, count: int) -> List[str]:
    starts = ["Bre", "Cal", "Dro", "Fen", "Gal", "Hul", "Jor", "Kel", "Lum", "Mor", "Nav", "Or", "Pel", "Quo", "Ril", "Sol", "Tor", "Ul", "Ver", "Wex", "Yar", "Zel"]
    middles = ["a", "e", "i", "o", "u", "ani", "ebo", "ido", "omi", "una"]
    ends = ["dor", "fane", "grin", "kesh", "lund", "mott", "nath", "prax", "quist", "rune", "thal", "vane", "wick", "zor"]
    every = [a + b + c for a in starts for b in middles for c in ends]
    return [every[i] for i in rng.permutation(len(every))[:count]]


def companies(rng) -> pd.DataFrame:
    markets = [(c, *v, "developed") for c, v in DEVELOPED.items()] + [(c, *v, "emerging") for c, v in EMERGING.items()]
    names = iter(_names(rng, sum(m[2] for m in markets)))
    sectors, shares = list(SECTORS), np.array([s for s, _ in SECTORS.values()])
    rows = []
    for country, currency, count, share, market in markets:
        # A few giants and a long tail, as in any real market
        size = 1 / (np.arange(count) + 3.0) ** 1.05 * rng.uniform(.75, 1.25, count)
        for i, value in enumerate(size / size.sum() * share):
            # The largest American companies are mostly technology
            sector = "Information Technology" if country == "United States" and i in (0, 1, 3) else str(rng.choice(sectors, p=shares / shares.sum()))
            rows.append((f"{next(names)} {rng.choice(SECTORS[sector][1])}", sector, country, currency, value, market))
    table = pd.DataFrame(rows, columns=["name", "sector", "country", "currency", "size", "market"])
    table["ticker"] = [f"DEMO{i:04d}" for i in range(len(table))]
    return table


def equity_holdings(rng, everyone: pd.DataFrame) -> Dict[str, pd.DataFrame]:
    developed, emerging = everyone[everyone["market"] == "developed"], everyone[everyone["market"] == "emerging"]
    usa = developed[developed["country"] == "United States"]
    europe = developed[developed["country"].isin(
        ["United Kingdom", "France", "Switzerland", "Germany", "Netherlands", "Sweden", "Spain", "Italy", "Denmark", "Finland", "Belgium", "Norway"])]

    def pick(table, count, favour=()):
        """Some of the companies, more of them from the favoured sectors, at uneven weights."""
        chance = table["size"] ** .5 * np.where(table["sector"].isin(favour), 3, 1)
        chosen = table.iloc[np.sort(rng.choice(len(table), count, replace=False, p=chance / chance.sum()))]
        return chosen.assign(size=chosen["size"] * rng.uniform(.4, 1.8, count) * np.where(chosen["sector"].isin(favour), 1.7, 1))

    return {
        "sample-usa-large-caps": usa,
        "demo-usa-large-caps": usa.assign(size=usa["size"] * rng.uniform(.98, 1.02, len(usa))),
        "mock-usa-large-caps-swap": pd.concat([pick(usa, 210), pick(europe, 25).assign(size=lambda t: t["size"] * .3)]),
        "sample-world": developed,
        "sample-all-countries": pd.concat([developed.assign(size=developed["size"] * .89), emerging.assign(size=emerging["size"] * .11)]),
        "sample-world-value": pick(developed, 300, ("Financials", "Energy", "Materials", "Utilities")),
        "sample-world-momentum": pick(developed, 260, ("Information Technology", "Industrials", "Communication Services")),
        "mock-europe": europe,
        "mock-emerging-markets": emerging,
    }


def bond_holdings(rng, everyone: pd.DataFrame) -> Dict[str, pd.DataFrame]:
    currencies = {country: v[0] for country, v in {**DEVELOPED, **EMERGING}.items()}

    def governments(shares: Dict[str, float], count: int, longest: float):
        rows = []
        for country, share in shares.items():
            n = max(3, round(count * share))
            for years in rng.uniform(.1, 1, n) ** 2.2 * longest:
                rows.append((f"Government of {country}, {rng.uniform(.5, 4.5):.2f}% {2026 + math.ceil(years)}", "Government",
                             country, currencies[country], share / n * rng.uniform(.6, 1.4), years))
        return rows

    def corporates(issuers: pd.DataFrame, count: int, share: float, currency=None):
        chosen = issuers.iloc[rng.integers(0, len(issuers), count)]
        years = rng.uniform(.2, 1, count) ** 1.5 * 12
        kinds = {"Financials": "Financials", "Utilities": "Utilities"}
        return [(f"{c.name_}, {rng.uniform(2, 5.5):.2f}% {2026 + math.ceil(y)}", kinds.get(c.sector, "Industrials"), c.country,
                 currency or c.currency, share / count * rng.uniform(.5, 1.5), y)
                for c, y in zip(chosen.rename(columns={"name": "name_"}).itertuples(), years)]

    euro = {"France": .25, "Italy": .23, "Germany": .20, "Spain": .16, "Netherlands": .06, "Belgium": .06, "Finland": .04}
    world = {"United States": .42, "Japan": .11, "China": .11, "France": .07, "Germany": .06, "Italy": .06, "United Kingdom": .06,
             "Spain": .04, "Canada": .04, "Australia": .02, "South Korea": .01}
    euro_issuers = everyone[everyone["country"].isin(list(euro) + ["United Kingdom", "Sweden", "Denmark", "United States"])]
    pools = [(f"American housing loans, pool {i + 1}", "Non-Agency CMBS", "United States", "USD", .12 / 60, rng.uniform(2, 9)) for i in range(60)]
    rows = {
        "sample-global-bonds": [(n, s, c, m, w * .63, y) for n, s, c, m, w, y in governments(world, 420, 30)]
            + corporates(everyone[everyone["market"] == "developed"], 500, .25) + pools,
        "mock-euro-government-bonds": governments(euro, 230, 30),
        "demo-euro-corporate-bonds": corporates(euro_issuers, 600, 1, "EUR"),
        "demo-short-euro-bonds": governments(euro, 60, 3),
    }
    return {slug: pd.DataFrame(r, columns=["name", "sector", "country", "currency", "size", "years_to_maturity"]) for slug, r in rows.items()}


def returns(rng) -> Dict[str, np.ndarray]:
    """Monthly returns with a common market, so funds that hold the same things move together."""
    n = MONTHS - 1

    def noise(yearly, volatility):
        """Fat-tailed, and scaled so that ten years give exactly this return and volatility."""
        x = rng.standard_t(5, n)
        return (x - x.mean()) / x.std() * volatility / 12 ** .5 + yearly / 12

    market, rates, credit = noise(.09, .135), noise(.0, .045), noise(.004, .02)
    america, europe, emerging, cheap, rising = noise(.015, .035), noise(-.015, .05), noise(-.03, .09), noise(-.01, .06), noise(.015, .06)
    usa, own = market + america, lambda size: noise(0, size)
    return {
        "sample-world": market, "sample-all-countries": .89 * market + .11 * (market + emerging),
        "sample-usa-large-caps": usa, "demo-usa-large-caps": usa + own(.002), "mock-usa-large-caps-swap": usa + own(.003),
        "sample-world-value": market + cheap, "sample-world-momentum": market + rising,
        "mock-europe": market + europe, "mock-emerging-markets": market + emerging,
        "sample-global-bonds": .02 / 12 + rates + .3 * credit + .04 * market, "mock-euro-government-bonds": .018 / 12 + 1.25 * rates + own(.012),
        "demo-euro-corporate-bonds": .02 / 12 + .8 * rates + credit + .1 * market, "demo-short-euro-bonds": .017 / 12 + .25 * rates + own(.003),
        "sample-gold": noise(.07, .14) + .3 * rates, "bitcoin": noise(.45, .55) + market,
    }


def write(folder: Path):
    """The files the app expects in its data folder, as if every fund had been downloaded."""
    rng = np.random.default_rng(2026)
    raw, market = folder / "raw", folder / "market"
    raw.mkdir(parents=True, exist_ok=True)
    market.mkdir(parents=True, exist_ok=True)
    ends = [str(p.end_time.date()) for p in pd.period_range(end=LAST_MONTH, periods=MONTHS, freq="M")]

    def save(name, data):
        (market / f"{name}.json").write_text(json.dumps(data), encoding="utf-8")

    everyone = companies(rng)
    holdings = {**equity_holdings(rng, everyone), **bond_holdings(rng, everyone)}
    moves = returns(np.random.default_rng(221))  # a draw with ordinary ups and downs
    prices = {slug: [[day, round(float(p), 4)] for day, p in zip(ends, 100 * np.cumprod(np.r_[1, 1 + r]))] for slug, r in moves.items()}

    for slug, table in holdings.items():
        kind, _, cost, *ratios = FUNDS[slug]
        table = table.assign(asset_class="Equity" if kind == "equity" else "Bond", weight=table["size"] / table["size"].sum() * .998)
        cash = {"name": "Cash", "asset_class": "Cash", "weight": .002, "currency": "EUR"}
        table = pd.concat([table, pd.DataFrame([cash])], ignore_index=True).sort_values("weight", ascending=False)
        columns = [c for c in ("ticker", "name", "sector", "country", "asset_class", "weight", "years_to_maturity", "currency") if c in table]
        table = table[columns].round({"weight": 7, "years_to_maturity": 1})
        name = ETFProvider._safe_name(HOST + slug)
        table.to_csv(raw / f"{name}.csv", index=False, lineterminator="\n")

        facts = {"ter": cost, "currency": "EUR", "as_of": f"{LAST_MONTH}-30", "distributing": False, "prices": prices[slug]}
        if kind == "equity":
            facts.update(pe=ratios[0], pb=ratios[1])
        else:
            years = float((table["weight"] * table["years_to_maturity"].fillna(0)).sum())
            risky = {"demo-euro-corporate-bonds": .008, "sample-global-bonds": .005}.get(slug, 0)
            facts.update({"duration": round(years * .82, 2), "coupon": round(.018 + risky, 4), "yield": round(.024 + .001 * years + risky, 4)})
        save(name, facts)

    save(ETFProvider._safe_name(GOLD), {"ter": .0012, "currency": "EUR", "as_of": f"{LAST_MONTH}-30", "distributing": False, "prices": prices["sample-gold"]})
    save("bitcoin", prices["bitcoin"])
    save("ecb_usd", [[day, 1.0] for day in ends])  # the invented Bitcoin price is already in euro
    steps = np.linspace(0, 1, MONTHS)
    save("ecb_euribor", [[day[:7], round(float(v), 3)] for day, v in zip(ends, 2.4 * np.clip(steps * 2.2 - .9, 0, 1))])
    save("ecb_yield_7y", [[day, round(float(v), 3)] for day, v in zip(ends, .3 + 2.6 * steps)])
