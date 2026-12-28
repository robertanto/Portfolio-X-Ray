import sys
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).parent.parent
sys.path.append(str(ROOT))

from providers.ishares import ISharesProvider

FUND = "https://www.ishares.com/products/1/some-fund"


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # never touch the real data/ folder
    st.cache_data.clear()
    app = AppTest.from_file(str(ROOT / "dashboard.py"), default_timeout=30)
    app.session_state["portfolio_config"] = [
        {"url": FUND, "weight": 0.89},
        {"name": "Gold", "asset_class": "Commodity", "weight": 0.11},
    ]
    return app


def test_failed_fund_shows_a_warning(app):
    with patch.object(ISharesProvider, "_download_raw", side_effect=RuntimeError("503")):
        app.run()
    assert not app.exception
    assert len(app.warning) == 1
    assert "89.0%" in app.warning[0].value


def test_raw_data_weights_are_percentages(app):
    with patch.object(ISharesProvider, "_download_raw", side_effect=RuntimeError("503")):
        app.run()
    raw = app.dataframe[-1].value
    assert raw.set_index("name").loc["Gold", "weight"] == pytest.approx(11.0)


def test_refresh_button_downloads_even_with_skip_download_checked(app):
    def fetch(self, url, cache_dir, use_cache):
        calls.append(use_cache)
        df = pd.DataFrame([{"ticker": "A", "name": "A", "sector": "Energy", "country": "Italy",
                            "asset_class": "Equity", "weight": 1.0, "years_to_maturity": None}])
        df.attrs["downloaded_at"] = datetime.now()
        return df

    calls = []
    with patch.object(ISharesProvider, "fetch_holdings", fetch):
        app.run()
        app.sidebar.button[0].click().run()
        app.run()  # an ordinary rerun must reuse the refreshed result
    assert not app.exception
    assert calls == [True, False]


def test_currency_survives_the_portfolio_editor(app):
    app.session_state["portfolio_config"] = [
        {"name": "Cash", "asset_class": "Liquidità", "weight": 1.0, "currency": "EUR"},
    ]
    app.run()
    next(b for b in app.button if "Update Analysis" in b.label).click().run()
    assert not app.exception
    assert app.session_state["portfolio_config"] == [
        {"name": "Cash", "asset_class": "Liquidità", "weight": 1.0, "currency": "EUR"},
    ]


def test_before_after_compares_with_portfolio_file(app):
    Path("portfolio.yaml").write_text("- {name: Gold, asset_class: Commodity, weight: 1.0}\n", encoding="utf-8")
    app.session_state["portfolio_config"] = [
        {"name": "Gold", "asset_class": "Commodity", "weight": 0.6},
        {"name": "Bitcoin", "asset_class": "Crypto", "weight": 0.4},
    ]
    app.run()
    assert not app.exception
    table = next(d.value for d in app.dataframe if "change" in d.value.columns).set_index("asset_class")
    assert table.loc["Commodity"].tolist() == pytest.approx([100.0, 60.0, -40.0])
    assert table.loc["Crypto"].tolist() == pytest.approx([0.0, 40.0, 40.0])


def test_scenario_can_be_saved_and_loaded(app):
    original = [{"name": "Gold", "asset_class": "Commodity", "weight": 1.0}]
    app.session_state["portfolio_config"] = original
    app.run()
    next(t for t in app.text_input if "scenario" in t.label).input("All gold").run()
    next(b for b in app.button if "Save" in b.label).click().run()
    app.session_state["portfolio_config"] = [{"name": "Cash", "asset_class": "Liquidità", "weight": 1.0}]
    app.run()
    next(s for s in app.selectbox if s.label == "Load a scenario").select("All gold").run()
    next(b for b in app.button if "Load" in b.label).click().run()
    assert not app.exception
    assert app.session_state["portfolio_config"] == original


def _benchmark_fetch(self, url, cache_dir, use_cache):
    countries = {"United States": 0.7, "Japan": 0.3} if "251882" in url else {"United States": 0.5, "Japan": 0.5}
    df = pd.DataFrame([{"ticker": c, "name": f"{c} stock", "sector": "Energy", "country": c, "currency": "USD",
                        "asset_class": "Equity", "weight": w, "years_to_maturity": None} for c, w in countries.items()])
    df.attrs["downloaded_at"] = datetime.now()
    return df


def test_benchmark_compares_equities_only(app):
    # The fixture's 11% gold must not dilute the equity weights
    with patch.object(ISharesProvider, "fetch_holdings", _benchmark_fetch):
        app.run()
        next(s for s in app.selectbox if s.label == "Benchmark").select_index(0).run()
    assert not app.exception
    assert next(m for m in app.metric if m.label == "Active share").value == "20%"
    table = next(d.value for d in app.dataframe
                 if "change" in d.value.columns and "country" in d.value.columns).set_index("country")
    assert table.loc["United States"].tolist() == pytest.approx([70.0, 50.0, -20.0])


def test_benchmark_that_cannot_load_shows_a_warning(app):
    def fetch(self, url, **kwargs):
        if "251882" in url:
            raise RuntimeError("503")
        return _benchmark_fetch(self, url, None, True)

    with patch.object(ISharesProvider, "fetch_holdings", fetch):
        app.run()
        next(s for s in app.selectbox if s.label == "Benchmark").select_index(0).run()
    assert not app.exception
    assert any("Benchmark" in w.value and "503" in w.value for w in app.warning)


@pytest.mark.parametrize("weights, total, note", [
    ([0.125, 0.015], "0.14", "0.86 left"),
    ([0.98, 0.015], "0.995", "0.005 left"),  # used to read "0.99" or "1.00"
    ([0.1] * 10, "1", "Perfect"),            # adds up to 0.9999999999999999
])
def test_editor_total_is_not_rounded_to_two_decimals(app, weights, total, note):
    app.session_state["portfolio_config"] = [
        {"name": f"Asset {i}", "asset_class": "Other", "weight": w} for i, w in enumerate(weights)
    ]
    app.run()
    metric = next(m for m in app.metric if m.label == "Total Weight")
    assert (metric.value, metric.delta) == (total, note)


def test_private_portfolio_file_takes_precedence(app):
    Path("portfolio.yaml").write_text("- {name: Example, asset_class: Other, weight: 1.0}\n", encoding="utf-8")
    Path("portfolio.local.yaml").write_text("- {name: Mine, asset_class: Other, weight: 1.0}\n", encoding="utf-8")
    del app.session_state["portfolio_config"]
    app.run()
    assert not app.exception
    assert app.session_state["portfolio_config"][0]["name"] == "Mine"
