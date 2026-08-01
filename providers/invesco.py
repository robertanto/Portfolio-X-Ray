import json
import urllib.parse
import pandas as pd
from playwright.sync_api import sync_playwright
from .base import ETFProvider


HOLDINGS_JS = """
async ({cusip}) => {
    const r = await fetch(`https://dng-api.invesco.com/cache/v1/accounts/en_US/shareclasses/${cusip}/holdings/fund?idType=cusip&productType=ETF`);
    const j = await r.json();
    if (!r.ok) return {error: JSON.stringify(j)};
    return {holdings: j.holdings};
}
"""


class InvescoProvider(ETFProvider):
    """
    Provider for Invesco ETF (invesco.com) product pages.

    The real holdings data lives behind a clean JSON API on a separate
    dng-api.invesco.com subdomain, keyed by CUSIP. But invesco.com sits behind
    Fastly bot-management that blocks plain HTTP requests outright (verified:
    identical requests, including this exact API call, get a 406 from a bare
    HTTP client, 200 from inside a real browser) - so we drive a real headless
    Chromium via Playwright just long enough to load the product page (which
    satisfies Fastly) and read the fund's ISIN from its page metadata, then
    run the same fetch() call from inside the page's own JS context. The
    CUSIP is derived from the ISIN: for US securities, ISIN = "US" + 9-char
    CUSIP + 1 check digit.

    Known limitation: this API exposes no per-holding sector or country data -
    only ticker/name/weight, plus coupon/maturity/rating for bonds (better
    bond metadata than any other provider in this codebase).
    """

    PRODUCT_URL = "https://www.invesco.com/us/financial-products/etfs/product-detail?audienceType=Investor&ticker={ticker}"

    def can_handle(self, url: str) -> bool:
        return "invesco.com" in url and "ticker=" in url

    def _extract_ticker(self, url: str) -> str:
        params = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        if "ticker" not in params:
            raise ValueError(f"Could not extract ticker from Invesco URL: {url}")
        return params["ticker"][0].upper()

    def _download_raw(self, url: str) -> bytes:
        ticker = self._extract_ticker(url)
        product_url = self.PRODUCT_URL.format(ticker=ticker)

        with sync_playwright() as p:
            # headless=True is load-bearing: this must never pop up a visible
            # browser window during a fetch.
            browser = p.chromium.launch(headless=True)
            try:
                page = browser.new_page()
                page.goto(product_url, wait_until="domcontentloaded", timeout=30000)
                page.wait_for_timeout(1500)
                isin = page.eval_on_selector('meta[name="isin"]', "el => el.content")
                if not isin:
                    raise RuntimeError(f"Could not find ISIN metadata for Invesco ticker {ticker}")
                cusip = isin[2:11]
                result = page.evaluate(HOLDINGS_JS, {"cusip": cusip})
            finally:
                browser.close()

        if result.get("error"):
            raise RuntimeError(f"Invesco API error for {ticker}: {result['error']}")
        return json.dumps(result["holdings"]).encode("utf-8")

    def _parse_raw(self, raw_data: bytes) -> pd.DataFrame:
        holdings = json.loads(raw_data.decode("utf-8"))

        records = []
        for h in holdings:
            maturity = h.get("maturityDate")
            asset_class = self._asset_class_for(h.get("securityTypeCode"), h.get("coupon"), maturity)

            records.append({
                "ticker": h.get("ticker") or h.get("cusip"),
                "name": h.get("issuerName"),
                "sector": None,
                "country": None,
                "asset_class": asset_class,
                "weight": (h.get("percentageOfTotalNetAssets") or 0) / 100.0,
                "years_to_maturity": self._years_to_maturity(maturity) if asset_class == "Bond" else None,
            })

        return pd.DataFrame(records)

    @staticmethod
    def _asset_class_for(security_type_code, coupon, maturity) -> str:
        if maturity or coupon is not None:
            return "Bond"
        if security_type_code in ("MMT", "CURR"):
            return "Liquidità"
        if security_type_code == "COM":
            return "Equity"
        return "Other"

    @staticmethod
    def _years_to_maturity(maturity_date_str):
        if not maturity_date_str:
            return None
        try:
            maturity_date = pd.to_datetime(maturity_date_str)
        except ValueError:
            return None
        return (maturity_date - pd.Timestamp.now()).days / 365.25
