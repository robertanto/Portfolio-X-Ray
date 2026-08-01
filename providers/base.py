from abc import ABC, abstractmethod
import pandas as pd
import logging
from pathlib import Path
import re
import urllib.parse
from .taxonomy import normalize_sector, normalize_asset_class, normalize_country

logger = logging.getLogger(__name__)

class ETFProvider(ABC):
    """
    Abstract Base Class with built-in Caching.
    """
    REQUIRED_COLUMNS = ["ticker", "name", "sector", "country", "asset_class", "weight"]
    # Numeric columns that not every provider can supply (e.g. bond time-to-maturity).
    # Missing ones are filled with NaN rather than forced/faked.
    OPTIONAL_NUMERIC_COLUMNS = ["years_to_maturity"]

    @abstractmethod
    def can_handle(self, url: str) -> bool:
        pass

    @abstractmethod
    def _download_raw(self, url: str) -> bytes:
        """
        Internal method: Just get the raw bytes (CSV/JSON) from the web.
        Don't worry about saving files here.
        """
        pass

    @abstractmethod
    def _parse_raw(self, raw_data: bytes) -> pd.DataFrame:
        """
        Internal method: Convert raw bytes into the Standard DataFrame.
        """
        pass

    def fetch_holdings(self, url: str, cache_dir: Path, use_cache: bool = True) -> pd.DataFrame:
        """
        Public method: Handles Caching + Downloading + Parsing.
        """
        # 1. Generate a safe filename from the URL (e.g., ishares_sp500.csv).
        # Includes the query string, not just the path: some providers (e.g.
        # Invesco) identify the fund via a query param, so path-only would
        # collide every such fund onto the same cache file.
        parsed = urllib.parse.urlparse(url)
        safe_name = re.sub(r"[^A-Za-z0-9]+", "_", (parsed.path.strip("/") + "_" + parsed.query))
        # If the name is too short (e.g. home page), use a hash or generic name
        if len(safe_name) < 5:
             safe_name = "etf_" + str(abs(hash(url)))
        
        file_path = cache_dir / f"{safe_name}.csv"

        raw_content = None

        # 2. Check Cache
        if use_cache and file_path.exists():
            logger.info(f"Using cached file: {file_path}")
            try:
                with open(file_path, "rb") as f:
                    raw_content = f.read()
            except Exception as e:
                logger.warning(f"Corrupt cache {file_path}, forcing download. Error: {e}")

        # 3. Download if needed
        if raw_content is None:
            logger.info(f"Downloading fresh data for: {url}")
            raw_content = self._download_raw(url)
            
            # Save to cache
            cache_dir.mkdir(parents=True, exist_ok=True)
            with open(file_path, "wb") as f:
                f.write(raw_content)
            logger.info(f"Saved cache to: {file_path}")

        # 4. Parse and Validate
        df = self._parse_raw(raw_content)
        return self._validate_output(df)

    def _validate_output(self, df: pd.DataFrame) -> pd.DataFrame:
        # Ensure standardized output
        for col in self.REQUIRED_COLUMNS:
            if col not in df.columns:
                # Create missing columns
                df[col] = "Unknown" if col != "weight" else 0.0

        for col in self.OPTIONAL_NUMERIC_COLUMNS:
            if col not in df.columns:
                df[col] = pd.NA

        # Keep only required + optional columns
        df = df[self.REQUIRED_COLUMNS + self.OPTIONAL_NUMERIC_COLUMNS].copy()

        # --- FIX START ---
        # 1. Fill NaNs in string columns so downstream filters don't crash
        str_cols = ["ticker", "name", "sector", "country", "asset_class"]
        for col in str_cols:
            # Fill NaN with 'Unknown' and ensure it is a string
            df[col] = df[col].fillna("Unknown").astype(str)
        # --- FIX END ---

        # 2. Ensure weight is numeric
        df["weight"] = pd.to_numeric(df["weight"], errors="coerce").fillna(0.0)

        # 2b. Normalize asset_class/sector/country across providers: same real category,
        # different raw labels per provider (Italian, English, ISO codes...). Without
        # this, the same country/sector/asset class shows up as separate entries once
        # holdings from multiple providers are combined. See providers/taxonomy.py.
        df["asset_class"] = df["asset_class"].apply(normalize_asset_class)
        df["sector"] = df.apply(lambda row: normalize_sector(row["sector"], row["asset_class"]), axis=1)
        df["country"] = df["country"].apply(normalize_country)

        # 3. Optional numeric columns stay NaN when a provider can't supply them
        for col in self.OPTIONAL_NUMERIC_COLUMNS:
            df[col] = pd.to_numeric(df[col], errors="coerce")

        return df