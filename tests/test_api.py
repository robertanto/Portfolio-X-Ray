import sys
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pytest
from fastapi.testclient import TestClient

sys.path.append(str(Path(__file__).parent.parent))

import api
import scenarios
from providers.ishares import ISharesProvider

FUND = {"url": "https://www.ishares.com/products/1/tech-fund", "weight": 0.6}
OTHER = {"url": "https://www.ishares.com/products/2/japan-fund", "weight": 0.3}
GOLD = {"name": "Gold", "asset_class": "Commodity", "weight": 0.1}


def fake_fetch(self, url, cache_dir, use_cache):
    if "broken" in url:
        raise RuntimeError("503")
    rows = {
        "tech": [("AAPL", "APPLE INC", "United States", "USD", 0.5), ("SONY", "SONY", "Japan", "JPY", 0.5)],
        "japan": [("SONY", "SONY CORP", "Japan", "JPY", 1.0)],
    }["tech" if "tech" in url else "japan"]
    df = pd.DataFrame(rows, columns=["ticker", "name", "country", "currency", "weight"])
    df = df.assign(sector="Information Technology", asset_class="Equity", years_to_maturity=float("nan"))
    df.attrs["downloaded_at"] = datetime(2026, 12, 1) if use_cache else datetime.now()
    calls.append(use_cache)
    return df


calls = []


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(scenarios, "SCENARIO_DIR", tmp_path / "scenarios")
    api._results.clear()
    api._profiles.clear()
    calls.clear()
    with patch.object(ISharesProvider, "fetch_holdings", fake_fetch):
        yield TestClient(api.app, base_url="http://localhost")


def analyze(client, positions, **extra):
    response = client.post("/api/analyze", json={"positions": positions, **extra})
    assert response.status_code == 200, response.text
    return response.json()


def entry(result, name, label):
    return next(e for e in result["breakdowns"][name] if e["label"] == label)


def test_start_prefers_the_private_portfolio(client):
    Path("portfolio.yaml").write_text("- {name: Example, weight: 1.0}", encoding="utf-8")
    assert client.get("/api/start").json()["file"] == "portfolio.yaml"
    Path("portfolio.local.yaml").write_text("- {name: Mine, weight: 1.0}", encoding="utf-8")
    body = client.get("/api/start").json()
    assert body["file"] == "portfolio.local.yaml"
    assert body["positions"][0]["name"] == "Mine"


def test_analysis_adds_up_and_names_the_funds_behind_each_exposure(client):
    result = analyze(client, [FUND, OTHER, GOLD])
    assert result["total"] == pytest.approx(1.0)
    assert result["equity"] == pytest.approx(0.9)
    japan = entry(result, "country", "Japan")
    assert japan["weight"] == pytest.approx(0.6)
    assert japan["funds"] == pytest.approx({"Tech Fund": 0.3, "Japan Fund": 0.3})
    assert japan["reference"] is None
    assert result["labels"] == ["Tech Fund", "Japan Fund", "Gold"]
    # Equity breakdowns are shares of the equity part, and spellings are merged
    assert entry(result, "stock", "SONY")["weight"] == pytest.approx(0.6 / 0.9)
    assert result["overlap"]["matrix"][0][1] == pytest.approx(0.5)


def test_reference_weights_come_with_the_result(client):
    result = analyze(client, [FUND, OTHER, GOLD], reference=[{**OTHER, "weight": 1.0}])
    assert entry(result, "country", "Japan")["reference"] == pytest.approx(1.0)
    assert entry(result, "country", "United States")["reference"] == pytest.approx(0.0)
    assert result["active_share"] == pytest.approx(1 / 3)


def test_failed_fund_is_reported_not_hidden(client):
    result = analyze(client, [FUND, {"url": "https://www.ishares.com/products/3/broken", "weight": 0.4}])
    assert result["total"] == pytest.approx(0.6)
    assert "40.0%" in result["issues"][0]


def test_failed_comparison_is_reported_and_leaves_the_portfolio_alone(client):
    broken = {"url": "https://www.ishares.com/products/3/broken", "weight": 1.0}
    result = analyze(client, [FUND, GOLD], reference=[broken])
    assert len(result["issues"]) == 1
    assert result["issues"][0].startswith("Comparison: ") and "503" in result["issues"][0]
    assert result["total"] == pytest.approx(0.7)
    assert result["active_share"] is None


def test_manual_bond_without_any_fund(client):
    """No fund supplies maturities here, which used to crash the bond breakdown"""
    result = analyze(client, [{"name": "BTP", "asset_class": "Bond", "weight": 1.0}])
    assert entry(result, "bond_maturity", "N/A")["weight"] == pytest.approx(1.0)


@pytest.mark.parametrize("positions", [[], [{**FUND, "weight": 0}]])
def test_nothing_to_analyze(client, positions):
    result = analyze(client, positions)
    assert result["total"] == 0
    assert result["breakdowns"]["country"] == []


def test_refresh_downloads_again(client):
    analyze(client, [FUND])
    analyze(client, [FUND])
    assert calls == [True]  # the second answer came from memory
    analyze(client, [FUND], refresh=True)
    assert calls == [True, False]


@pytest.mark.parametrize("url", [
    "http://www.ishares.com/x", "https://evil.example/?ishares.com", "file:///etc/passwd", "https://127.0.0.1/ishares.com",
])
def test_only_provider_sites_are_ever_fetched(client, url):
    assert client.post("/api/analyze", json={"positions": [{"url": url, "weight": 1}]}).status_code == 422
    assert calls == []


def test_requests_for_other_hosts_are_refused(client):
    assert client.get("/api/start", headers={"host": "evil.example"}).status_code == 400


def test_market_only_loads_holdings_it_has_not_seen(client):
    with patch.object(api.Market, "describe", autospec=True, side_effect=lambda self, positions, profiles: dict(profiles)):
        body = client.post("/api/market", json={"positions": [FUND, GOLD]}).json()
        assert body[FUND["url"]]["equity"] == pytest.approx(1.0)
        client.post("/api/market", json={"positions": [{**FUND, "weight": 0.1}, GOLD]})
    assert len(calls) == 1


def test_market_refuses_other_sites(client):
    assert client.post("/api/market", json={"positions": [{"url": "https://example.com/a", "weight": 1}]}).status_code == 422


def test_holdings_can_be_searched_and_paged(client):
    body = client.post("/api/holdings", json={"positions": [FUND, OTHER, GOLD], "search": "sony"}).json()
    assert body["count"] == 2
    page = client.post("/api/holdings", json={"positions": [FUND, OTHER, GOLD], "offset": 1, "limit": 2}).json()
    assert page["count"] == 4 and len(page["rows"]) == 2
    gold = client.post("/api/holdings", json={"positions": [GOLD]}).json()["rows"][0]
    assert gold["country"] is None


def test_scenarios(client):
    saved = client.post("/api/scenarios", json={"name": "Less US", "positions": [GOLD]})
    assert saved.status_code == 201 and saved.json()["scenarios"] == ["Less US"]
    assert client.get("/api/scenarios/Less US").json() == [GOLD]
    assert client.post("/api/scenarios", json={"name": "Less US", "positions": []}).status_code == 409
    assert client.get("/api/scenarios/nope").status_code == 404
