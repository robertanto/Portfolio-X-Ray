import re
import streamlit as st
import pandas as pd
import plotly.express as px
import yaml
from pathlib import Path
from analysis import exposure_by_fund, fund_overlap
from portfolio_manager import PortfolioManager, MATURITY_BUCKET_ORDER, is_equity_class, is_bond_class

# --- Page Configuration ---
st.set_page_config(
    page_title="Portfolio Insights",
    page_icon="📊",
    layout="wide"
)

# --- Custom CSS for "Lovely" look ---
st.markdown("""
    <style>
    .big-font {
        font-size:20px !important;
        opacity: 0.7;
    }
    .stMetric {
        background-color: rgba(128, 128, 128, 0.15);
        padding: 10px;
        border-radius: 10px;
    }
    .stExpander {
        border: 1px solid rgba(128, 128, 128, 0.3);
        border-radius: 8px;
        background-color: rgba(128, 128, 128, 0.08);
    }
    </style>
    """, unsafe_allow_html=True)

# --- Session State Initialization ---
if 'portfolio_config' not in st.session_state:
    config_file = Path("portfolio.yaml")
    if config_file.exists():
        with open(config_file, "r", encoding="utf-8") as f:
            st.session_state.portfolio_config = yaml.safe_load(f)
    else:
        # Default dummy data if file is missing
        st.session_state.portfolio_config = [
            {"url": "https://www.blackrock.com/it/investitori-privati/products/251850/", "weight": 1.0}
        ]

# --- Helper Functions ---

def config_to_df(config_list):
    """Converts the list-of-dicts config into a DataFrame for the editor."""
    rows = []
    for item in config_list:
        row = {
            "weight": item.get("weight", 0.0),
            "url": item.get("url", ""),
            "name": item.get("name", ""),
            "asset_class": item.get("asset_class", ""),
            "currency": item.get("currency", "")
        }
        rows.append(row)
    return pd.DataFrame(rows)

def df_to_config(df):
    """Converts the edited DataFrame back into the list-of-dicts format required by the Manager."""
    config = []
    for _, row in df.iterrows():
        item = {"weight": float(row["weight"])}
        
        # Logic: If URL is present, treat as ETF. Otherwise, treat as Manual Asset.
        url_val = str(row["url"]).strip()
        if url_val and url_val.lower() != "nan" and url_val.lower() != "none":
            item["url"] = url_val
        else:
            item["name"] = str(row["name"]).strip()
            item["asset_class"] = str(row["asset_class"]).strip()
        
        currency = str(row["currency"]).strip().upper()
        if currency not in ("", "NAN", "NONE"):
            item["currency"] = currency

        config.append(item)
    return config

@st.cache_data(show_spinner=False)
def run_analysis(config, skip_download, _force_refresh=False):
    """
    Runs the portfolio analysis based on the provided config object.
    Cached based on the config content, so editing triggers a re-run.
    _force_refresh isn't part of the cache key (leading underscore), so the result of
    a refresh, including its warnings, is kept until the config or settings change.
    Returns (views, issues, sources, error).
    """
    manager = PortfolioManager(config)
    with st.spinner("Crunching numbers..."):
        try:
            manager.fetch_and_process(skip_download=skip_download and not _force_refresh)
            return manager.get_aggregated_views(), manager.issues, manager.sources, None
        except Exception as e:
            return None, [], [], str(e)

# --- Sidebar ---
st.sidebar.title("⚙️ Settings")
st.sidebar.markdown("Control data source.")

skip_dl = st.sidebar.checkbox(
    "Skip Download (Use Cache)", 
    value=True, 
    help="If checked, uses local files in data/raw. Uncheck to force a fresh download from each ETF provider."
)

if st.sidebar.button("Refresh Data", type="primary", help="Download every fund again now, even if Skip Download is checked."):
    st.cache_data.clear()
    st.session_state.force_refresh = True
    st.rerun()

st.sidebar.info("Edit the portfolio composition in the main area ➔")

# --- Main Content ---
st.title("📊 Portfolio X-Ray")

# --- 1. Editable Portfolio Section ---
with st.expander("📝 **Edit Portfolio Composition** (Live Sandbox)", expanded=False):
    st.caption("Modify weights, add ETFs (paste URL), or add manual assets (crypto/cash). Changes here do **not** overwrite your yaml file.")
    
    # Convert current session config to DF
    df_config = config_to_df(st.session_state.portfolio_config)
    
    # Configure columns for the editor
    column_config = {
        "weight": st.column_config.NumberColumn("Weight (0-1)", min_value=0.0, max_value=10.0, step=0.01, format="%.2f"),
        "url": st.column_config.TextColumn("ETF URL (iShares, Amundi, Vanguard, Xtrackers)", width="large", help="Leave empty for manual assets"),
        "name": st.column_config.TextColumn("Name (Manual)", help="Required only if URL is empty"),
        "asset_class": st.column_config.SelectboxColumn("Asset Class (Manual)", options=["Azionario", "Obbligazionario", "Crypto", "Commodity", "Liquidità", "Other"]),
        "currency": st.column_config.TextColumn("Currency", max_chars=3, help="For currency-hedged ETFs, the currency they are hedged to (e.g. EUR). For cash, its currency. Otherwise leave empty.")
    }
    
    edited_df = st.data_editor(
        df_config, 
        column_config=column_config,
        num_rows="dynamic", 
        use_container_width=True
    )

    # Recalculate Logic
    current_total_weight = edited_df["weight"].sum()
    c1, c2 = st.columns([3, 1])
    c1.metric("Total Weight", f"{current_total_weight:.2f}", delta=f"{1.0 - current_total_weight:.2f} left" if current_total_weight != 1.0 else "Perfect", delta_color="off")
    
    if c2.button("🚀 Update Analysis", type="primary", use_container_width=True):
        # Convert back to config format and update session state
        new_config = df_to_config(edited_df)
        st.session_state.portfolio_config = new_config
        st.rerun()

# --- 2. Run Analysis ---
# We use the config from session state (which might have just been updated)
views, issues, sources, error = run_analysis(
    st.session_state.portfolio_config,
    skip_download=skip_dl,
    _force_refresh=st.session_state.pop("force_refresh", False),
)

for issue in issues:
    # Fund names, URLs and error text are not markdown
    st.warning(re.sub(r"([\\`*_{}\[\]<>$~:#])", r"\\\1", issue), icon="⚠️")

if sources:
    with st.expander("🗓️ Data freshness"):
        st.dataframe(pd.DataFrame(sources), hide_index=True, column_config={
            "fund": "Fund",
            "downloaded": st.column_config.DatetimeColumn("Downloaded", format="DD MMM YYYY, HH:mm"),
        })

if error:
    st.error(f"Error processing portfolio: {error}")
elif not views:
    st.warning("No data generated. Please check your inputs.")
else:
    # --- Safe Data Retrieval ---
    all_holdings = views.get("all_holdings", pd.DataFrame())
    global_asset = views.get("global_by_asset", pd.DataFrame())
    global_country = views.get("global_by_country", pd.DataFrame())

    # --- Metrics Calculation ---
    col1, col2, col3, col4 = st.columns(4)
    
    if not global_asset.empty and "asset_class" in global_asset.columns:
        equity_exposure = global_asset[is_equity_class(global_asset["asset_class"])]["weight"].sum()
        bond_exposure = global_asset[is_bond_class(global_asset["asset_class"])]["weight"].sum()
    else:
        equity_exposure = 0
        bond_exposure = 0

    if not global_country.empty:
        top_country_name = global_country.iloc[0]['country']
        top_country_pct = global_country.iloc[0]['weight']
    else:
        top_country_name = "N/A"
        top_country_pct = 0
        
    # "Sector" only means the same thing (GICS-style industry) for equities - a bond's
    # "sector" is really its type (Government, Corporate, ...), not comparable in one ranking.
    if not all_holdings.empty and "asset_class" in all_holdings.columns:
        equity_holdings = all_holdings[is_equity_class(all_holdings["asset_class"])]
        top_equity_sector = equity_holdings.groupby("sector")["weight"].sum().sort_values(ascending=False)
    else:
        equity_holdings = all_holdings
        top_equity_sector = pd.Series(dtype=float)

    if not top_equity_sector.empty:
        top_sector_name = top_equity_sector.index[0]
        top_sector_pct = top_equity_sector.iloc[0]
    else:
        top_sector_name = "N/A"
        top_sector_pct = 0

    col1.metric("Equity Allocation", f"{equity_exposure:.2%}")
    col2.metric("Bond Allocation", f"{bond_exposure:.2%}")
    col3.metric("Top Country", top_country_name, f"{top_country_pct:.2%}")
    col4.metric("Top Equity Sector", top_sector_name, f"{top_sector_pct:.2%}")

    st.divider()

    # --- Tabs ---
    tab1, tab2, tab3, tab_funds, tab4 = st.tabs(["🌍 Overview", "📈 Equity Deep Dive", "🛡️ Bonds", "🔀 Funds", "📄 Raw Data"])

    # TAB 1: OVERVIEW
    with tab1:
        c1, c2 = st.columns(2)
        with c1:
            st.subheader("Asset Allocation")
            if not global_asset.empty:
                fig_asset = px.pie(global_asset, values='weight', names='asset_class', hole=0.4, color_discrete_sequence=px.colors.qualitative.Pastel)
                fig_asset.update_traces(hovertemplate='%{label}: %{value:.2%}')
                st.plotly_chart(fig_asset, use_container_width=True)
            else:
                st.info("No asset data available.")

        with c2:
            st.subheader("Global Geographic Exposure")
            if not global_country.empty:
                fig_geo = px.bar(global_country.head(10), x='weight', y='country', orientation='h', 
                                text_auto='.2%', title="Top 10 Countries (All Assets)", color='weight', color_continuous_scale='Bluyl')
                fig_geo.update_layout(yaxis={'categoryorder':'total ascending'})
                fig_geo.update_traces(hovertemplate='Country: %{y}<br>Weight: %{x:.2%}')
                st.plotly_chart(fig_geo, use_container_width=True)
            else:
                st.info("No country data available.")

        st.subheader("Currency Exposure")
        global_currency = views.get("global_by_currency", pd.DataFrame())
        if not global_currency.empty:
            st.caption(
                "The currency each holding trades in. Hedged ETFs count as the currency set in the portfolio "
                "editor's Currency column: fund files don't reveal hedging, so set it there."
            )
            fig_currency = px.bar(global_currency.head(10), x='weight', y='currency', orientation='h', text_auto='.2%',
                                  title="Top 10 Currencies (All Assets)", color='weight', color_continuous_scale='Bluyl')
            fig_currency.update_layout(yaxis={'categoryorder': 'total ascending'})
            fig_currency.update_traces(hovertemplate='Currency: %{y}<br>Weight: %{x:.2%}')
            st.plotly_chart(fig_currency)
        else:
            st.info("No currency data available.")

    # TAB 2: EQUITY
    with tab2:
        st.caption("Note: Normalized to 100% of your Equity portion.")
        c1, c2 = st.columns(2)
        with c1:
            st.subheader("Sector Breakdown")
            df_sector = views.get("equity_by_sector", pd.DataFrame())
            if not df_sector.empty:
                fig_sec = px.treemap(df_sector, path=['sector'], values='weight_norm', color='weight_norm', color_continuous_scale='RdBu')
                fig_sec.update_traces(hovertemplate='Sector: %{label}<br>Weight: %{value:.2%}')
                st.plotly_chart(fig_sec, use_container_width=True)
            else:
                st.info("No equity sector data.")
        
        with c2:
            st.subheader("Country Exposure (Equity)")
            df_eq_country = views.get("equity_by_country", pd.DataFrame())
            if not df_eq_country.empty:
                fig_eq_geo = px.bar(df_eq_country.head(10), x='weight_norm', y='country', orientation='h',
                                    text_auto='.2%', color='weight_norm', color_continuous_scale='Viridis')
                fig_eq_geo.update_layout(yaxis={'categoryorder':'total ascending'})
                fig_eq_geo.update_traces(hovertemplate='Country: %{y}<br>Weight: %{x:.2%}')
                st.plotly_chart(fig_eq_geo, use_container_width=True)
            else:
                st.info("No equity country data.")

        st.subheader("Top 15 Individual Stocks")
        df_stock = views.get("equity_by_stock", pd.DataFrame())
        if not df_stock.empty:
            fig_stock = px.bar(df_stock.head(15), x='name', y='weight_norm', color='weight_norm', title="Top Stocks")
            fig_stock.update_traces(hovertemplate='Stock: %{x}<br>Weight: %{y:.2%}')
            st.plotly_chart(fig_stock, use_container_width=True)
        else:
            st.info("No equity stock data.")

    # TAB 3: BONDS
    with tab3:
        st.caption("Note: Normalized to 100% of your Bond portion.")
        c1, c2 = st.columns(2)
        with c1:
            st.subheader("Bond Types (Top 99%)")
            df_bonds = views.get("bond_by_type", pd.DataFrame())
            if not df_bonds.empty:
                # Filter top 99%
                df_bonds_filtered = df_bonds.copy()
                df_bonds_filtered['cum_weight'] = df_bonds_filtered['weight_norm'].cumsum()
                mask = df_bonds_filtered['cum_weight'].shift(fill_value=0) < 0.99
                df_bonds_filtered = df_bonds_filtered[mask]

                fig_bonds = px.bar(df_bonds_filtered, x='weight_norm', y='sector', orientation='h',
                                   text_auto='.2%', color='weight_norm', color_continuous_scale='Blues')
                fig_bonds.update_layout(yaxis={'categoryorder':'total ascending'})
                fig_bonds.update_traces(hovertemplate='Type: %{y}<br>Weight: %{x:.2%}')
                st.plotly_chart(fig_bonds, use_container_width=True)
            else:
                st.info("No Bond exposure detected.")

        with c2:
            st.subheader("Country Exposure (Bonds)")
            df_bond_country = views.get("bond_by_country", pd.DataFrame())
            if not df_bond_country.empty:
                fig_bd_geo = px.bar(df_bond_country.head(10), x='weight_norm', y='country', orientation='h',
                                    text_auto='.2%', color='weight_norm', color_continuous_scale='Teal')
                fig_bd_geo.update_layout(yaxis={'categoryorder':'total ascending'})
                fig_bd_geo.update_traces(hovertemplate='Country: %{y}<br>Weight: %{x:.2%}')
                st.plotly_chart(fig_bd_geo, use_container_width=True)
            else:
                st.info("No bond country data.")

        st.subheader("Maturity Distribution")
        df_bond_maturity = views.get("bond_by_maturity", pd.DataFrame())
        if not df_bond_maturity.empty:
            na_weight = df_bond_maturity.loc[df_bond_maturity['maturity_bucket'] == 'N/A', 'weight_norm'].sum()
            if na_weight > 0:
                st.caption(f"Maturity unknown for {na_weight:.1%} of your bond weight (couldn't resolve a maturity date for those holdings).")

            fig_maturity = px.bar(df_bond_maturity, x='maturity_bucket', y='weight_norm',
                                   text_auto='.2%', color='weight_norm', color_continuous_scale='Purples',
                                   category_orders={'maturity_bucket': MATURITY_BUCKET_ORDER})
            fig_maturity.update_layout(xaxis_title="Time to Maturity", yaxis_title="Weight (% of Bonds)")
            fig_maturity.update_traces(hovertemplate='Maturity: %{x}<br>Weight: %{y:.2%}')
            st.plotly_chart(fig_maturity, use_container_width=True)
        else:
            st.info("No bond maturity data.")

    # TAB: FUNDS
    with tab_funds:
        st.subheader("Fund Overlap")
        st.caption("How much of each pair of equity funds is the same stocks in the same weights. 100% = identical.")
        overlap = fund_overlap(all_holdings, [s["fund"] for s in sources])
        if len(overlap) > 1:
            fig_overlap = px.imshow(overlap, text_auto='.0%', zmin=0, zmax=1, color_continuous_scale='Blues', aspect='auto')
            fig_overlap.update_traces(hovertemplate='%{y}<br>%{x}<br>Overlap: %{z:.1%}<extra></extra>')
            fig_overlap.update_layout(coloraxis_showscale=False, xaxis_title=None, yaxis_title=None)
            st.plotly_chart(fig_overlap)
        else:
            st.info("Add at least two equity funds to see their overlap.")

        st.subheader("Where does an exposure come from?")
        dimensions = {"Stock": "stock", "Country": "country", "Currency": "currency", "Equity sector": "sector"}
        c1, c2 = st.columns([1, 3])
        dimension = dimensions[c1.selectbox("Look at", list(dimensions))]
        candidates = equity_holdings if dimension == "sector" else all_holdings
        options = candidates.groupby(dimension)["weight"].sum().sort_values(ascending=False)
        options = options[options > 0]
        if not options.empty:
            choice = c2.selectbox("Exposure (largest first, type to search)", options.index)
            parts = exposure_by_fund(all_holdings, dimension, choice)
            st.metric("Share of your whole portfolio", f"{options[choice]:.2%}")
            fig_parts = px.bar(parts, x='weight', y='fund', orientation='h', text_auto='.2%')
            fig_parts.update_layout(yaxis={'categoryorder': 'total ascending'}, yaxis_title=None,
                                    xaxis_title="Share of portfolio", xaxis_tickformat='.1%')
            fig_parts.update_traces(hovertemplate='%{y}<br>%{x:.2%}<extra></extra>')
            st.plotly_chart(fig_parts)
        else:
            st.info("No data for this breakdown.")

    # TAB 4: RAW DATA
    with tab4:
        st.markdown("### Explore all holdings")
        if all_holdings is not None and not all_holdings.empty:
            # Weights are fractions; the "%" format doesn't multiply by 100 itself
            st.dataframe(all_holdings.drop(columns="stock").assign(weight=all_holdings["weight"] * 100), use_container_width=True, height=600, column_config={
                "weight": st.column_config.NumberColumn("Weight", format="%.4f %%")
            })
            st.caption(f"Total rows: {len(all_holdings)}")
        else:
            st.warning("Raw holdings dataframe is empty.")

# --- Footer ---
st.markdown("---")
st.caption("Generated by Portfolio X-Ray | Data from iShares, Amundi, Vanguard & Xtrackers")