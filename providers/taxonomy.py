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
    "local government": "Government-Related",
    "local government guarantee": "Government-Related",
    "local government no guarantee": "Government-Related",
    "agency fixed rate": "Government-Related",
    "owned no guarantee": "Government-Related",

    # --- Securitized ---
    "mortgage collateralized": "Securitized",
    "non-agency cmbs": "Securitized",
    "cmbs (titolo obbligazionario per il quale la garanzia di pagamento è rappresentata da un portafoglio di mutui)": "Securitized",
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
    "sanità": "Corporate",
    "immobili": "Corporate",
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
    # --- Xtrackers (English, Bloomberg-style industry classification) ---
    "basic materials": "Corporate",
    "communications": "Corporate",
    "consumer, cyclical": "Corporate",
    "consumer, non-cyclical": "Corporate",
    "financial": "Corporate",
    "industrial": "Corporate",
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
        # "Other" is a real type we don't bucket; "Unknown" is the provider not saying
        if key in ("", "-", "nan", "unknown"):
            return "Unknown"
        return BOND_TYPE_BUCKETS.get(key, "Other")

    if any(hint in asset_class_lower for hint in _EQUITY_ASSET_CLASS_HINTS):
        return EQUITY_SECTOR_TRANSLATION.get(key, raw_sector)

    return raw_sector


# --- Asset class ---
# "azionario" must stay an exact-match key here too: it's a substring of
# "obbligazionario", the same trap that caused the equity-allocation bug elsewhere.
ASSET_CLASS_TRANSLATION = {
    "azionario": "Equity",
    "equity": "Equity",
    "obbligazionario": "Bond",
    "bond": "Bond",
    "liquidità e/o derivati": "Liquidità",
    "liquidità": "Liquidità",
    "liquidita": "Liquidità",
    "contanti": "Liquidità",
    "cash": "Liquidità",
    "money market": "Liquidità",
    "cash collateral and margins": "Liquidità",
    "futures": "Other",
    "commodity": "Commodity",
    "crypto": "Crypto",
    "unknown": "Unknown",
}


def normalize_asset_class(raw_asset_class) -> str:
    """
    Translate provider-raw asset class labels (Italian iShares CSV values, English
    labels from Amundi/Vanguard provider mappings) into one shared vocabulary, so
    the same real category doesn't show up twice (e.g. "Bond" and "Obbligazionario"
    as separate pie slices) once holdings from multiple providers are combined.
    """
    if raw_asset_class is None:
        return raw_asset_class
    key = str(raw_asset_class).strip().lower()
    return ASSET_CLASS_TRANSLATION.get(key, raw_asset_class)


# --- Country ---
# iShares: Italian names. Amundi: English names. Vanguard: Bloomberg ISO-3166-1 alpha-2
# codes. Canonical form is English, matching Amundi's (already the cleanest source).
COUNTRY_TRANSLATION = {
    "stati uniti": "United States", "germania": "Germany", "francia": "France",
    "regno unito": "United Kingdom", "giappone": "Japan", "sovranazionale": "Supranational",
    "paesi bassi": "Netherlands", "italia": "Italy", "spagna": "Spain",
    "svizzera": "Switzerland", "cina": "China", "svezia": "Sweden", "belgio": "Belgium",
    "austria": "Austria", "corea": "South Korea", "finlandia": "Finland",
    "norvegia": "Norway", "indonesia": "Indonesia", "danimarca": "Denmark",
    "irlanda": "Ireland", "arabia saudita": "Saudi Arabia", "messico": "Mexico",
    "emirati arabi uniti": "United Arab Emirates", "cile": "Chile",
    "hong kong": "Hong Kong", "polonia": "Poland", "romania": "Romania",
    "lussemburgo": "Luxembourg", "ungheria": "Hungary", "singapore": "Singapore",
    "malesia": "Malaysia", "portogallo": "Portugal", "nuova zelanda": "New Zealand",
    "repubblica ceca": "Czech Republic", "tailandia": "Thailand", "israele": "Israel",
    "filippine": "Philippines", "peru": "Peru", "india": "India", "brasile": "Brazil",
    "grecia": "Greece", "qatar": "Qatar", "slovacchia": "Slovakia", "bermuda": "Bermuda",
    "panama": "Panama", "kuwait": "Kuwait", "sud africa": "South Africa",
    "kazakhstan": "Kazakhstan", "bulgaria": "Bulgaria", "taiwan": "Taiwan",
    "lituania": "Lithuania", "slovenia": "Slovenia", "croazia": "Croatia", "oman": "Oman",
    "lettonia": "Latvia", "uruguay": "Uruguay", "cipro": "Cyprus", "estonia": "Estonia",
    "paraguay": "Paraguay", "marocco": "Morocco", "colombia": "Colombia",
    "macao": "Macau", "andorra": "Andorra", "unione europea": "Supranational",
    "ecuador": "Ecuador", "azerbaijan": "Azerbaijan", "bahrein": "Bahrain",
    "gabon": "Gabon", "mauritius": "Mauritius", "giordania": "Jordan",
    "guernsey": "Guernsey", "jersey": "Jersey", "turchia": "Turkey", "egitto": "Egypt",
    "islanda": "Iceland",
    "trinidad e tobago": "Trinidad and Tobago", "unknown": "Unknown", "-": "Unknown",
}

ISO2_COUNTRY_MAP = {
    "us": "United States", "cn": "China", "tw": "Taiwan", "in": "India", "hk": "Hong Kong",
    "fr": "France", "nl": "Netherlands", "tr": "Turkey", "de": "Germany", "br": "Brazil",
    "sa": "Saudi Arabia", "th": "Thailand", "gb": "United Kingdom", "my": "Malaysia",
    "es": "Spain", "za": "South Africa", "id": "Indonesia", "lu": "Luxembourg",
    "mx": "Mexico", "ie": "Ireland", "ae": "United Arab Emirates", "it": "Italy",
    "se": "Sweden", "gr": "Greece", "ph": "Philippines", "kw": "Kuwait", "cl": "Chile",
    "jp": "Japan", "au": "Australia", "be": "Belgium", "dk": "Denmark", "qa": "Qatar",
    "is": "Iceland", "at": "Austria", "fi": "Finland", "ca": "Canada", "no": "Norway",
    "ro": "Romania", "hu": "Hungary", "eg": "Egypt", "co": "Colombia", "pt": "Portugal",
    "cz": "Czech Republic", "sg": "Singapore", "pl": "Poland", "je": "Jersey",
    "li": "Liechtenstein", "nz": "New Zealand", "pk": "Pakistan", "bm": "Bermuda",
    "xe": "Supranational", "ch": "Switzerland", "kr": "South Korea", "vn": "Vietnam",
    "ru": "Russia", "ar": "Argentina", "ma": "Morocco",
    "gg": "Guernsey", "mo": "Macau", "kz": "Kazakhstan", "hr": "Croatia", "si": "Slovenia",
    "sk": "Slovakia", "lt": "Lithuania", "lv": "Latvia", "ee": "Estonia", "cy": "Cyprus",
    "bg": "Bulgaria", "uy": "Uruguay", "pe": "Peru", "pa": "Panama", "om": "Oman",
    "bh": "Bahrain", "jo": "Jordan", "ec": "Ecuador", "az": "Azerbaijan",
}


def normalize_country(raw_country) -> str:
    """Translate provider-raw country labels (Italian names, English names, Bloomberg
    ISO-2 codes) into one canonical English name so the same country doesn't show up
    as multiple entries (e.g. "Stati Uniti" and "United States")."""
    if raw_country is None:
        return raw_country

    key = str(raw_country).strip().lower()

    if len(key) == 2 and key.isalpha() and key in ISO2_COUNTRY_MAP:
        return ISO2_COUNTRY_MAP[key]

    return COUNTRY_TRANSLATION.get(key, raw_country)


# --- Currency ---
# Offshore renminbi and pence quotes are the same exposure as the main currency.
CURRENCY_ALIASES = {"CNH": "CNY", "GBX": "GBP"}


def normalize_currency(raw_currency) -> str:
    """Three-letter currency code, or "Unknown" for blanks and placeholders."""
    code = str(raw_currency).strip().upper()
    if len(code) != 3 or not code.isalpha() or code == "NAN":
        return "Unknown"
    return CURRENCY_ALIASES.get(code, code)
