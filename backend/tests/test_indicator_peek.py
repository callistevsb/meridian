"""peek(x) must equal what update(x) would return and must never change state."""

import random

from backend.strategies.indicators import RSI, SMA


def _state(ind):
    return {k: (list(v) if isinstance(v, list | tuple) or hasattr(v, "maxlen") else v)
            for k, v in vars(ind).items()}  # fmt: skip


def test_peek_matches_update_and_leaves_state_unchanged():
    rng = random.Random(7)
    closes = [100 + rng.gauss(0, 2) for _ in range(300)]
    for make in (lambda: SMA(200), lambda: SMA(3), lambda: RSI(2), lambda: RSI(14)):
        a, b = make(), make()
        for x in closes:
            probe = x + rng.gauss(0, 1)
            before = _state(a)
            peeked = a.peek(probe)
            assert _state(a) == before  # nothing stored
            assert peeked == b.peek(probe)
            twin = make()
            for y in closes[: closes.index(x)]:
                twin.update(y)
            assert twin.update(probe) == peeked  # same as really updating
            a.update(x)
            b.update(x)


def test_peek_none_until_enough_history():
    sma, rsi = SMA(3), RSI(2)
    assert sma.peek(1.0) is None and rsi.peek(1.0) is None
    sma.update(1.0)
    assert sma.peek(2.0) is None
    sma.update(2.0)
    assert sma.peek(3.0) == 2.0
    rsi.update(10.0)
    assert rsi.peek(11.0) is None  # one change, needs two
    rsi.update(11.0)
    assert rsi.peek(10.0) == 50.0  # avg gain 0.5, avg loss 0.5
