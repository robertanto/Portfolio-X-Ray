"""Takes the place of providers/factory.py in the demo, so it can't reach any fund provider's site."""
from io import BytesIO

import pandas as pd

from .base import ETFProvider


class InventedProvider(ETFProvider):
    def can_handle(self, url: str) -> bool:
        return "demo.invalid" in url

    def _download_raw(self, url: str) -> bytes:
        raise ValueError("the demo only has its own invented funds")

    def _download_market(self, url: str):
        raise ValueError("the demo only has its own invented funds")

    def _parse_raw(self, raw_data: bytes) -> pd.DataFrame:
        return pd.read_csv(BytesIO(raw_data))


class ProviderFactory:
    @staticmethod
    def get_provider(url: str) -> ETFProvider:
        provider = InventedProvider()
        if provider.can_handle(url):
            return provider
        raise ValueError(f"No provider found for URL: {url}")
