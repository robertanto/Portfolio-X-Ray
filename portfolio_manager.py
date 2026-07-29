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
        # Check for "azionario" (Equity). Ensure we handle NaNs safely.
        is_equity = df["asset_class"].str.lower().eq("azionario") | df["asset_class"].str.lower().str.contains("equity", na=False)
        equities = df[is_equity].copy()
        
        if not equities.empty:
            equities["weight_norm"] = equities["weight"] / equities["weight"].sum()
        else:
            equities["weight_norm"] = 0

        # 2. Bond Logic
        # Check for "obbligazionario" or "bond". Pass na=False!
        is_bond = df["asset_class"].str.lower().str.contains("obbligazionario|bond", na=False)
        bonds = df[is_bond].copy()
        
        if not bonds.empty:
            bonds["weight_norm"] = bonds["weight"] / bonds["weight"].sum()
        else:
             bonds["weight_norm"] = 0

        # ... (Rest of the function remains the same) ...
        
        return {
            "global_by_asset": group_sort(df, "asset_class"),
            "global_by_country": group_sort(df, "country"),
            "global_by_sector": group_sort(df, "sector"),
            "equity_by_stock": equities.groupby(["ticker", "name"])["weight_norm"].sum().reset_index().sort_values("weight_norm", ascending=False),
            "equity_by_sector": equities.groupby("sector")["weight_norm"].sum().reset_index().sort_values("weight_norm", ascending=False),
            "equity_by_country": equities.groupby("country")["weight_norm"].sum().reset_index().sort_values("weight_norm", ascending=False),
            "bond_by_type": bonds.groupby("sector")["weight_norm"].sum().reset_index().sort_values("weight_norm", ascending=False),
            "bond_by_country": bonds.groupby("country")["weight_norm"].sum().reset_index().sort_values("weight_norm", ascending=False),
            "all_holdings": df.sort_values("weight", ascending=False)
        }