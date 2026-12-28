import logging
import requests
import urllib.parse
import pandas as pd
from datetime import datetime
from io import BytesIO
from bs4 import BeautifulSoup
from .base import ETFProvider

logger = logging.getLogger(__name__)

class ISharesProvider(ETFProvider):
    HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; PortfolioBot/1.0)"}
    SEARCH_TEXTS = [
        "informazioni dettagliate sulle partecipazioni",  # IT
        "detailed holdings and analytics",                # US/UK
        "scarica le partecipazioni",                      # Alternative IT
        "download holdings"                               # Alternative EN
    ]
    
    COLUMN_MAPPING = {
        "ticker dell'emittente": "ticker",
        "issuer ticker": "ticker",
        "nome": "name",
        "name": "name",
        "settore": "sector",
        "sector": "sector",
        "area geografica": "country",
        "location": "country",
        "asset class": "asset_class",
        "ponderazione (%)": "weight",
        "weight (%)": "weight",
        "valore di mercato": "market_value",
        "market value": "market_value",
        "valuta di mercato": "currency",
        "market currency": "currency",
        # Maturity date only appears on bond-fund CSVs.
        "scadenza": "maturity_date",
        "maturity": "maturity_date",
    }

    # Largest gap (as a fraction of the fund) tolerated between a published weight and
    # the one derived from market value before market values are considered unreliable.
    MAX_WEIGHT_GAP = 0.0025

    def can_handle(self, url: str) -> bool:
        return "ishares.com" in url or "blackrock.com" in url

    def _download_raw(self, url: str) -> bytes:
        # 1. Scrape the page to find the dynamic CSV link
        csv_url = self._get_csv_url_from_page(url)
        
        # 2. Download the actual CSV content
        r = requests.get(csv_url, headers=self.HEADERS)
        r.raise_for_status()
        return r.content

    def _get_csv_url_from_page(self, page_url: str) -> str:
        r = requests.get(page_url, headers=self.HEADERS)
        r.raise_for_status()
        soup = BeautifulSoup(r.text, "lxml")

        for a in soup.find_all("a", href=True):
            href = a["href"]
            if href.startswith("#") or href.startswith("javascript"):
                continue
                
            text = (a.get_text() or "").strip().lower()
            for search_text in self.SEARCH_TEXTS:
                if search_text in text:
                    return urllib.parse.urljoin(page_url, href)
        raise RuntimeError(f"CSV link not found on page: {page_url}")

    def _parse_raw(self, raw_data: bytes) -> pd.DataFrame:
        # Decode
        content = raw_data.decode("utf-8", errors="ignore")
        lines = content.splitlines()

        # Find Header
        header_idx = next((i for i, l in enumerate(lines) if "Ticker dell" in l or "Issuer Ticker" in l), None)
        if header_idx is None:
            # Fallback: try reading directly, maybe it's already clean?
            header_idx = 0
            
        # Find Footer
        clean_lines = lines[header_idx:]
        end_index = len(clean_lines)
        for i, line in enumerate(clean_lines):
            if line.strip().startswith(("Questo documento", "The content")):
                end_index = i
                break
        
        # Parse to DF
        data_str = "\n".join(clean_lines[:end_index])
        df = pd.read_csv(BytesIO(data_str.encode('utf-8')))
        
        # Normalize Headers & Types
        df.columns = [c.strip().lower() for c in df.columns]
        european = "ponderazione (%)" in df.columns
        df = df.rename(columns=self.COLUMN_MAPPING)
        
        if "weight" not in df.columns:
            raise ValueError("iShares file has no weight column (not a holdings file?)")
        df["weight"] = self._to_number(df["weight"], european)

        # Scale Weight (approximate logic: if sum > 1.5, divide by 100)
        # Note: Ideally we check the column content, but this heuristic works for iShares
        if df["weight"].sum() > 1.5:
            df["weight"] = df["weight"] / 100.0

        if "market_value" in df.columns:
            df["weight"] = self._precise_weights(
                df["weight"], self._to_number(df["market_value"], european)
            )

        # Convert maturity date ("25/08/2033", or "-" for non-bond rows) into years-to-maturity
        if "maturity_date" in df.columns:
            parsed_dates = pd.to_datetime(df["maturity_date"], format="%d/%m/%Y", errors="coerce")
            df["years_to_maturity"] = (parsed_dates - datetime.now()).dt.days / 365.25

        return df

    @staticmethod
    def _to_number(values: pd.Series, european: bool) -> pd.Series:
        """Parse "1.000,00" (Italian files) or "1,000.00" (English files)."""
        if not pd.api.types.is_numeric_dtype(values):  # text is "object" in pandas 2, "str" in 3
            values = values.astype(str)
            if european:
                values = values.str.replace(".", "", regex=False).str.replace(",", ".", regex=False)
            else:
                values = values.str.replace(",", "", regex=False)
        return pd.to_numeric(values, errors="coerce")

    @classmethod
    def _precise_weights(cls, published: pd.Series, market_value: pd.Series) -> pd.Series:
        """
        Published weights are rounded to two decimals, so in a fund with thousands of
        holdings most rows read 0.00 (about a quarter of Global Aggregate vanishes).
        Market value carries the full precision. If the two disagree by more than
        rounding, keep the published weights.
        """
        total = market_value.sum()
        if not total > 0:
            return published
        derived = market_value / total
        if (derived - published).abs().max() > cls.MAX_WEIGHT_GAP:
            logger.warning("iShares market values disagree with published weights; using published weights")
            return published
        return derived
