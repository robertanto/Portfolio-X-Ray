from abc import ABC, abstractmethod
import json
import math
import pandas as pd
import logging
from datetime import datetime
from pathlib import Path
from typing import Dict, List
import re
import urllib.parse
from .taxonomy import normalize_sector, normalize_asset_class, normalize_country, normalize_currency

logger = logging.getLogger(__name__)

# Share splits seen in practice, either way round
_SPLITS = (2, 3, 4, 5, 8, 10, 15, 20, 25, 30, 40, 50, 100, 200, 500, 1000)


def adjust_splits(prices: List) -> List:
    """
    Rescale prices before a share split, which divides the price of one share overnight
    without anybody losing money. No fund moves that much in a day otherwise.
    """
    adjusted, factor = [], 1.0
    following = None
    for day, price in reversed(prices):
        if following and not 0.6 < following / price < 1.6:
            ratio = following / price
            size = min(_SPLITS, key=lambda n: abs(math.log(n) - abs(math.log(ratio))))
            factor *= size if ratio > 1 else 1 / size
        adjusted.append([day, price * factor])
        following = price
    return adjusted[::-1]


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
        file_path = cache_dir / f"{self._safe_name(url)}.csv"

        # 1. Use the cache if asked to and it is readable
        if use_cache and file_path.exists():
            logger.info(f"Using cached file: {file_path}")
            try:
                return self._load_cached(file_path)
            except Exception as e:
                logger.warning(f"Unreadable cache {file_path}, forcing download. Error: {e}")

        # 2. Download. The file is only saved once it has parsed, so a bad response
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

    @staticmethod
    def _safe_name(url: str) -> str:
        """
        File name for a URL. Includes the query string, not just the path: a provider that
        identifies the fund via a query param would otherwise collide every such fund onto
        the same cache file.
        """
        parsed = urllib.parse.urlparse(url)
        safe_name = re.sub(r"[^A-Za-z0-9]+", "_", (parsed.path.strip("/") + "_" + parsed.query))
        # If the name is too short (e.g. home page), use a hash or generic name
        return safe_name if len(safe_name) >= 5 else "etf_" + str(abs(hash(url)))

    def _download_market(self, url: str) -> Dict:
        """
        Internal method: the fund's price history and facts, as far as they are published:
          prices        [[ISO date, price], ...], oldest first, with dividends if possible
          currency      of the prices
          ter, yield, coupon   fractions (0.002 for 0.20%); yield is to maturity
          pe, pb, duration     plain numbers
          distributing  True if dividends are paid out and missing from the prices
          as_of         date of the facts
        """
        raise NotImplementedError("this provider has no price history here")

    def fetch_market(self, url: str, cache_dir: Path, use_cache: bool = True) -> Dict:
        """Public method: price history and fund facts, cached like the holdings."""
        file_path = cache_dir / f"{self._safe_name(url)}.json"
        if use_cache and file_path.exists():
            try:
                return json.loads(file_path.read_text(encoding="utf-8"))
            except ValueError as e:
                logger.warning(f"Unreadable cache {file_path}, forcing download. Error: {e}")
        try:
            data = self._download_market(url)
            data["prices"] = adjust_splits([[day, price] for day, price in data["prices"] if price and price > 0])
            if not data["prices"] or not data["currency"]:
                raise ValueError("No prices, or no currency for them, in the provider's data")
        except Exception as e:
            if use_cache or not file_path.exists():
                raise
            logger.warning(f"Refresh failed for {url}, using previous copy. Error: {e}")
            return json.loads(file_path.read_text(encoding="utf-8"))
        cache_dir.mkdir(parents=True, exist_ok=True)
        file_path.write_text(json.dumps(data), encoding="utf-8")
        return data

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