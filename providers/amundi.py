import re
import requests
import pandas as pd
from .base import ETFProvider


class AmundiProvider(ETFProvider):
    """
    Provider for Amundi ETF (amundietf.*) product pages.

    Amundi's product page builds the "Scarica la composizione degli attivi
    del fondo" Excel export entirely client-side (via ExcelJS), from data
    fetched through their internal ProductAPI. There is no static CSV/XLSX
    link on the page - we replicate the same JSON API call the widget makes.
    """
    HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; PortfolioBot/1.0)"}
    API_URL = "https://www.amundietf.it/mapi/ProductAPI/getProductsData"
    COMPOSITION_FIELDS = [
        "date", "type", "bbg", "isin", "name", "weight",
        "quantity", "currency", "sector", "country", "countryOfRisk"
    ]

    # Amundi's "type" field replaces the "Asset Class" column iShares provides directly.
    TYPE_TO_ASSET_CLASS = {
        "EQUITY_ORDINARY": "Equity",
        "EQUITY": "Equity",
        "DEPOSITORY_RECEIPT": "Equity",
        "RIGHT": "Equity",
        "GOVERNMENT": "Bond",
        "CORPORATE": "Bond",
        "SUPRANATIONAL": "Bond",
        "SECURITIZED": "Bond",
        "CASH": "Liquidità",
    }

    def can_handle(self, url: str) -> bool:
        return "amundietf" in url

    def _extract_isin(self, url: str) -> str:
        path = url.rstrip("/").split("?")[0].split("/")
        return path[-1].upper()

    def _download_raw(self, url: str) -> bytes:
        isin = self._extract_isin(url)
        payload = {
            "productIds": [isin],
            "composition": {"compositionFields": self.COMPOSITION_FIELDS},
            "metrics": [],
            "historics": []
        }
        r = requests.post(self.API_URL, json=payload, headers=self.HEADERS)
        r.raise_for_status()
        return r.content

    def _parse_raw(self, raw_data: bytes) -> pd.DataFrame:
        import json
        data = json.loads(raw_data.decode("utf-8"))
        products = data.get("products", [])
        if not products:
            raise RuntimeError("No product data returned by Amundi API")

        composition = products[0].get("composition") or {}
        rows = composition.get("compositionData", [])

        records = []
        for row in rows:
            c = row.get("compositionCharacteristics", {})
            asset_type = c.get("type")
            records.append({
                "ticker": c.get("isin"),
                "name": c.get("name"),
                "sector": c.get("sector"),
                "country": c.get("countryOfRisk"),
                "asset_class": self.TYPE_TO_ASSET_CLASS.get(asset_type, asset_type),
                "weight": row.get("weight", c.get("weight"))
            })

        return pd.DataFrame(records)
