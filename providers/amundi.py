import re
import requests
import pandas as pd
from datetime import datetime, timezone
from .base import ETFProvider

_MONTH_ABBR = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}

# Amundi's composition API has no structured maturity field, but bond names embed
# the maturity date as text, e.g. "FRANCE OAT 0.75% 25May28" or "DBR 2.6 05/15/41".
_MATURITY_PATTERNS = [
    re.compile(r"(?P<day>\d{1,2})(?P<mon>[A-Za-z]{3})(?P<year>\d{2})\b"),
    re.compile(r"(?P<mon>\d{1,2})/(?P<day>\d{1,2})/(?P<year>\d{2})\b"),
]


def _extract_maturity_years(name):
    if not name:
        return None
    for pattern in _MATURITY_PATTERNS:
        match = pattern.search(name)
        if not match:
            continue
        groups = match.groupdict()
        month = _MONTH_ABBR.get(groups["mon"].lower()) if not groups["mon"].isdigit() else int(groups["mon"])
        if not month:
            continue
        try:
            maturity_date = datetime(2000 + int(groups["year"]), month, int(groups["day"]))
        except ValueError:
            continue
        return (maturity_date - datetime.now()).days / 365.25
    return None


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

    def _download_market(self, url: str) -> dict:
        r = requests.post(self.API_URL, headers=self.HEADERS, timeout=60, json={
            "productIds": [self._extract_isin(url)],
            "characteristics": ["TER", "CURRENCY", "DISTRIBUTION_POLICY"],
            "historics": [{"indicator": "officialNav", "startDate": "2000-01-01", "endDate": f"{datetime.now():%Y-%m-%d}"}],
        })
        r.raise_for_status()
        return self._parse_market(r.json())

    @staticmethod
    def _parse_market(answer: dict) -> dict:
        products = answer.get("products") or []
        if not products:
            raise RuntimeError("No product data returned by Amundi API")
        facts = products[0].get("characteristics") or {}
        history = (products[0].get("historics") or [{}])[0].get("historicalData") or []
        return {
            "currency": facts.get("CURRENCY") or "",
            "ter": None if facts.get("TER") is None else round(facts["TER"] / 100, 8),
            "distributing": str(facts.get("DISTRIBUTION_POLICY") or "").lower().startswith("distrib"),
            "prices": [[f"{datetime.fromtimestamp(p['date'] / 1000, timezone.utc):%Y-%m-%d}", p["data"]] for p in history],
        }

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
            name = c.get("name")
            asset_class = self.TYPE_TO_ASSET_CLASS.get(asset_type, asset_type)
            records.append({
                "ticker": c.get("isin"),
                "name": name,
                "sector": c.get("sector"),
                "country": c.get("countryOfRisk"),
                "asset_class": asset_class,
                "currency": c.get("currency"),
                "weight": row.get("weight", c.get("weight")),
                # Only bond names reliably embed a maturity date; avoid false-positive
                # matches on equity/company names that happen to contain digits.
                "years_to_maturity": _extract_maturity_years(name) if asset_class == "Bond" else None
            })

        return pd.DataFrame(records)
