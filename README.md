# Portfolio X-Ray 📊

**Portfolio X-Ray** is a Python-based tool designed to analyze investment portfolios with a specific focus on looking through **ETFs** (currently **iShares**, **Amundi**, **Vanguard**, **Xtrackers**, **UBS**, and **Invesco**). It scrapes/queries the underlying holdings for each ETF provider, aggregates them with your manual assets (Crypto, Cash, etc.), and provides a deep-dive interactive dashboard.

<img src="./assets/global.png" style="max-width:600px; width:100%">

## ✨ Features

-   **Deep Look-Through**: Automatically downloads and parses the underlying holdings for iShares, Amundi, Vanguard, Xtrackers, UBS, and Invesco ETFs to analyze the actual underlying stocks and bonds.
-   **Smart Aggregation**: breaks down your portfolio by:
    -   **Asset Class** (Equity, Bond, Crypto, etc.)
    -   **Geography** (Country exposure across all assets)
    -   **Sector** (Technology, Financials, etc.) and **Bond Type** (Government, Corporate, etc.) - normalized to a shared taxonomy so holdings from different providers merge correctly instead of fragmenting
    -   **Bond Maturity** (Time-to-maturity distribution across your bond holdings)
    -   **Single Stock Exposure** (See your overlap in Apple, Microsoft, etc.)
-   **Interactive Dashboard**: A "lovely" Streamlit interface to visualize data.
-   **Live Sandbox**: Edit your portfolio composition directly in the dashboard to simulate changes without modifying your config file.
-   **Smart Caching**: Saves downloaded files locally to `data/raw` to avoid repeated downloads and speed up loading.

<img src="./assets/equity.png" style="max-width:600px; width:100%">

## 📂 Project Structure

-   **`dashboard.py`**: The frontend application (Streamlit). Handles the UI and interactive plotting.
-   **`portfolio_manager.py`**: The core logic. Fetches holdings per provider, applies portfolio weights, and aggregates the data.
-   **`providers/`**: Plug-and-play ETF providers. Each provider (e.g. `ishares.py`, `amundi.py`, `vanguard.py`, `xtrackers.py`, `ubs.py`, `invesco.py`) implements downloading and parsing for one ETF issuer; `factory.py` picks the right provider based on the URL. Add a new issuer by dropping in a new provider class and registering it in the factory. `taxonomy.py` normalizes sector/asset-class/country labels across providers (each uses a different language and/or classification scheme) so holdings merge reliably instead of showing up as duplicate categories. `ubs.py` and `invesco.py` are the two exceptions to the "plain HTTP request" rule: both sites block requests/curl-style clients at the network edge (Akamai/Fastly bot-management), so those two providers drive a real headless Chromium via Playwright instead - expect them to take a few seconds each, versus a fraction of a second for the rest.
-   **`portfolio.yaml`**: (Optional) Your initial portfolio configuration file.
-   **`requirements.txt`**: Python dependencies.
-   **`data/`**: Directory where raw and processed CSV/JSON files are stored.

## 🚀 Installation

1.  **Clone or download** this repository.
2.  **Install dependencies**:
    ```bash
    pip install -r requirements.txt
    ```
3.  **Install the Playwright browser** (needed only for the UBS and Invesco providers, which drive a real headless Chromium to get past those sites' bot-detection):
    ```bash
    playwright install chromium
    ```

## ⚙️ Configuration

You can define your portfolio in `portfolio.yaml`. If the file is missing, the app will create a dummy one for you.

**Format:**

```yaml
- url: "[https://www.ishares.com/it/investitore-privato/](https://www.ishares.com/it/investitore-privato/)..." # Link to ETF page
  weight: 0.60  # 60% allocation

- name: "Bitcoin"
  asset_class: "Crypto"
  weight: 0.10  # 10% allocation

- name: "Cash"
  asset_class: "Liquidità"
  weight: 0.30  # 30% allocation
```

## 🖥️ Usage

Run the dashboard using the following command:

```bash
python -m streamlit run dashboard.py
```

*Note: On Windows, using `python -m streamlit` is often more reliable than just `streamlit`.*

### In the Dashboard:

1.  **Sidebar**: Toggle "Skip Download" to use cached data or force a fresh download from the provider.
2.  **Expandable Editor**: Click **"Edit Portfolio Composition"** to change weights or add new assets on the fly. Click **"🚀 Update Analysis"** to see the results immediately.

<img src="./assets/portfolio_editing.png" style="max-width:600px; width:100%">


## ⚠️ Disclaimer

This tool relies on provider-specific website structures and internal APIs, which are not officially documented and may change without notice:
-   **iShares**: relies on the HTML structure of the iShares Italy website (`ISharesProvider`) to locate the holdings CSV.
-   **Amundi**: relies on an internal, undocumented ProductAPI endpoint (`AmundiProvider`) used by the Amundi ETF website's own composition export feature.
-   **Vanguard**: relies on an internal, undocumented GraphQL endpoint (`VanguardProvider`) used by the Vanguard Italy website's own "Dati del portafoglio" section.
-   **Xtrackers**: relies on an undocumented, unauthenticated static XLSX export endpoint (`XtrackersProvider`, `etf.dws.com/etfdata/export/...`) whose column layout may change without notice. Note that this export has no per-holding bond maturity date, so Xtrackers bond funds won't contribute to the Bond Maturity breakdown.
-   **UBS**: relies on an internal, undocumented GraphQL API (`UBSProvider`) behind Akamai bot-management that blocks plain HTTP requests - fetched via a headless Chromium (Playwright) instead, so this provider is slower (a few seconds) than the rest and needs `playwright install chromium` to have been run. Note this API exposes no per-holding sector or country data for any fund, so UBS holdings won't contribute to the sector/country breakdowns (only asset class, and maturity for bonds).
-   **Invesco**: relies on an internal, undocumented JSON API on `dng-api.invesco.com` (`InvescoProvider`) behind Fastly bot-management that blocks plain HTTP requests - also fetched via headless Chromium, same latency/setup caveat as UBS. Same sector/country gap as UBS, but notably richer bond metadata (real maturity date, coupon, and credit rating per holding) than any other provider here.

If any provider changes their website or API, the corresponding scraper may need updating.
This tool is for informational purposes only and does not constitute financial advice.