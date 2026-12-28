import re
from io import BytesIO
import requests
import pandas as pd
from .base import ETFProvider


class XtrackersProvider(ETFProvider):
    """
    Provider for Xtrackers (DWS, etf.dws.com) product pages.

    There's no need to scrape the product page itself: DWS exposes a static,
    unauthenticated XLSX export of the full constituent list keyed only by
    ISIN (the "LUX"/"ENG" segments are fixed regardless of the fund's actual
    domicile or the site locale used in the product-page URL). The header
    row sits 4 rows down, after a title row and a boilerplate disclaimer
    paragraph. There is no per-holding maturity date in this export - only
    aggregate maturity buckets are shown on the product page itself - so
    bond holdings never get a years_to_maturity value from this provider.
    """
    EXPORT_URL = "https://etf.dws.com/etfdata/export/LUX/ENG/excel/product/constituent/{isin}/"
    HEADER_ROW = 3  # 0-indexed: title row, disclaimer row, blank row, header row

    def can_handle(self, url: str) -> bool:
        return "etf.dws.com" in url

    def _extract_isin(self, url: str) -> str:
        # e.g. .../en-lu/IE000Z9SJA06-s-p-500-ucits-etf-4c/ -> "IE000Z9SJA06"
        segment = url.rstrip("/").split("/")[-1]
        match = re.match(r"^([A-Za-z]{2}[A-Za-z0-9]{10})-", segment)
        if not match:
            raise ValueError(f"Could not extract ISIN from Xtrackers URL: {url}")
        return match.group(1).upper()

    def _download_raw(self, url: str) -> bytes:
        isin = self._extract_isin(url)
        r = requests.get(self.EXPORT_URL.format(isin=isin))
        r.raise_for_status()
        return r.content

    def _parse_raw(self, raw_data: bytes) -> pd.DataFrame:
        df = pd.read_excel(BytesIO(raw_data), engine="openpyxl", skiprows=self.HEADER_ROW)

        asset_class = df["Type of Security"].apply(self._asset_class_for)

        return pd.DataFrame({
            "ticker": df["ISIN"],
            "name": df["Name"],
            "sector": df["Industry Classification"],
            "country": df["Country"],
            "asset_class": asset_class,
            "currency": df.get("Currency", "Unknown"),
            "weight": pd.to_numeric(df["Weighting"], errors="coerce"),
        })

    @staticmethod
    def _asset_class_for(raw_type) -> str:
        key = str(raw_type).strip().lower()
        if key in ("equities", "equity"):
            return "Equity"
        if "bond" in key:
            return "Bond"
        if key == "cash":
            return "Liquidità"
        if key in ("future", "futures"):
            return "Other"
        return "Other"
