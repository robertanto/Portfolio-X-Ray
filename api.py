"""
HTTP API over the portfolio engine, and the server for the web app built in web/dist.

Run with "python api.py". It listens on this computer only: it has no accounts, and
your portfolio is served to whoever can reach it.
"""
import json
import threading
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional
from urllib.parse import urlparse

import pandas as pd
import yaml
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from analysis import BREAKDOWNS, active_share, breakdown, fund_overlap
from market import WORLD, Market
from portfolio_manager import PortfolioManager, is_bond_class, is_equity_class
from providers.factory import ProviderFactory
from scenarios import list_scenarios, load_scenario, portfolio_file, save_scenario

WEB_DIR = Path(__file__).parent / "web" / "dist"
MAX_STOCKS = 100

BENCHMARKS = {
    "MSCI World": WORLD,
    "MSCI ACWI": "https://www.blackrock.com/it/investitori-privati/products/251850/ishares-msci-acwi-ucits-etf",
}

app = FastAPI(title="Portfolio X-Ray")
# Refuse requests addressed to any other name, so a web page can't reach the API by
# pointing its own domain at this computer (DNS rebinding).
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])


class Position(BaseModel):
    """An ETF (url) or a manual asset (name and asset_class)."""
    weight: float = Field(ge=0, le=10, allow_inf_nan=False)
    url: Optional[str] = None
    name: Optional[str] = None
    asset_class: Optional[str] = None
    currency: Optional[str] = None

    def to_config(self) -> Dict:
        return {k: v for k, v in self.model_dump().items() if v not in (None, "")}


class AnalyzeRequest(BaseModel):
    positions: List[Position] = Field(max_length=100)
    reference: Optional[List[Position]] = Field(default=None, max_length=100)
    refresh: bool = False


class MarketRequest(BaseModel):
    positions: List[Position] = Field(max_length=300)
    refresh: bool = False


class HoldingsRequest(BaseModel):
    positions: List[Position] = Field(max_length=100)
    search: str = ""
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=50, ge=1, le=500)


class ScenarioRequest(BaseModel):
    name: str
    positions: List[Position]


class Result(NamedTuple):
    holdings: pd.DataFrame
    issues: List[str]
    sources: List[Dict]
    labels: List[str]


_results: Dict[str, Result] = {}
_profiles: Dict[str, Dict] = {}
_lock = threading.Lock()
_market_lock = threading.Lock()


def _check_urls(config: List[Dict]):
    """Only fetch from the fund providers' own sites, whatever address is sent."""
    for item in config:
        if "url" in item:
            parsed = urlparse(item["url"])
            try:
                if parsed.scheme != "https":
                    raise ValueError
                ProviderFactory.get_provider(parsed.hostname or "")
            except ValueError:
                raise HTTPException(422, f"Not a supported ETF page: {item['url']}")


def _run(positions: List[Position], refresh: bool = False) -> Result:
    """Load and combine the holdings. Positions with no weight still count as funds."""
    config = [p.to_config() for p in positions]
    _check_urls(config)
    key = json.dumps(config, sort_keys=True)
    with _lock:  # one at a time: two requests must not write the same cache file
        if refresh:
            _results.clear()
        if key not in _results:
            manager = PortfolioManager(config)
            manager.fetch_and_process(skip_download=not refresh)
            if len(_results) >= 30:  # every edited weight is a new entry
                _results.pop(next(iter(_results)))
            _profiles.update(manager.profiles)
            _results[key] = Result(manager.all_holdings(), manager.issues, manager.sources,
                                   manager.position_labels())
        return _results[key]


@app.get("/api/start")
def start():
    """Everything the app needs before its first analysis."""
    path = portfolio_file()
    positions = yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else []
    return {
        "file": path.name,
        "positions": positions or [],
        "scenarios": list_scenarios(),
        "benchmarks": {name: [{"url": url, "weight": 1.0}] for name, url in BENCHMARKS.items()},
    }


@app.post("/api/analyze")
def analyze(request: AnalyzeRequest):
    result = _run(request.positions, request.refresh)
    reference = _run(request.reference) if request.reference else None
    issues = result.issues + [f"Comparison: {i}" for i in (reference.issues if reference else []) if i not in result.issues]
    empty = {"issues": issues, "labels": result.labels, "sources": result.sources, "total": 0.0, "equity": 0.0, "bond": 0.0,
             "active_share": None, "breakdowns": {name: [] for name in BREAKDOWNS},
             "overlap": {"funds": [], "matrix": []}, "holdings_count": 0}
    holdings = result.holdings
    if holdings.empty or not holdings["weight"].sum() > 0:
        return empty

    other = reference.holdings if reference and not reference.holdings.empty else None
    breakdowns = {name: breakdown(holdings, name, other) for name in BREAKDOWNS}
    breakdowns["stock"] = breakdowns["stock"][:MAX_STOCKS]

    overlap = fund_overlap(holdings, [s["fund"] for s in result.sources])
    weight = holdings["weight"]
    return {
        "issues": issues,
        "labels": result.labels,
        "sources": result.sources,
        "total": float(weight.sum()),
        "equity": float(weight[is_equity_class(holdings["asset_class"])].sum()),
        "bond": float(weight[is_bond_class(holdings["asset_class"])].sum()),
        "active_share": None if other is None else active_share(holdings, other),
        "breakdowns": breakdowns,
        "overlap": {"funds": list(overlap.columns), "matrix": overlap.values.tolist()},
        "holdings_count": len(holdings),
    }


@app.post("/api/market")
def market(request: MarketRequest):
    """
    Value, price history and costs of each position. Independent of the weights, so the
    app can do the sums itself while a weight is being dragged.
    """
    _check_urls([p.to_config() for p in request.positions])
    unknown = [p for p in request.positions if p.url and p.url not in _profiles]
    if unknown:
        _run(unknown)  # the holdings tell whether a fund is equities or bonds
    with _market_lock:
        return Market(use_cache=not request.refresh).describe([p.to_config() for p in request.positions], _profiles)


@app.post("/api/holdings")
def holdings(request: HoldingsRequest):
    """One page of the combined holdings, largest first."""
    table = _run(request.positions).holdings
    if table.empty:
        return {"count": 0, "rows": []}
    words = request.search.strip().lower()
    if words:
        columns = ["name", "ticker", "fund", "sector", "country", "asset_class"]
        match = pd.Series(False, index=table.index)
        for column in columns:
            match |= table[column].astype(str).str.lower().str.contains(words, regex=False)
        table = table[match]
    page = table.iloc[request.offset:request.offset + request.limit]
    columns = ["name", "ticker", "fund", "asset_class", "sector", "country", "currency", "weight"]
    page = page[columns].astype(object).where(page[columns].notna(), None)
    return {"count": len(table), "rows": page.to_dict("records")}


@app.get("/api/scenarios/{name}")
def get_scenario(name: str):
    try:
        return load_scenario(name)
    except (OSError, ValueError, yaml.YAMLError):
        raise HTTPException(404, f'There is no scenario called "{name}".')


@app.post("/api/scenarios", status_code=201)
def create_scenario(request: ScenarioRequest):
    try:
        name = save_scenario(request.name, [p.to_config() for p in request.positions])
    except ValueError as e:
        raise HTTPException(409, str(e))
    return {"name": name, "scenarios": list_scenarios()}


if WEB_DIR.exists():
    app.mount("/", StaticFiles(directory=WEB_DIR, html=True))


if __name__ == "__main__":
    import uvicorn

    if not WEB_DIR.exists():
        print('The web app is not built yet. In the "web" folder, run: npm install, then npm run build')
    print("Portfolio X-Ray: http://localhost:8000")
    uvicorn.run(app, host="127.0.0.1", port=8000, log_level="warning")
