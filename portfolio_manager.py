import pandas as pd
import logging
from pathlib import Path
from typing import List, Dict
from providers.factory import ProviderFactory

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

class PortfolioManager:
    def __init__(self, portfolio_config: List[Dict]):
        self.config = portfolio_config
        self.holdings = pd.DataFrame()

    def fetch_and_process(self, skip_download: bool = False):
        """
        skip_download: If True, prefers local files in data/raw. 
                       If False, forces a fresh download.
        """
        data_frames = []
        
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
                    
                    df["weight"] = df["weight"] * allocation_weight
                    data_frames.append(df)

                except Exception as e:
                    logger.error(f"Error processing {url}: {e}")
            else:
                # Manual assets
                df = pd.DataFrame([{
                    "ticker": item.get("name", "MANUAL").upper(),
                    "name": item.get("name", "Unknown"),
                    "asset_class": item.get("asset_class", "Other"),
                    "sector": None,
                    "country": None,
                    "weight": allocation_weight
                }])
                data_frames.append(df)

        if data_frames:
            self.holdings = pd.concat(data_frames, ignore_index=True)
        else:
            self.holdings = pd.DataFrame()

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

        # Grouped by name only: "ticker" isn't comparable across providers (ISIN vs
        # SEDOL vs local exchange ticker), so the same stock from two providers would
        # otherwise show as two separate bars/stacked segments under one label. Providers
        # also disagree on casing ("APPLE INC" vs "Apple Inc"), so group on a
        # case/whitespace-normalized key and keep one of the original spellings for display.
        if not equities.empty:
            equities["_name_key"] = equities["name"].str.strip().str.upper()
            equity_by_stock = (
                equities.groupby("_name_key")
                .agg(name=("name", "first"), weight_norm=("weight_norm", "sum"))
                .reset_index(drop=True)
                .sort_values("weight_norm", ascending=False)
            )
        else:
            equity_by_stock = pd.DataFrame(columns=["name", "weight_norm"])

        return {
            "global_by_asset": group_sort(df, "asset_class"),
            "global_by_country": group_sort(df, "country"),
            "equity_by_stock": equity_by_stock,
            "equity_by_sector": equities.groupby("sector")["weight_norm"].sum().reset_index().sort_values("weight_norm", ascending=False),
            "equity_by_country": equities.groupby("country")["weight_norm"].sum().reset_index().sort_values("weight_norm", ascending=False),
            "bond_by_type": bonds.groupby("sector")["weight_norm"].sum().reset_index().sort_values("weight_norm", ascending=False),
            "bond_by_country": bonds.groupby("country")["weight_norm"].sum().reset_index().sort_values("weight_norm", ascending=False),
            "bond_by_maturity": bond_by_maturity,
            "all_holdings": df.sort_values("weight", ascending=False)
        }