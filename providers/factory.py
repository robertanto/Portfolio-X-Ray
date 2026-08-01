from typing import List
from .base import ETFProvider
from .ishares import ISharesProvider
from .amundi import AmundiProvider
from .vanguard import VanguardProvider
from .xtrackers import XtrackersProvider
from .ubs import UBSProvider
from .invesco import InvescoProvider

class ProviderFactory:
    """
    Registry of all available ETF providers.
    """
    # Register your classes here
    _providers: List[ETFProvider] = [
        ISharesProvider(),
        AmundiProvider(),
        VanguardProvider(),
        XtrackersProvider(),
        UBSProvider(),
        InvescoProvider()
    ]

    @classmethod
    def get_provider(cls, url: str) -> ETFProvider:
        """Finds the first provider that claims it can handle the URL."""
        for provider in cls._providers:
            if provider.can_handle(url):
                return provider
        raise ValueError(f"No provider found for URL: {url}")