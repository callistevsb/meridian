"""Incremental indicators: feed one value at a time with update(), read .value.

Each update is O(1), so a strategy over N bars costs O(N), which is what makes
5-minute data practical. Every definition is written so it can be rebuilt in a
spreadsheet row by row; tests check each one against a straightforward
recompute-from-scratch version.
"""

from collections import deque


class EMA:
    """alpha = 2/(n+1); EMA[0] = x[0]; EMA[t] = alpha*x[t] + (1-alpha)*EMA[t-1]."""

    def __init__(self, n: int):
        self.n = n
        self.alpha = 2 / (n + 1)
        self.value: float | None = None
        self.count = 0

    def update(self, x: float) -> float:
        self.value = x if self.value is None else self.alpha * x + (1 - self.alpha) * self.value
        self.count += 1
        return self.value


class SMA:
    """Simple average of the last n values; None until n values have been seen."""

    def __init__(self, n: int):
        self.n = n
        self.window: deque[float] = deque(maxlen=n)
        self.total = 0.0
        self.value: float | None = None

    def update(self, x: float) -> float | None:
        if len(self.window) == self.n:
            self.total -= self.window[0]
        self.window.append(x)
        self.total += x
        self.value = self.total / self.n if len(self.window) == self.n else None
        return self.value

    def peek(self, x: float) -> float | None:
        """The value update(x) would return, without storing x."""
        if len(self.window) == self.n:
            return (self.total - self.window[0] + x) / self.n
        return (self.total + x) / self.n if len(self.window) == self.n - 1 else None


class RSI:
    """Wilder's RSI.

    change[t] = close[t] - close[t-1]; gain = max(change, 0), loss = max(-change, 0)
    First average: simple mean of the first n gains (losses).
    After that:    avg = (avg_prev * (n-1) + current) / n
    RSI = 100 - 100 / (1 + avg_gain / avg_loss); 100 if avg_loss == 0
    (50 if both are 0). None until n changes have been seen.
    """

    def __init__(self, n: int):
        self.n = n
        self.prev: float | None = None
        self.gains: list[float] = []
        self.losses: list[float] = []
        self.avg_gain: float | None = None
        self.avg_loss: float | None = None
        self.value: float | None = None

    def update(self, close: float) -> float | None:
        self.value = self._step(close, commit=True)
        return self.value

    def peek(self, close: float) -> float | None:
        """The value update(close) would return, without storing close."""
        return self._step(close, commit=False)

    def _step(self, close: float, commit: bool) -> float | None:
        if self.prev is None:
            if commit:
                self.prev = close
            return None
        change = close - self.prev
        gain, loss = max(change, 0.0), max(-change, 0.0)

        if self.avg_gain is None:
            gains, losses = self.gains + [gain], self.losses + [loss]
            if commit:
                self.prev, self.gains, self.losses = close, gains, losses
            if len(gains) < self.n:
                return None
            avg_gain, avg_loss = sum(gains) / self.n, sum(losses) / self.n
        else:
            avg_gain = (self.avg_gain * (self.n - 1) + gain) / self.n
            avg_loss = (self.avg_loss * (self.n - 1) + loss) / self.n
            if commit:
                self.prev = close
        if commit:
            self.avg_gain, self.avg_loss = avg_gain, avg_loss

        if avg_loss == 0:
            return 50.0 if avg_gain == 0 else 100.0
        return 100 - 100 / (1 + avg_gain / avg_loss)
