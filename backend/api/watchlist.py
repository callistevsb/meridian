"""Symbols shown on the dashboard."""

from backend.data.bars import WATCHLIST as STOCKS

CRYPTO = ["BTC/USD", "ETH/USD"]
WATCHLIST = STOCKS + CRYPTO

# The free data plan has no index values, so the top-bar chips use index ETFs.
INDEX_PROXIES = [("S&P 500", "SPY"), ("Nasdaq 100", "QQQ"), ("Russell 2000", "IWM")]

NAMES = {
    "NVDA": "NVIDIA Corp",
    "AAPL": "Apple Inc",
    "MSFT": "Microsoft",
    "TSLA": "Tesla",
    "AMZN": "Amazon",
    "META": "Meta Platforms",
    "ASML": "ASML Holding",
    "SPY": "S&P 500 ETF",
    "QQQ": "Nasdaq 100 ETF",
    "IWM": "Russell 2000 ETF",
    "BTC/USD": "Bitcoin",
    "ETH/USD": "Ether",
}


def is_crypto(symbol: str) -> bool:
    return "/" in symbol


def stream_symbols() -> tuple[list[str], list[str]]:
    """(stock symbols, crypto symbols) to subscribe to for live prices."""
    stocks = list(dict.fromkeys(STOCKS + [s for _, s in INDEX_PROXIES]))
    return stocks, list(CRYPTO)
