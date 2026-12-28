# Portfolio X-Ray 📊

**Portfolio X-Ray** is a Python-based tool designed to analyze investment portfolios with a specific focus on looking through **ETFs** (currently **iShares**, **Amundi**, and **Xtrackers**; see [Supported providers](#-supported-providers)). It scrapes/queries the underlying holdings for each ETF provider, aggregates them with your manual assets (Crypto, Cash, etc.), and provides a deep-dive interactive dashboard.

<img src="./assets/web.png" style="max-width:800px; width:100%">

## ✨ Features

-   **Deep Look-Through**: Automatically downloads and parses the underlying holdings for iShares, Amundi, and Xtrackers ETFs to analyze the actual underlying stocks and bonds.
-   **Smart Aggregation**: breaks down your portfolio by:
    -   **Asset Class** (Equity, Bond, Crypto, etc.)
    -   **Geography** (Country exposure across all assets)
    -   **Currency** (What your holdings trade in, taking hedged ETFs into account)
    -   **Sector** (Technology, Financials, etc.) and **Bond Type** (Government, Corporate, etc.) - normalized to a shared taxonomy so holdings from different providers merge correctly instead of fragmenting
    -   **Bond Maturity** (Time-to-maturity distribution across your bond holdings)
    -   **Single Stock Exposure** (See your overlap in Apple, Microsoft, etc.)
-   **Fund Overlap**: See how much your equity funds duplicate each other, and which funds any stock, country or sector exposure comes from.
-   **Web App**: A React interface that draws your portfolio as one bar you can drag, flowing into the countries, currencies, asset classes and sectors behind it, with a world map and a map of your largest companies. Works on desktop and phone-sized screens. The original Streamlit dashboard is still included.
-   **Live Sandbox**: Edit your portfolio composition directly in the dashboard to simulate changes without modifying your config file. Save variants as named scenarios (stored in `data/scenarios`).
-   **Before / After**: Compare what you're trying with your saved portfolio or any saved scenario, by asset class, country, currency, sector or stock.
-   **Visible Data Problems**: The dashboard warns when a fund fails to load or refresh, its data is over 30 days old, or its holdings don't add up to about 100%.
-   **Benchmark**: See where your equities are over- or underweight against MSCI World, MSCI ACWI or any supported ETF, plus your active share.
-   **Smart Caching**: Saves downloaded files locally to `data/raw` to avoid repeated downloads and speed up loading.

**Companies, compared with a benchmark**

<img src="./assets/web_companies.png" style="max-width:800px; width:100%">

*Screenshots use the example `portfolio.yaml`, which exists to show the app and is not a suggestion of what to hold.*

## 🏦 Supported providers

Last checked against the live sites in December 2026:

| Provider | Status | Bond type | Bond maturity | Currency |
|---|---|---|---|---|
| iShares | ✅ Works | ✅ | ✅ | ✅ |
| Amundi | ✅ Works | ✅ | ✅ | ✅ |
| Xtrackers | ✅ Works | ⚠️ Mostly missing from its export, shown as "Unknown" | ❌ | ✅ |
| Vanguard | ❌ Its website currently refuses automated downloads | – | – | – |

Synthetic (swap) ETFs, such as the Amundi S&P 500 in the example, publish the basket of securities they hold, which differs from the index they track. Their look-through and overlap reflect that basket.

## 📂 Project Structure

-   **`web/`**: The web app (React, TypeScript, Vite).
-   **`api.py`**: The local HTTP API the web app uses. It also serves the built app.
-   **`dashboard.py`**: The original Streamlit dashboard.
-   **`portfolio_manager.py`**: The core logic. Fetches holdings per provider, applies portfolio weights, and aggregates the data.
-   **`analysis.py`**: Fund overlap, per-fund breakdowns and comparisons, computed from the combined holdings.
-   **`scenarios.py`**: Saves and loads named portfolio variants.
-   **`providers/`**: Plug-and-play ETF providers. Each provider (e.g. `ishares.py`, `amundi.py`, `vanguard.py`, `xtrackers.py`) implements downloading and parsing for one ETF issuer; `factory.py` picks the right provider based on the URL. Add a new issuer by dropping in a new provider class and registering it in the factory. `taxonomy.py` normalizes sector/asset-class/country labels across providers (each uses a different language and/or classification scheme) so holdings merge reliably instead of showing up as duplicate categories. Providers are only added here if they can supply real per-holding sector/country data - a provider whose API can't expose that (UBS, Invesco) was deliberately left out rather than have its holdings silently show up as "Unknown" in those breakdowns.
-   **`portfolio.yaml`**: The example portfolio.
-   **`portfolio.local.yaml`**: Your own portfolio (git-ignored, used instead of the example when it exists).
-   **`requirements.txt`**: Python dependencies.
-   **`data/`**: Directory where raw and processed CSV/JSON files are stored.

## 🚀 Installation

1.  **Clone or download** this repository.
2.  **Install the Python dependencies**:
    ```bash
    pip install -r requirements.txt
    ```
3.  **Build the web app** (needs [Node.js](https://nodejs.org) 22.12 or newer; skip this if you only want the Streamlit dashboard):
    ```bash
    cd web
    npm install
    npm run build
    ```

## ⚙️ Configuration

The app starts with the example in `portfolio.yaml`. To use your own, copy it to `portfolio.local.yaml` and edit that. The app uses it instead of the example when it exists, and git ignores it, so your real holdings are never committed. Restart or refresh the page after editing.

**Format:**

```yaml
- url: "https://www.blackrock.com/it/investitori-privati/products/251850/ishares-msci-acwi-ucits-etf" # Link to ETF page
  weight: 0.60  # 60% allocation

- name: "Bitcoin"
  asset_class: "Crypto"
  weight: 0.10  # 10% allocation

- name: "Cash"
  asset_class: "Liquidità"
  currency: "EUR"
  weight: 0.30  # 30% allocation
```

`currency` is optional. Set it on **currency-hedged ETFs** (the currency they are hedged to) and on cash. Fund files list the currency of each underlying bond or stock but not whether the fund hedges it, so without this a hedged ETF looks unhedged.

## 🖥️ Usage

```bash
python api.py
```

Then open http://localhost:8000. Only your own computer can reach it: there are no accounts, so don't expose it to a network.

-   **Change the mix**: Drag the grip between two holdings to move money from one to the other (or focus it and use the arrow keys). The picture follows as you drag, and shows what changed since you opened the portfolio.
-   **Edit a holding**: Select it to type an exact weight, set its currency hedge or remove it. Choose where the money comes from or goes to: all the others, or any one of them. **Undo** takes back any change.
-   **Keep a variant**: Your portfolio file is never changed. Use **Save as a scenario**.
-   **Trace money**: Point at a holding or a country to follow it. Select a company or a bar to see which funds it comes from.
-   **Compare with**: Your starting portfolio, a benchmark or a saved scenario. Any ETF can be a benchmark: save it alone as a scenario at 100%.
-   **Refresh data**: Downloads every fund again. If that fails, the previous copy is kept and you'll see a warning.

To work on the web app itself, keep `python api.py` running and start `npm run dev` in `web/`.

### Streamlit dashboard

```bash
python -m streamlit run dashboard.py
```

<img src="./assets/global.png" style="max-width:600px; width:100%">

Open **"Edit Portfolio Composition"** to change weights or add assets, then click **"🚀 Update Analysis"**.

<img src="./assets/portfolio_editing.png" style="max-width:600px; width:100%">

## ⚠️ Disclaimer

This tool relies on provider-specific website structures and internal APIs, which are not officially documented and may change without notice:
-   **iShares**: relies on the HTML structure of the iShares Italy website (`ISharesProvider`) to locate the holdings CSV.
-   **Amundi**: relies on an internal, undocumented ProductAPI endpoint (`AmundiProvider`) used by the Amundi ETF website's own composition export feature.
-   **Vanguard**: `VanguardProvider` relies on an internal, undocumented GraphQL endpoint. The site's firewall currently refuses it, so new downloads fail with a warning in the dashboard.
-   **Xtrackers**: relies on an undocumented, unauthenticated static XLSX export endpoint (`XtrackersProvider`, `etf.dws.com/etfdata/export/...`) whose column layout may change without notice. Note that this export has no per-holding bond maturity date, so Xtrackers bond funds won't contribute to the Bond Maturity breakdown.

**Not supported**: UBS and Invesco were evaluated but dropped - their APIs expose no per-holding sector or country data for any fund, so every holding from them would show up as "Unknown" in those breakdowns. Rather than blend in silently-incomplete data, those two sources were left out entirely.

If any provider changes their website or API, the corresponding scraper may need updating.
This tool is for informational purposes only and does not constitute financial advice.