import sys
from pathlib import Path

import pytest

sys.path.append(str(Path(__file__).parent.parent))

from providers.taxonomy import normalize_sector, normalize_asset_class, normalize_country, normalize_currency

def test_equity_sector_translated_from_italian():
    assert normalize_sector("Finanziari", "Equity") == "Financials"
    assert normalize_sector("Salute", "Azionario") == "Health Care"
    assert normalize_sector("IT", "Equity") == "Information Technology"

def test_equity_sector_case_insensitive():
    assert normalize_sector("finanziari", "equity") == "Financials"

def test_equity_sector_already_english_passes_through():
    # Amundi already supplies canonical English labels
    assert normalize_sector("Financials", "Equity") == "Financials"

def test_equity_sector_unrecognized_passes_through_unchanged():
    assert normalize_sector("Some New Sector", "Equity") == "Some New Sector"

def test_bond_sector_bucketed_government():
    assert normalize_sector("Buoni Del Tesoro", "Bond") == "Government"
    assert normalize_sector("Sovrani", "Obbligazionario") == "Government"
    assert normalize_sector("Government", "Bond") == "Government"

def test_bond_sector_bucketed_corporate_mixed_languages():
    # iShares mixes Italian and English corporate bond industry categories
    assert normalize_sector("Attività bancarie", "Bond") == "Corporate"
    assert normalize_sector("Consumer Non-Cyclical", "Bond") == "Corporate"
    # Amundi's clean GICS-style corporate bond sectors bucket the same way
    assert normalize_sector("Financials", "Bond") == "Corporate"
    assert normalize_sector("Technology", "Bond") == "Corporate"

def test_bond_sector_bucketed_government_related_and_securitized():
    assert normalize_sector("Supranational", "Bond") == "Government-Related"
    assert normalize_sector("Local Authority", "Bond") == "Government-Related"
    assert normalize_sector("Mortgage Collateralized", "Bond") == "Securitized"

def test_bond_sector_unrecognized_becomes_other():
    assert normalize_sector("Some Future Bond Category", "Bond") == "Other"

def test_non_equity_non_bond_asset_class_passes_through():
    assert normalize_sector("Anything", "Crypto") == "Anything"
    assert normalize_sector("Anything", "Commodity") == "Anything"

def test_none_sector_passes_through():
    assert normalize_sector(None, "Equity") is None

def test_asset_class_italian_and_english_merge():
    # Regression: iShares (Italian) and Amundi/Vanguard (English) must land on the
    # same label, or the same real category shows up twice in the Overview pie chart.
    assert normalize_asset_class("Azionario") == "Equity"
    assert normalize_asset_class("Equity") == "Equity"
    assert normalize_asset_class("Obbligazionario") == "Bond"
    assert normalize_asset_class("Bond") == "Bond"

def test_asset_class_azionario_is_exact_match_not_substring():
    # "Obbligazionario" contains "azionario" as a literal substring - must not match Equity.
    assert normalize_asset_class("Obbligazionario") != "Equity"

def test_asset_class_cash_variants_unified():
    assert normalize_asset_class("Liquidità e/o derivati") == "Liquidità"
    assert normalize_asset_class("Contanti") == "Liquidità"
    assert normalize_asset_class("Money Market") == "Liquidità"
    assert normalize_asset_class("Cash Collateral and Margins") == "Liquidità"

def test_asset_class_unrecognized_passes_through():
    assert normalize_asset_class("Some New Class") == "Some New Class"

def test_asset_class_none_passes_through():
    assert normalize_asset_class(None) is None

def test_country_italian_translated_to_english():
    assert normalize_country("Stati Uniti") == "United States"
    assert normalize_country("Germania") == "Germany"
    assert normalize_country("Regno unito") == "United Kingdom"

def test_country_english_passes_through():
    assert normalize_country("United States") == "United States"
    assert normalize_country("Germany") == "Germany"

def test_country_iso2_code_translated():
    assert normalize_country("US") == "United States"
    assert normalize_country("cn") == "China"
    assert normalize_country("TW") == "Taiwan"

def test_country_iso2_and_italian_merge_to_same_label():
    assert normalize_country("US") == normalize_country("Stati Uniti") == normalize_country("United States")

def test_country_placeholder_and_unknown():
    assert normalize_country("-") == "Unknown"
    assert normalize_country("Unknown") == "Unknown"

def test_country_unrecognized_passes_through():
    assert normalize_country("Neverland") == "Neverland"

def test_country_none_passes_through():
    assert normalize_country(None) is None

def test_newer_ishares_bond_labels_are_bucketed():
    """Labels seen in iShares' December 2026 Global Aggregate file"""
    assert normalize_sector("Local Government", "Bond") == "Government-Related"
    assert normalize_sector("Local Government Guarantee", "Bond") == "Government-Related"
    assert normalize_sector("Local Government No Guarantee", "Bond") == "Government-Related"
    assert normalize_sector("Sanità", "Bond") == "Corporate"
    assert normalize_sector("Immobili", "Bond") == "Corporate"
    # Same label, different meaning for equities
    assert normalize_sector("Immobili", "Equity") == "Real Estate"

@pytest.mark.parametrize("raw, expected", [
    ("USD", "USD"), (" eur ", "EUR"), ("CNH", "CNY"), ("GBp", "GBP"), ("GBX", "GBP"),
    ("-", "Unknown"), ("", "Unknown"), (None, "Unknown"), (float("nan"), "Unknown"),
])
def test_normalize_currency(raw, expected):
    assert normalize_currency(raw) == expected

@pytest.mark.parametrize("raw", ["unknown", "Unknown", "-", ""])
def test_missing_bond_type_is_unknown_not_other(raw):
    """Xtrackers leaves the industry of most bonds as "unknown". """
    assert normalize_sector(raw, "Bond") == "Unknown"
