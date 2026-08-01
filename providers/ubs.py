import json
import re
from io import BytesIO
import pandas as pd
from playwright.sync_api import sync_playwright
from .base import ETFProvider


CONSTITUENTS_JS = """
async ({isin, sgmtKey, locale}) => {
    const tokRes = await fetch('/app/HA4/api/api/token-service/get-token', {headers: {locale}});
    const token = (await tokRes.json()).token;

    const instRes = await fetch('/app/HA4/api/api/etf-funddetail-services/etfinstidfromisin', {
        method: 'POST',
        headers: {'Content-Type': 'application/json', 'Authorization': 'Bearer ' + token, locale, 'Accept': '*/*'},
        body: JSON.stringify({isin, locale, sgmtKey})
    });
    const instId = (await instRes.json()).instId;
    if (!instId) return {error: 'No instId resolved for this ISIN/market'};

    const query = `query GetConstituentsExcelv2($instId: String!, $sgmtKey: String!, $locale: String!) {
        getConstituentsExcel(instId: $instId, sgmtKey: $sgmtKey, locale: $locale) {
          etfFundHoldingsLargestConstituents {
            row { type position cell { id data position } }
          }
        }
      }`;
    const gqlRes = await fetch('/app/HA4/api/graphql/', {
        method: 'POST',
        headers: {'Content-Type': 'application/json', 'Authorization': 'Bearer ' + token},
        body: JSON.stringify({operationName: 'GetConstituentsExcelv2', query, variables: {instId, sgmtKey, locale}})
    });
    const gqlJson = await gqlRes.json();
    if (gqlJson.errors) return {error: JSON.stringify(gqlJson.errors)};
    return {rows: gqlJson.data.getConstituentsExcel.etfFundHoldingsLargestConstituents.row};
}
"""

SGMT_KEY = "etf.emif"
LOCALE = "it_IT_RETL"


class UBSProvider(ETFProvider):
    """
    Provider for UBS ETF (ubs.com) product pages.

    The real holdings data lives behind an internal GraphQL API (an anonymous
    bearer token -> ISIN-to-instId lookup -> GetConstituentsExcelv2 query), but
    the whole ubs.com domain sits behind Akamai bot-management that blocks
    plain HTTP requests outright (verified: identical requests get a 403 from
    a bare HTTP client, 200 from inside a real browser). We drive a real
    headless Chromium via Playwright just long enough to pass Akamai's check,
    then run the same fetch() calls from inside the page's own JS context -
    no need to click through the domicile/role consent gate, that's a
    separate content-display gate unrelated to the bot check.

    Known limitation: this API exposes no per-holding sector or country data
    for any fund type (checked on both an equity and a bond fund) - only
    ticker/name/weight, plus a maturity date for bonds (no coupon).
    """

    def can_handle(self, url: str) -> bool:
        return "ubs.com" in url and "/etf/" in url

    def _extract_isin(self, url: str) -> str:
        segment = url.rstrip("/").split("/")[-1]
        match = re.match(r"^([A-Za-z]{2}[A-Za-z0-9]{10})-", segment)
        if not match:
            raise ValueError(f"Could not extract ISIN from UBS URL: {url}")
        return match.group(1).upper()

    def _download_raw(self, url: str) -> bytes:
        isin = self._extract_isin(url)
        with sync_playwright() as p:
            # headless=True is load-bearing: this must never pop up a visible
            # browser window during a fetch.
            browser = p.chromium.launch(headless=True)
            try:
                page = browser.new_page()
                page.goto(url, wait_until="domcontentloaded", timeout=30000)
                page.wait_for_timeout(1500)
                result = page.evaluate(CONSTITUENTS_JS, {"isin": isin, "sgmtKey": SGMT_KEY, "locale": LOCALE})
            finally:
                browser.close()

        if result.get("error"):
            raise RuntimeError(f"UBS API error for {isin}: {result['error']}")
        return json.dumps(result["rows"]).encode("utf-8")

    def _parse_raw(self, raw_data: bytes) -> pd.DataFrame:
        rows = json.loads(raw_data.decode("utf-8"))
        data_rows = [r for r in rows if r.get("type") == "data"]

        records = []
        for row in data_rows:
            cells = {c["id"]: c["data"] for c in row["cell"]}
            maturity = cells.get("MaturityDate")
            asset_class = "Bond" if "MaturityDate" in cells else "Equity"

            records.append({
                "ticker": cells.get("P_ISIN"),
                "name": cells.get("Security"),
                "sector": None,
                "country": None,
                "asset_class": asset_class,
                "weight": self._parse_italian_number(cells.get("Weight")) / 100.0,
                "years_to_maturity": self._years_to_maturity(maturity) if maturity else None,
            })

        return pd.DataFrame(records)

    @staticmethod
    def _parse_italian_number(value):
        if value is None:
            return 0.0
        return float(str(value).replace(".", "").replace(",", "."))

    @staticmethod
    def _years_to_maturity(maturity_date_str):
        if not maturity_date_str:
            return None
        try:
            maturity_date = pd.to_datetime(maturity_date_str, format="%d.%m.%Y")
        except ValueError:
            return None
        return (maturity_date - pd.Timestamp.now()).days / 365.25
