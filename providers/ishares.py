import requests
import urllib.parse
import pandas as pd
from datetime import datetime
from io import BytesIO
from bs4 import BeautifulSoup
from .base import ETFProvider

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
        # Maturity date only appears on bond-fund CSVs.
        "scadenza": "maturity_date",
        "maturity": "maturity_date",
    }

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
        df = df.rename(columns=self.COLUMN_MAPPING)
        
        # European number formatting fix: "1.000,00" -> 1000.00
        if "weight" in df.columns and df["weight"].dtype == object:
            df["weight"] = (
                df["weight"].astype(str)
                .str.replace(".", "", regex=False)
                .str.replace(",", ".", regex=False)
            )

        # Scale Weight (approximate logic: if sum > 1.5, divide by 100)
        # Note: Ideally we check the column content, but this heuristic works for iShares
        temp_sum = pd.to_numeric(df["weight"], errors='coerce').sum()
        if temp_sum > 1.5:
            df["weight"] = pd.to_numeric(df["weight"], errors='coerce') / 100.0

        # Convert maturity date ("25/08/2033", or "-" for non-bond rows) into years-to-maturity
        if "maturity_date" in df.columns:
            parsed_dates = pd.to_datetime(df["maturity_date"], format="%d/%m/%Y", errors="coerce")
            df["years_to_maturity"] = (parsed_dates - datetime.now()).dt.days / 365.25

        return df