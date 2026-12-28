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
