import re
import pandas as pd
import logging
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Tuple
from providers.factory import ProviderFactory
from providers.taxonomy import normalize_currency

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# Define directory for caching
DATA_DIR = Path("data")
RAW_DIR = DATA_DIR / "raw"

# Ordered bucket labels for the bond time-to-maturity distribution.
# "N/A" covers holdings a provider couldn't resolve a maturity date for.
MATURITY_BUCKET_ORDER = ["0-1y", "1-3y", "3-5y", "5-7y", "7-10y", "10-20y", "20y+", "N/A"]


def is_equity_class(asset_class: pd.Series) -> pd.Series:
    """
    "azionario" must be an exact match, not a substring check: "Obbligazionario"
    (Italian for Bond) contains "azionario" as a substring and would otherwise
    incorrectly count bonds as equity.
    """
    return asset_class.str.lower().eq("azionario") | asset_class.str.lower().str.contains("equity", na=False)


def is_bond_class(asset_class: pd.Series) -> pd.Series:
    return asset_class.str.lower().str.contains("obbligazionario|bond", na=False)


def _bucket_maturity(value: float) -> str:
    if pd.isna(value):
        return "N/A"
    if value <= 1:
        return "0-1y"
    if value <= 3:
        return "1-3y"
    if value <= 5:
        return "3-5y"
    if value <= 7:
        return "5-7y"
    if value <= 10:
        return "7-10y"
    if value <= 20:
        return "10-20y"
    return "20y+"


# A fund's holdings should add up to ~100%; beyond this gap the user is warned.
WEIGHT_SUM_TOLERANCE = 0.02
STALE_AFTER_DAYS = 30

NO_CURRENCY = "No currency (gold, crypto)"

# Words that providers add or drop freely around the same company's name
_FILLER_WORDS = {
    "INC", "INCORPORATED", "CORP", "CORPORATION", "CO", "COMPANY", "COS", "COMPANIES",
    "LTD", "LIMITED", "PLC", "NV", "SA", "AG", "SE", "SPA", "AND", "&", "REIT", "COM", "SHARES",
}
_NO_TICKER = {"", "-", "UNKNOWN", "NAN", "NONE"}


def _split_stock_name(name: str) -> Tuple[str, str]:
    """
    Company name without filler words, and share class if any:
    "VISA INC-CLASS A SHARES" -> ("VISA", "A"), "Texas Instruments  COM USD1" -> ("TEXAS INSTRUMENT", "").
    """
    words = re.sub(r"[^\w&]+", " ", str(name).upper().replace("'", "")).split()
    if len(words) > 1 and words[0] == "THE":
        words = words[1:]
    # The first word always stays, so a name can't be reduced to nothing
    words = words[:1] + [w for w in words[1:] if w not in _FILLER_WORDS and not re.fullmatch(r"USD[\d_]*", w)]

    share_class = ""
    if len(words) > 1 and re.fullmatch(r"[A-C]", words[-1]):
        share_class = words.pop()
        if len(words) > 1 and words[-1] in ("CLASS", "CL"):
            words.pop()
    words = [w[:-1] if len(w) > 4 and w.endswith("S") and not w.endswith("SS") else w for w in words]
    return " ".join(words), share_class


def _stock_keys(equities: pd.DataFrame) -> pd.Series:
    """
    One group id per stock. Two holdings are the same stock if they share any of:
      - the exact name (any country: providers disagree on e.g. Linde, US or Ireland)
      - the name minus filler words, in the same country (EQT Corp in the US and EQT AB
        in Sweden are different companies). Share classes stay apart if the company has
        several (Alphabet A and C); with only one, a name that omits it is the same stock
      - the ticker, in the same country (truncated names; other providers give an
        ISIN or SEDOL here, which simply won't match)
    """
    parent = {}

    def find(node):
        parent.setdefault(node, node)
        while parent[node] != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    columns = equities.reindex(columns=["name", "country", "ticker"]).fillna("").astype(str)
    split_names = [_split_stock_name(name) for name in columns["name"]]
    classes = {}
    for (company, share_class), country in zip(split_names, columns["country"]):
        if share_class:
            classes.setdefault((company, country), set()).add(share_class)

    rows = []
    for (name, country, ticker), (company, share_class) in zip(columns.itertuples(index=False), split_names):
        exact, ticker = name.strip().upper(), ticker.strip().upper()
        node = ("name", exact)
        rows.append(node)
        if len(classes.get((company, country), ())) < 2:
            share_class = ""
        links = [("company", company, share_class, country)]
        if ticker not in _NO_TICKER and country not in ("", "Unknown"):
            links.append(("ticker", ticker, country))
        for link in links:
            parent[find(link)] = find(node)
    return pd.Series([find(node)[1] for node in rows], index=equities.index)


_LABEL_WORDS = {
    "ishares": "iShares", "sp": "S&P", "msci": "MSCI", "usa": "USA", "esg": "ESG",
    "eur": "EUR", "usd": "USD", "gbp": "GBP",
}


def _fund_label(url: str) -> str:
    """Readable fund name from its page URL: ".../ishares-sp-500-ucits-etf" -> "iShares S&P 500"."""
    slug = _fund_slug(url)
    slug = re.sub(r"^[A-Za-z]{2}[A-Za-z0-9]{9}\d-", "", slug)           # Xtrackers' ISIN prefix
    slug = re.sub(r"-ucits.*$", "", slug.lower()).replace("s-p-", "sp-")
    name = " ".join(_LABEL_WORDS.get(w, w.capitalize()) for w in slug.split("-") if w) or url
    # The other providers put their name in the page address; Xtrackers' site doesn't
    return f"Xtrackers {name}" if "etf.dws.com" in url.lower() and "xtrackers" not in slug else name


def _fund_slug(url: str) -> str:
    """The last part of the URL that isn't just an ISIN."""
    parts = [p for p in url.split("?")[0].split("/") if p]
    if len(parts) > 1 and re.fullmatch(r"[A-Za-z]{2}[A-Za-z0-9]{9}\d", parts[-1]):
        return parts[-2]
    return parts[-1] if parts else url


def _hedge_currency(item: Dict):
    """
    The currency an ETF is hedged to, or None. Set by "currency" in the portfolio, or
    read from the URL when it says so ("...-eur-hedged-..."). Many URLs don't.
    """
    if item.get("currency"):
        return normalize_currency(item["currency"])
    match = re.search(r"\b(eur|usd|gbp|chf)-hedged\b", item["url"].lower())
    return match.group(1).upper() if match else None


def _manual_currency(item: Dict) -> str:
    if item.get("currency"):
        return normalize_currency(item["currency"])
    if str(item.get("asset_class", "")).lower() in ("commodity", "crypto"):
        return NO_CURRENCY
    return "Unknown"


class PortfolioManager:
    def __init__(self, portfolio_config: List[Dict]):
        self.config = portfolio_config
        self.holdings = pd.DataFrame()
        self.issues: List[str] = []    # problems the user must see, not just the log
        self.sources: List[Dict] = []  # per fund: when its data was downloaded
        self._labels: Dict[str, str] = {}  # fund URL -> unique display name

    def fetch_and_process(self, skip_download: bool = False):
        """
        skip_download: If True, prefers local files in data/raw. 
                       If False, forces a fresh download.
        """
        data_frames = []
        self.issues = []
        self.sources = []
        self._labels = {}
        
        # Ensure directory exists
        RAW_DIR.mkdir(parents=True, exist_ok=True)

        for item in self.config:
            allocation_weight = item.get("weight", 0.0)
            
            if "url" in item:
                url = item["url"]
                try:
                    provider = ProviderFactory.get_provider(url)
                    
                    # PASSING skip_download logic here
                    # If skip_download is True => use_cache is True
                    # If skip_download is False => use_cache is False (Force download)
                    df = provider.fetch_holdings(
                        url=url, 
                        cache_dir=RAW_DIR, 
                        use_cache=skip_download
                    )
                    
                    self._record_source(url, df)
                    df["fund"] = self._label(url)
                    if hedged_to := _hedge_currency(item):
                        df["currency"] = hedged_to
                    df["weight"] = df["weight"] * allocation_weight
                    data_frames.append(df)

                except Exception as e:
                    logger.error(f"Error processing {url}: {e}")
                    self.issues.append(
                        f"{self._label(url)} could not be loaded, so {allocation_weight:.1%} of the "
                        f"portfolio is missing from every chart. ({e})"
                    )
            else:
                # Manual assets
                df = pd.DataFrame([{
                    "fund": item.get("name", "Unknown"),
                    "ticker": item.get("name", "MANUAL").upper(),
                    "name": item.get("name", "Unknown"),
                    "asset_class": item.get("asset_class", "Other"),
                    "sector": None,
                    "country": None,
                    "currency": _manual_currency(item),
                    "weight": allocation_weight
                }])
                data_frames.append(df)

        if data_frames:
            self.holdings = pd.concat(data_frames, ignore_index=True)
        else:
            self.holdings = pd.DataFrame()

    def position_labels(self) -> List[str]:
        """Display name of each position, in portfolio order. Matches the "fund" column."""
        return [self._label(i["url"]) if "url" in i else i.get("name", "Unknown") for i in self.config]

    def _label(self, url: str) -> str:
        """Display name for a fund, numbered if two different URLs would share one."""
        if url not in self._labels:
            base = label = _fund_label(url)
            n = 2
            while label in self._labels.values():
                label = f"{base} ({n})"
                n += 1
            self._labels[url] = label
        return self._labels[url]

    def _record_source(self, url: str, df: pd.DataFrame):
        label = self._label(url)
        downloaded_at = df.attrs.pop("downloaded_at", None)
        refresh_error = df.attrs.pop("refresh_error", None)
        self.sources.append({"fund": label, "downloaded": downloaded_at})

        if refresh_error:
            self.issues.append(
                f"{label} could not be refreshed; showing the copy from "
                f"{downloaded_at:%d %b %Y}. ({refresh_error})"
            )
        elif downloaded_at and (age := (datetime.now() - downloaded_at).days) > STALE_AFTER_DAYS:
            self.issues.append(f"{label} data is {age} days old. Use \"Refresh Data\" to update it.")

        total = df["weight"].sum()
        if abs(total - 1) > WEIGHT_SUM_TOLERANCE:
            self.issues.append(
                f"{label} holdings add up to {total:.1%} instead of 100%, so its exposures are distorted."
            )

    def get_aggregated_views(self) -> Dict[str, pd.DataFrame]:
        if self.holdings.empty:
            return {}
            
        df = self.holdings.copy()
        
        def group_sort(dataframe, group_cols):
            return dataframe.groupby(group_cols)["weight"].sum().reset_index().sort_values("weight", ascending=False)

        # --- FIX: Use na=False to treat NaNs as False instead of crashing ---
        
        # 1. Equity Logic
        equities = df[is_equity_class(df["asset_class"])].copy()

        if not equities.empty:
            equities["weight_norm"] = equities["weight"] / equities["weight"].sum()
        else:
            equities["weight_norm"] = 0

        # 2. Bond Logic
        bonds = df[is_bond_class(df["asset_class"])].copy()
        
        if not bonds.empty:
            bonds["weight_norm"] = bonds["weight"] / bonds["weight"].sum()
        else:
             bonds["weight_norm"] = 0

        # 3. Bond Time-to-Maturity Distribution
        # "years_to_maturity" may be entirely absent if no fetched provider supplied it
        # (e.g. manual-assets-only portfolios)
        if "years_to_maturity" not in bonds.columns:
            bonds["years_to_maturity"] = pd.NA
        bonds["maturity_bucket"] = bonds["years_to_maturity"].apply(_bucket_maturity) if not bonds.empty else pd.Series(dtype=object)
        bond_by_maturity = bonds.groupby("maturity_bucket")["weight_norm"].sum().reset_index()
        bond_by_maturity["_order"] = bond_by_maturity["maturity_bucket"].map(MATURITY_BUCKET_ORDER.index)
        bond_by_maturity = bond_by_maturity.sort_values("_order").drop(columns="_order")

        # ... (Rest of the function remains the same) ...

        # The same stock is spelled differently across funds and providers; group on a
        # normalized key and keep one of the original spellings for display.
        if not equities.empty:
            equities["stock"] = equities.groupby(_stock_keys(equities))["name"].transform("first")
            df["stock"] = equities["stock"]
            equity_by_stock = (
                equities.groupby("stock")["weight_norm"].sum()
                .rename_axis("name").reset_index()
                .sort_values("weight_norm", ascending=False)
            )
        else:
            df["stock"] = None
            equity_by_stock = pd.DataFrame(columns=["name", "weight_norm"])

        return {
            "global_by_asset": group_sort(df, "asset_class"),
            "global_by_country": group_sort(df, "country"),
            "global_by_currency": group_sort(df, "currency") if "currency" in df.columns else pd.DataFrame(),
            "equity_by_stock": equity_by_stock,
            "equity_by_sector": equities.groupby("sector")["weight_norm"].sum().reset_index().sort_values("weight_norm", ascending=False),
            "equity_by_country": equities.groupby("country")["weight_norm"].sum().reset_index().sort_values("weight_norm", ascending=False),
            "bond_by_type": bonds.groupby("sector")["weight_norm"].sum().reset_index().sort_values("weight_norm", ascending=False),
            "bond_by_country": bonds.groupby("country")["weight_norm"].sum().reset_index().sort_values("weight_norm", ascending=False),
            "bond_by_maturity": bond_by_maturity,
            "all_holdings": df.sort_values("weight", ascending=False)
        }