import json
import requests
import pandas as pd
from datetime import datetime
from .base import ETFProvider


HOLDINGS_QUERY = """
query FundsHoldingsQuery($portIds: [String!], $securityTypes: [String!], $lastItemKey: String) {
    borHoldings(portIds: $portIds) {
      holdings(limit: 1500, securityTypes: $securityTypes, lastItemKey: $lastItemKey) {
        items {
          issuerName
          securityLongDescription
          gicsSectorDescription
          marketValuePercentage
          sedol1
          ticker
          securityType
          finalMaturity
          bloombergIsoCountry
        }
        totalHoldings
        lastItemKey
      }
    }
  }
"""


class VanguardProvider(ETFProvider):
    """
    Provider for Vanguard ETF (it.vanguard) product pages.

    Vanguard's product page is an Angular app backed by a GraphQL API
    (/gpx/graphql) - there is no static CSV/XLSX link. We replicate the same
    FundsHoldingsQuery the "Dati del portafoglio" section uses, including its
    pagination (results are capped at 1500 holdings per page via lastItemKey).
    Requests need an "X-Consumer-ID: it0" header - a static value baked into
    Vanguard's own frontend bundle, not a per-user credential.

    As of December 2026 the site moved to global.vanguard.com and its firewall refuses
    this client, so downloads fail. Files cached earlier can still be read.
    """
    HEADERS = {
        "User-Agent": "Mozilla/5.0 (compatible; PortfolioBot/1.0)",
        "X-Consumer-ID": "it0",
    }
    API_URL = "https://global.vanguard.com/gpx/graphql"

    def can_handle(self, url: str) -> bool:
        return "vanguard" in url

    def _extract_portid(self, url: str) -> str:
        # e.g. .../etf/azionario/E038/esg-emerging-markets-all-cap-... -> "E038"
        path = url.rstrip("/").split("?")[0].split("/")
        return path[-2].upper()

    def _download_raw(self, url: str) -> bytes:
        port_id = self._extract_portid(url)
        all_items = []
        last_item_key = None

        while True:
            body = {
                "operationName": "FundsHoldingsQuery",
                "query": HOLDINGS_QUERY,
                "variables": {"portIds": [port_id], "lastItemKey": last_item_key}
            }
            r = requests.post(self.API_URL, json=body, headers=self.HEADERS)
            if r.status_code == 403:
                raise RuntimeError("Vanguard's website currently refuses automated downloads (403)")
            r.raise_for_status()
            data = r.json()
            if data.get("errors"):
                raise RuntimeError(f"Vanguard API error for {port_id}: {data['errors']}")

            holdings = data["data"]["borHoldings"][0]["holdings"]
            all_items.extend(holdings["items"])

            last_item_key = holdings.get("lastItemKey")
            if not last_item_key or len(all_items) >= holdings["totalHoldings"]:
                break

        return json.dumps(all_items).encode("utf-8")

    def _parse_raw(self, raw_data: bytes) -> pd.DataFrame:
        items = json.loads(raw_data.decode("utf-8"))

        records = []
        for item in items:
            security_type = item.get("securityType") or ""
            asset_class = self._asset_class_for(security_type)
            maturity = item.get("finalMaturity")

            records.append({
                "ticker": item.get("sedol1") or item.get("ticker"),
                "name": item.get("issuerName") or item.get("securityLongDescription"),
                "sector": item.get("gicsSectorDescription"),
                "country": item.get("bloombergIsoCountry"),
                "asset_class": asset_class,
                "weight": (item.get("marketValuePercentage") or 0) / 100.0,
                "years_to_maturity": self._years_to_maturity(maturity) if asset_class == "Bond" else None
            })

        return pd.DataFrame(records)

    @staticmethod
    def _asset_class_for(security_type: str) -> str:
        if security_type.startswith("EQ."):
            return "Equity"
        if security_type.startswith("FI."):
            return "Bond"
        if security_type == "CRNY":
            return "Liquidità"
        return "Other"

    @staticmethod
    def _years_to_maturity(maturity_date_str):
        if not maturity_date_str:
            return None
        try:
            maturity_date = datetime.strptime(maturity_date_str, "%Y-%m-%d")
        except ValueError:
            return None
        return (maturity_date - datetime.now()).days / 365.25
