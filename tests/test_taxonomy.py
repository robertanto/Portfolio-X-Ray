import sys
from pathlib import Path

sys.path.append(str(Path(__file__).parent.parent))

from providers.taxonomy import normalize_sector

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
