"""SMA crossover backtesting with next-observed-open execution."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from itertools import pairwise
from math import isfinite, sqrt
from statistics import mean, stdev

from ..data.models import OHLCV


@dataclass(frozen=True)
class Fill:
    """Simulated execution; price includes slippage, fees are separate."""
    side: str
    signal_date: date
    date: date
    price: float
    shares: float
    fee: float


@dataclass
class BacktestResult:
    """Results based on a marked-to-market strategy equity curve."""
    symbol: str
    strategy: str
    period_days: int  # Input bars, including warmup.
    total_return_pct: float | None
    buy_count: int
    sell_count: int
    win_rate: float | None
    max_drawdown_pct: float | None
    sharpe_ratio: float | None
    benchmark_return_pct: float | None = None
    open_position: bool = False
    fee_rate: float = 0.0
    slippage_rate: float = 0.0
    fills: tuple[Fill, ...] = ()
    equity_curve: tuple[tuple[date, float], ...] = ()
    exposure_pct: float | None = None
    pending_order: str | None = None


def validate_backtest_parameters(short: int, long: int, fee: float, slippage: float) -> None:
    if not 0 < short < long:
        raise ValueError("SMA periods must satisfy 0 < short < long")
    if not 0 <= fee < 1 or not 0 <= slippage < 1:
        raise ValueError("Fee and slippage rates must be in [0, 1)")


def backtest_sma_crossover(
    ohlcv: list[OHLCV],
    symbol: str,
    short_period: int = 7,
    long_period: int = 20,
    *,
    fee_rate: float = 0.0,
    slippage_rate: float = 0.0,
) -> BacktestResult:
    """Compare consecutive SMA states at the close, then fill at the next open.

    Starts in cash with one unit of capital and permits fractional shares. Both
    sides pay proportional fees and slippage. Open positions and buy-and-hold
    are marked at the final close without a simulated sale. Corporate actions
    and dividends are not modeled. Sharpe assumes 252 sessions and zero risk-free
    return, using changes between observed session marks.
    """
    validate_backtest_parameters(short_period, long_period, fee_rate, slippage_rate)
    strategy = f"SMA {short_period}/{long_period} Crossover"
    if len(ohlcv) < long_period + 10:
        return BacktestResult(symbol, strategy, len(ohlcv), None, 0, 0, None, None, None,
                              fee_rate=fee_rate, slippage_rate=slippage_rate)
    for i, bar in enumerate(ohlcv):
        if i and bar.date <= ohlcv[i - 1].date:
            raise ValueError("Backtest bars must have unique ascending dates")
        if not all(isfinite(price) and price > 0 for price in (bar.open, bar.close)):
            raise ValueError(f"Invalid backtest open or close for {bar.date}")

    closes = [bar.close for bar in ohlcv]

    def spread(i: int) -> float:
        return (sum(closes[i + 1 - short_period:i + 1]) / short_period
                - sum(closes[i + 1 - long_period:i + 1]) / long_period)

    cash, shares = 1.0, 0.0
    entry_equity = 1.0
    buys = sells = wins = exposed = 0
    fills: list[Fill] = []
    pending = None
    # Baseline close is the first date with two valid consecutive SMA observations.
    equity = [(ohlcv[long_period].date, cash)]
    previous = spread(long_period - 1)
    for i in range(long_period, len(ohlcv)):
        bar = ohlcv[i]
        if pending == "BUY":
            entry_equity = cash
            price = bar.open * (1 + slippage_rate)
            shares = cash / (price * (1 + fee_rate))
            fills.append(Fill(pending, ohlcv[i - 1].date, bar.date, price, shares,
                              shares * price * fee_rate))
            cash = 0.0
            buys += 1
        elif pending == "SELL":
            price = bar.open * (1 - slippage_rate)
            proceeds = shares * price
            fee = proceeds * fee_rate
            fills.append(Fill(pending, ohlcv[i - 1].date, bar.date, price, shares, fee))
            cash = proceeds - fee
            shares = 0.0
            sells += 1
            wins += cash > entry_equity

        if i > long_period:
            equity.append((bar.date, cash + shares * bar.close))
            exposed += bool(shares)
        current = spread(i)
        pending = None
        if not shares and previous <= 0 < current:
            pending = "BUY"
        elif shares and previous >= 0 > current:
            pending = "SELL"
        previous = current

    peak = 1.0
    max_dd = 0.0
    for _, value in equity:
        peak = max(peak, value)
        max_dd = max(max_dd, (peak - value) / peak * 100)
    daily = [end[1] / start[1] - 1 for start, end in pairwise(equity)]
    deviation = stdev(daily) if len(daily) > 1 else 0
    sharpe = mean(daily) / deviation * sqrt(252) if deviation else None
    benchmark_entry = ohlcv[long_period + 1].open * (1 + slippage_rate) * (1 + fee_rate)
    benchmark = (closes[-1] / benchmark_entry - 1) * 100
    return BacktestResult(
        symbol, strategy, len(ohlcv), (equity[-1][1] - 1) * 100,
        buys, sells, wins / sells * 100 if sells else None, max_dd, sharpe,
        benchmark, bool(shares), fee_rate, slippage_rate, tuple(fills), tuple(equity),
        exposed / len(daily) * 100, pending,
    )
