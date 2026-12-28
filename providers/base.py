from abc import ABC, abstractmethod
import pandas as pd
import logging
from datetime import datetime
from pathlib import Path
import re
import urllib.parse
from .taxonomy import normalize_sector, normalize_asset_class, normalize_country, normalize_currency

logger = logging.getLogger(__name__)

class ETFProvider(ABC):
    """
    Abstract Base Class with built-in Caching.
    """
    REQUIRED_COLUMNS = ["ticker", "name", "sector", "country", "asset_class", "weight"]
    # Numeric columns that not every provider can supply (e.g. bond time-to-maturity).
    # Missing ones are filled with NaN rather than forced/faked.
    OPTIONAL_NUMERIC_COLUMNS = ["years_to_maturity"]
    # Text columns not every provider can supply; missing ones become "Unknown".
    OPTIONAL_TEXT_COLUMNS = ["currency"]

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
        # Includes the query string, not just the path: a provider that identifies
        # the fund via a query param would otherwise collide every such fund onto
        # the same cache file.
        parsed = urllib.parse.urlparse(url)
        safe_name = re.sub(r"[^A-Za-z0-9]+", "_", (parsed.path.strip("/") + "_" + parsed.query))
        # If the name is too short (e.g. home page), use a hash or generic name
        if len(safe_name) < 5:
             safe_name = "etf_" + str(abs(hash(url)))
        
        file_path = cache_dir / f"{safe_name}.csv"

        # 2. Use the cache if asked to and it is readable
        if use_cache and file_path.exists():
            logger.info(f"Using cached file: {file_path}")
            try:
                return self._load_cached(file_path)
            except Exception as e:
                logger.warning(f"Unreadable cache {file_path}, forcing download. Error: {e}")

        # 3. Download. The file is only saved once it has parsed, so a bad response
        # (e.g. a maintenance page) can never replace a good cached copy.
        try:
            logger.info(f"Downloading fresh data for: {url}")
            raw_content = self._download_raw(url)
            df = self._parse_and_check(raw_content)
        except Exception as e:
            if use_cache or not file_path.exists():
                raise
            # A forced refresh failed: fall back to the previous copy, and say so.
            try:
                df = self._load_cached(file_path)
            except Exception:
                raise e
            logger.warning(f"Refresh failed for {url}, using previous copy. Error: {e}")
            df.attrs["refresh_error"] = str(e)
            return df

        cache_dir.mkdir(parents=True, exist_ok=True)
        with open(file_path, "wb") as f:
            f.write(raw_content)
        logger.info(f"Saved cache to: {file_path}")
        df.attrs["downloaded_at"] = datetime.now()
        return df

    def _load_cached(self, file_path: Path) -> pd.DataFrame:
        df = self._parse_and_check(file_path.read_bytes())
        df.attrs["downloaded_at"] = datetime.fromtimestamp(file_path.stat().st_mtime)
        return df

    def _parse_and_check(self, raw_content: bytes) -> pd.DataFrame:
        df = self._validate_output(self._parse_raw(raw_content))
        if not df["weight"].sum() > 0:
            raise ValueError("No holdings with a weight found in the provider's data")
        return df

    def _validate_output(self, df: pd.DataFrame) -> pd.DataFrame:
        # Ensure standardized output
        for col in self.REQUIRED_COLUMNS:
            if col not in df.columns:
                # Create missing columns
                df[col] = "Unknown" if col != "weight" else 0.0

        for col in self.OPTIONAL_NUMERIC_COLUMNS:
            if col not in df.columns:
                df[col] = pd.NA

        for col in self.OPTIONAL_TEXT_COLUMNS:
            if col not in df.columns:
                df[col] = "Unknown"

        # Keep only required + optional columns
        df = df[self.REQUIRED_COLUMNS + self.OPTIONAL_NUMERIC_COLUMNS + self.OPTIONAL_TEXT_COLUMNS].copy()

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
        df["currency"] = df["currency"].apply(normalize_currency)

        # 3. Optional numeric columns stay NaN when a provider can't supply them
        for col in self.OPTIONAL_NUMERIC_COLUMNS:
            df[col] = pd.to_numeric(df[col], errors="coerce")

        return df