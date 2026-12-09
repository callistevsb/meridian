"""Guards for the hard rule: paper trading only."""

from pathlib import Path

import pytest

from backend.config import Settings
from backend.data.alpaca_client import (
    PAPER_TRADING_URL,
    MissingKeysError,
    trading_client,
)

BACKEND = Path(__file__).resolve().parent.parent


def _fake_settings() -> Settings:
    return Settings(_env_file=None, alpaca_key_id="PKFAKE", alpaca_secret_key="fake")


def test_trading_client_uses_paper_endpoint():
    client = trading_client(_fake_settings())
    assert client._base_url.value == PAPER_TRADING_URL


def test_missing_keys_raise_clear_error(monkeypatch):
    monkeypatch.delenv("ALPACA_KEY_ID", raising=False)
    monkeypatch.delenv("ALPACA_SECRET_KEY", raising=False)
    with pytest.raises(MissingKeysError):
        trading_client(Settings(_env_file=None))


# Patterns that would mean a code path to a live account.
FORBIDDEN = [
    "://api.alpaca.markets",  # live trading REST endpoint
    "TRADING_LIVE",  # alpaca-py enum for the live endpoint
    "TRADING_STREAM_LIVE",
    "paper=False",
]


def test_no_live_endpoint_anywhere_in_backend():
    this_file = Path(__file__).resolve()
    offenders = []
    for path in BACKEND.rglob("*.py"):
        if path.resolve() == this_file:
            continue
        text = path.read_text()
        offenders += [f"{path.relative_to(BACKEND)}: {p}" for p in FORBIDDEN if p in text]
    assert offenders == [], f"Live-trading references found: {offenders}"
