"""Alpaca clients. PAPER TRADING ONLY.

The trading client is always built with paper=True. There is deliberately no
argument, setting or environment variable that switches it to a live account:
going live would require editing this file, and a test fails if anyone does.
"""

from alpaca.data.historical import StockHistoricalDataClient
from alpaca.trading.client import TradingClient

from backend.config import Settings, get_settings

PAPER_TRADING_URL = "https://paper-api.alpaca.markets"


class MissingKeysError(RuntimeError):
    pass


def _keys(settings: Settings) -> tuple[str, str]:
    if settings.alpaca_key_id is None or settings.alpaca_secret_key is None:
        raise MissingKeysError(
            "Alpaca keys not found. Copy .env.example to .env and add your PAPER keys."
        )
    return settings.alpaca_key_id.get_secret_value(), settings.alpaca_secret_key.get_secret_value()


def trading_client(settings: Settings | None = None) -> TradingClient:
    key, secret = _keys(settings or get_settings())
    client = TradingClient(key, secret, paper=True)
    # Belt and braces: refuse to hand out a client pointed anywhere but paper.
    if str(client._base_url.value) != PAPER_TRADING_URL:
        raise RuntimeError("Trading client is not on the paper endpoint; refusing.")
    return client


def data_client(settings: Settings | None = None) -> StockHistoricalDataClient:
    key, secret = _keys(settings or get_settings())
    return StockHistoricalDataClient(key, secret)
