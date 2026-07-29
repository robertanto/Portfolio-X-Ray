from abc import ABC, abstractmethod
import pandas as pd
import logging
from pathlib import Path
import re
import urllib.parse

logger = logging.getLogger(__name__)

class ETFProvider(ABC):
    """
    Abstract Base Class with built-in Caching.
    """
    REQUIRED_COLUMNS = ["ticker", "name", "sector", "country", "asset_class", "weight"]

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
        # 1. Generate a safe filename from the URL (e.g., ishares_sp500.csv)
        safe_name = re.sub(r"[^A-Za-z0-9]+", "_", urllib.parse.urlparse(url).path.strip("/"))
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
        
        # Keep only required columns
        df = df[self.REQUIRED_COLUMNS].copy()
        
        # --- FIX START ---
        # 1. Fill NaNs in string columns so downstream filters don't crash
        str_cols = ["ticker", "name", "sector", "country", "asset_class"]
        for col in str_cols:
            # Fill NaN with 'Unknown' and ensure it is a string
            df[col] = df[col].fillna("Unknown").astype(str)
        # --- FIX END ---

        # 2. Ensure weight is numeric
        df["weight"] = pd.to_numeric(df["weight"], errors="coerce").fillna(0.0)
        
        return df