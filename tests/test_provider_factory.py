import pytest
import sys
from pathlib import Path

# Ensure we can import from parent directory
sys.path.append(str(Path(__file__).parent.parent))

from providers.factory import ProviderFactory
from providers.ishares import ISharesProvider
from providers.amundi import AmundiProvider
from providers.vanguard import VanguardProvider
from providers.xtrackers import XtrackersProvider
from providers.ubs import UBSProvider
from providers.invesco import InvescoProvider

def test_get_provider_ishares():
    url = "https://www.ishares.com/it/products/123"
    provider = ProviderFactory.get_provider(url)
    assert isinstance(provider, ISharesProvider)

def test_get_provider_blackrock():
    url = "https://www.blackrock.com/us/products/456"
    provider = ProviderFactory.get_provider(url)
    assert isinstance(provider, ISharesProvider)

def test_get_provider_amundi():
    url = "https://www.amundietf.it/it/privati/products/equity/foo/lu1681043599"
    provider = ProviderFactory.get_provider(url)
    assert isinstance(provider, AmundiProvider)

def test_get_provider_vanguard():
    url = "https://www.it.vanguard/investitori-privati/prodotti/etf/azionario/E038/foo"
    provider = ProviderFactory.get_provider(url)
    assert isinstance(provider, VanguardProvider)

def test_get_provider_xtrackers():
    url = "https://etf.dws.com/en-lu/IE000Z9SJA06-s-p-500-ucits-etf-4c/"
    provider = ProviderFactory.get_provider(url)
    assert isinstance(provider, XtrackersProvider)

def test_get_provider_ubs():
    url = "https://www.ubs.com/it/it/assetmanagement/funds/etf/ie00bd34dk07-ubs-core-s-p-500-ucits-etf-pd001.html"
    provider = ProviderFactory.get_provider(url)
    assert isinstance(provider, UBSProvider)

def test_get_provider_invesco():
    url = "https://www.invesco.com/us/financial-products/etfs/product-detail?audienceType=Investor&ticker=RSP"
    provider = ProviderFactory.get_provider(url)
    assert isinstance(provider, InvescoProvider)

def test_get_provider_unknown():
    url = "https://www.google.com"
    with pytest.raises(ValueError, match="No provider found"):
        ProviderFactory.get_provider(url)
