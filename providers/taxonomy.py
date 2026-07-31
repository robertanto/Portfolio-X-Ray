"""
Cross-provider normalization for the "sector" field.

Different providers (and different asset classes within the same provider) use
"sector" to mean different things:
  - Equity holdings: a GICS-11-style sector (iShares: Italian labels, Amundi: English).
  - Bond holdings: iShares mixes Italian sovereign-bond categories ("Buoni Del Tesoro")
    with English Bloomberg-style corporate industry classifications ("Basic Industry")
    in the SAME column. Amundi is comparatively clean (English GICS-style for
    corporate bonds, "Government" for sovereigns) but uses different granularity.

Rather than attempt a precise 1:1 mapping between dozens of overlapping bond
categories, bond sectors are normalized into a small set of coarse buckets that
are reliable to merge across providers. Equity sectors are translated into a
canonical English GICS-11 label so they merge cleanly too.
"""

EQUITY_SECTOR_TRANSLATION = {
    # iShares (Italian) -> canonical English GICS-11, matching Amundi's own labels
    "comunicazione": "Communication Services",
    "consumi discrezionali": "Consumer Discretionary",
    "energia": "Energy",
    "finanziari": "Financials",
    "generi di largo consumo": "Consumer Staples",
    "it": "Information Technology",
    "immobili": "Real Estate",
    "imprese di servizi di pubblica utilità": "Utilities",
    "industriali": "Industrials",
    "liquidità e/o derivati": "Cash",
    "materiali": "Materials",
    "salute": "Health Care",
}

BOND_TYPE_BUCKETS = {
    # --- Government ---
    "buoni del tesoro": "Government",
    "sovrani": "Government",
    "government": "Government",
    "government guaranteed": "Government",
    "government sponsored": "Government",

    # --- Government-Related (supranational / agency / local authority) ---
    "supranational": "Government-Related",
    "local authority": "Government-Related",
    "agency fixed rate": "Government-Related",
    "owned no guarantee": "Government-Related",

    # --- Securitized ---
    "mortgage collateralized": "Securitized",
    "non-agency cmbs": "Securitized",
    "hybrid collateralized": "Securitized",
    "public sector collateralized": "Securitized",
    "covered other": "Securitized",
    "certificato immobiliare": "Securitized",

    # --- Corporate (industry-classified, IT/EN from iShares, EN GICS-style from Amundi) ---
    "attività bancarie": "Corporate",
    "consumer non-cyclical": "Corporate",
    "elettrico": "Corporate",
    "beni di consumo ciclici": "Corporate",
    "assicurazioni": "Corporate",
    "tecnologia": "Corporate",
    "comunicazioni": "Corporate",
    "beni indiretti": "Corporate",
    "trasporto": "Corporate",
    "basic industry": "Corporate",
    "financial other": "Corporate",
    "gas naturale": "Corporate",
    "brokerage/asset managers/exchanges": "Corporate",
    "società finanziarie": "Corporate",
    "industrial other": "Corporate",
    "utility other": "Corporate",
    "stranded cost utility": "Corporate",
    "whole business": "Corporate",
    "communications": "Corporate",
    "consumer discretionary": "Corporate",
    "consumer staples": "Corporate",
    "financials": "Corporate",
    "health care": "Corporate",
    "industrials": "Corporate",
    "materials": "Corporate",
    "technology": "Corporate",
    "utilities": "Corporate",
    # "Energia"/"Energy" is corporate-bond energy-sector debt here, distinct from the
    # equity Energy sector - same raw label, different meaning, resolved via asset_class.
    "energia": "Corporate",
    "energy": "Corporate",
}

_BOND_ASSET_CLASS_HINTS = ("bond", "obbligazionario")
_EQUITY_ASSET_CLASS_HINTS = ("equity", "azionario")


def normalize_sector(raw_sector, asset_class) -> str:
    """Translate/bucket a raw sector string based on what asset class it belongs to."""
    if raw_sector is None:
        return raw_sector

    key = str(raw_sector).strip().lower()
    asset_class_lower = str(asset_class).lower()

    if any(hint in asset_class_lower for hint in _BOND_ASSET_CLASS_HINTS):
        return BOND_TYPE_BUCKETS.get(key, "Other")

    if any(hint in asset_class_lower for hint in _EQUITY_ASSET_CLASS_HINTS):
        return EQUITY_SECTOR_TRANSLATION.get(key, raw_sector)

    return raw_sector
