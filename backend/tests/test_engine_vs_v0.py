"""Engine v1 must reproduce the hand-verified Phase 1 engine exactly on one symbol."""

import numpy as np
import pandas as pd
import pytest

from backend.backtest.engine import CostModel, run_backtest
from backend.strategies.trend_rider import BuyAndHold, TrendRider
from backend.tests import reference_v0_engine as v0
from backend.tests import reference_v0_strategy as v0s
from backend.tests.helpers import random_walk


@pytest.mark.parametrize("seed", range(6))
@pytest.mark.parametrize("bps,commission", [(0.0, 0.0), (5.0, 0.0), (10.0, 1.0)])
def test_trend_rider_identical_to_v0(seed, bps, commission):
    bars = random_walk(700, seed=seed, vol=0.012)
    old = v0.run_backtest(bars, v0s.TrendRider(), 100_000, v0.CostModel(bps, commission))
    new = run_backtest({"X": bars}, TrendRider(), 100_000, CostModel(bps, commission))

    np.testing.assert_allclose(new.equity["equity"].to_numpy(), old.bars["equity"].to_numpy())
    np.testing.assert_allclose(new.equity["cash"].to_numpy(), old.bars["cash"].to_numpy())
    sig = new.signals["X"]
    np.testing.assert_allclose(sig["ema20"], old.bars["ema20"])
    np.testing.assert_allclose(sig["ema50"], old.bars["ema50"])
    assert (sig["target"].to_numpy() == old.bars["target"].to_numpy()).all()
    assert (sig["shares"].to_numpy() == old.bars["shares"].to_numpy()).all()

    of, nf = old.fills, new.fills
    assert list(nf["side"]) == list(of["side"])
    assert list(nf["qty"]) == list(of["qty"])
    np.testing.assert_allclose(nf["price"], of["price"])
    assert list(pd.DatetimeIndex(nf["date"])) == list(pd.DatetimeIndex(of["date"]))

    oc = old.trades[old.trades["status"] == "closed"]
    nc = new.trades[new.trades["status"] == "closed"]
    np.testing.assert_allclose(nc["pnl"], oc["pnl"])
    assert list(nc["bars_held"]) == list(oc["bars_held"])


def test_buy_and_hold_identical_to_v0():
    bars = random_walk(500, seed=9)
    old = v0.run_backtest(bars, v0s.BuyAndHold(), 100_000, v0.CostModel(5))
    new = run_backtest({"X": bars}, BuyAndHold(), 100_000, CostModel(5))
    np.testing.assert_allclose(new.equity["equity"].to_numpy(), old.bars["equity"].to_numpy())
