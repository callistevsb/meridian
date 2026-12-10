"""Incremental indicators vs plain recompute-from-scratch definitions."""

import numpy as np
import pandas as pd
import pytest

from backend.strategies.indicators import EMA, RSI, SMA

PRICES = 100 * np.cumprod(1 + np.random.default_rng(3).normal(0, 0.02, 300))


def test_ema_matches_pandas_and_recursion():
    e = EMA(20)
    got = [e.update(x) for x in PRICES]
    expected = pd.Series(PRICES).ewm(span=20, adjust=False).mean()
    assert np.allclose(got, expected)
    assert e.count == len(PRICES)


def test_sma_none_until_full_then_rolling_mean():
    s = SMA(200)
    got = [s.update(x) for x in PRICES]
    assert all(v is None for v in got[:199])
    expected = pd.Series(PRICES).rolling(200).mean()
    assert np.allclose(got[199:], expected[199:])


def rsi_reference(closes, n):
    """Wilder's RSI written out directly from its definition."""
    ch = np.diff(closes)
    gains, losses = np.maximum(ch, 0), np.maximum(-ch, 0)
    out = [None] * len(closes)
    ag, al = gains[:n].mean(), losses[:n].mean()
    for i in range(n, len(closes)):
        if i > n:
            ag = (ag * (n - 1) + gains[i - 1]) / n
            al = (al * (n - 1) + losses[i - 1]) / n
        out[i] = 100.0 if al == 0 else 100 - 100 / (1 + ag / al)
    return out


@pytest.mark.parametrize("n", [2, 14])
def test_rsi_matches_wilder_definition(n):
    r = RSI(n)
    got = [r.update(x) for x in PRICES]
    ref = rsi_reference(PRICES, n)
    assert got[:n] == [None] * n
    assert np.allclose(got[n:], ref[n:])


def test_rsi2_hand_example():
    # closes 10, 11, 10.5: changes +1, -0.5 -> avg gain 0.5, avg loss 0.25 -> RS 2 -> RSI 66.67
    r = RSI(2)
    vals = [r.update(x) for x in [10, 11, 10.5]]
    assert vals[:2] == [None, None]
    assert vals[2] == pytest.approx(100 - 100 / 3)
    # next close 10.0: change -0.5 -> ag = (0.5*1 + 0)/2 = 0.25, al = (0.25 + 0.5)/2 = 0.375
    assert r.update(10.0) == pytest.approx(100 - 100 / (1 + 0.25 / 0.375))


def test_rsi_flat_prices():
    r = RSI(2)
    vals = [r.update(10.0) for _ in range(5)]
    assert vals[-1] == 50.0
