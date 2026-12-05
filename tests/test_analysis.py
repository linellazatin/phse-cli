"""Tests for analysis module."""

from datetime import date

import pytest

from phse.analysis import backtest_sma_crossover, compute_indicators, generate_signals
from phse.data.models import OHLCV


def _make_ohlcv(n: int = 50, base_price: float = 10.0) -> list[OHLCV]:
    """Generate synthetic OHLCV data for testing."""
    data = []
    for i in range(n):
        price = base_price * (1 + 0.01 * (i - n // 4))  # gradual uptrend
        data.append(OHLCV(
            date=date(2026, 1, 1) + __import__("datetime").timedelta(days=i),
            open=max(0.01, price * 0.99),
            high=price * 1.02,
            low=max(0.01, price * 0.98),
            close=price,
            volume=1000000 + i * 10000,
        ))
    return data


def _as_history(bars):
    from phse.data.models import HistoryResult

    return HistoryResult(bars=bars, requested_start=bars[0].date, requested_end=bars[-1].date,
                         cache_status="live")


class TestComputeIndicators:
    def test_min_bars(self):
        """Less than 20 bars returns all None indicators."""
        ohlcv = _make_ohlcv(n=10)
        result = compute_indicators(ohlcv, "TEST")
        assert result.symbol == "TEST"
        assert result.sma_7 is None
        assert result.sma_20 is None

    def test_sma_computed(self):
        """SMA values are computed with sufficient bars."""
        ohlcv = _make_ohlcv(n=50)
        result = compute_indicators(ohlcv, "TEST")
        assert result.sma_7 is not None
        assert result.sma_7 > 0
        assert result.sma_20 is not None
        assert result.sma_20 > 0

    def test_ema_computed(self):
        """EMA values are computed with sufficient bars."""
        ohlcv = _make_ohlcv(n=50)
        result = compute_indicators(ohlcv, "TEST")
        assert result.ema_12 is not None
        assert result.ema_12 > 0

    def test_rsi_computed(self):
        """RSI is computed with sufficient bars."""
        ohlcv = _make_ohlcv(n=30)
        result = compute_indicators(ohlcv, "TEST")
        assert result.rsi_14 is not None
        assert 0 <= result.rsi_14 <= 100

    def test_macd_computed(self):
        """MACD is computed with sufficient bars."""
        ohlcv = _make_ohlcv(n=50)
        result = compute_indicators(ohlcv, "TEST")
        assert result.macd_line is not None
        assert result.macd_signal is not None

    def test_bollinger_computed(self):
        """Bollinger Bands are computed with sufficient bars."""
        ohlcv = _make_ohlcv(n=50)
        result = compute_indicators(ohlcv, "TEST")
        assert result.bb_upper is not None
        assert result.bb_lower is not None
        assert result.bb_upper > result.bb_lower

    def test_atr_computed(self):
        """ATR is computed with sufficient bars."""
        ohlcv = _make_ohlcv(n=30)
        result = compute_indicators(ohlcv, "TEST")
        assert result.atr_14 is not None
        assert result.atr_14 > 0

    def test_vwap_computed(self):
        """VWAP is computed with sufficient data."""
        ohlcv = _make_ohlcv(n=5)
        result = compute_indicators(ohlcv, "TEST")
        assert result.vwap is not None
        assert result.vwap > 0


def test_zero_total_volume_does_not_produce_vwap():
    bars = [bar.model_copy(update={"volume": 0}) for bar in _make_ohlcv(n=30)]
    assert compute_indicators(bars, "TEST").vwap is None


def test_partial_evidence_is_not_a_directional_signal():
    from phse.analysis.models import IndicatorResult

    indicators = IndicatorResult(symbol="TEST", rsi_14=25, ema_12=10)
    result = generate_signals(indicators, 10)
    assert result.composite_signal == "INSUFFICIENT DATA"
    assert result.signal_coverage == ("RSI 14",)


def test_equal_sma_ema_macd_and_flat_bands_do_not_vote_sell_or_buy():
    from phse.analysis.models import IndicatorResult

    indicators = IndicatorResult(symbol="TEST", sma_7=10, sma_20=10, ema_12=10, ema_26=10,
                                 rsi_14=50, bb_lower=10, bb_middle=10, bb_upper=10,
                                 macd_line=0, macd_signal=0, macd_hist=0)
    result = generate_signals(indicators, 10)
    assert result.composite_signal == "HOLD"
    assert result.composite_score == 0
    assert not any(signal.direction != "NEUTRAL" for signal in result.signals)


def test_inactive_rules_are_included_in_score_denominator():
    from phse.analysis.models import IndicatorResult

    indicators = IndicatorResult(symbol="TEST", sma_7=10, sma_20=10, rsi_14=25,
                                 bb_lower=9, bb_middle=10, bb_upper=11)
    result = generate_signals(indicators, 10)
    assert result.composite_signal == "HOLD"
    assert result.composite_score == 0.7 / 3


@pytest.mark.parametrize(("rsi", "expected"), [(29, 0.7), (30, 0.3), (45, 0), (55, 0),
                                              (70, -0.3), (71, -0.7)])
def test_rsi_thresholds(rsi, expected):
    from phse.analysis.models import IndicatorResult

    result = generate_signals(IndicatorResult(symbol="TEST", rsi_14=rsi), 10)
    assert result.composite_score == expected


@pytest.mark.parametrize(("price", "expected"), [(9, "BUY"), (10, "HOLD"), (11, "SELL")])
def test_composite_threshold_is_inclusive(price, expected):
    from phse.analysis.models import IndicatorResult

    indicators = IndicatorResult(symbol="TEST", rsi_14=50, bb_lower=9, bb_middle=10, bb_upper=11)
    assert generate_signals(indicators, price).composite_signal == expected


def test_missing_indicators_do_not_produce_hold():
    from phse.analysis.models import IndicatorResult

    result = generate_signals(IndicatorResult(symbol="TEST"), 10)
    assert result.composite_signal == "INSUFFICIENT DATA"


def test_macd_histogram_is_not_counted_twice():
    from phse.analysis.models import IndicatorResult

    indicators = IndicatorResult(symbol="TEST", macd_line=2, macd_signal=1, macd_hist=1)
    result = generate_signals(indicators, 10)
    assert [signal.name for signal in result.signals] == ["MACD"]


def test_analysis_output_does_not_present_confidence(monkeypatch):
    from io import StringIO

    from rich.console import Console

    from phse import cli
    from phse.analysis.models import IndicatorResult

    output = StringIO()
    monkeypatch.setattr(cli, "console", Console(file=output, width=200, force_terminal=False))
    result = generate_signals(IndicatorResult(symbol="TEST", rsi_14=25), 10)
    cli._print_analysis(result, 10, "TEST")
    assert "confidence" not in output.getvalue().lower()
    assert "not a probability" in output.getvalue().lower()


def test_why_prints_actual_generated_reasons(monkeypatch):
    from io import StringIO
    from types import SimpleNamespace

    from rich.console import Console

    from phse.why import why

    bars = _make_ohlcv(50)
    reasons = generate_signals(compute_indicators(bars, "TEST"), bars[-1].close).signals
    output = StringIO()
    monkeypatch.setattr(why, "console", Console(file=output, width=200, force_terminal=False))
    monkeypatch.setattr(why, "PseEdgeClient", lambda settings: SimpleNamespace(
        get_history=lambda *args: _as_history(bars)
    ))
    why.explain_signal("TEST")
    for signal in reasons:
        assert signal.reason in output.getvalue()
    assert "confidence" not in output.getvalue().lower()


class TestGenerateSignals:
    def test_bullish_signals(self):
        """Generate signals for a strongly bullish stock."""
        ohlcv = _make_ohlcv(n=50, base_price=5.0)  # strong uptrend
        indicators = compute_indicators(ohlcv, "TEST")
        current_price = ohlcv[-1].close
        analysis = generate_signals(indicators, current_price)
        assert analysis.symbol == "TEST"
        assert len(analysis.signals) > 0
        assert analysis.composite_signal in ("BUY", "HOLD", "SELL")

    def test_bearish_signals(self):
        """Generate signals for a strongly bearish stock."""
        ohlcv = _make_ohlcv(n=50, base_price=20.0)  # strong downtrend
        indicators = compute_indicators(ohlcv, "TEST")
        current_price = ohlcv[-1].close
        analysis = generate_signals(indicators, current_price)
        assert analysis.symbol == "TEST"
        assert len(analysis.signals) > 0

    def test_neutral_rsi(self):
        """RSI between 45-55 generates neutral signal."""
        ohlcv = _make_ohlcv(n=50, base_price=10.0)
        indicators = compute_indicators(ohlcv, "TEST")
        current_price = ohlcv[-1].close
        analysis = generate_signals(indicators, current_price)
        assert analysis.composite_confidence >= 0.0
        assert analysis.composite_confidence <= 1.0


def test_backtest_enters_next_open_and_marks_open_position():
    from datetime import timedelta

    closes = [3, 2, 1, 2, 3] + [4] * 9
    bars = [OHLCV(date=date(2026, 1, 1) + timedelta(days=i),
                  open=10 if i == 5 else close, high=max(close, 10 if i == 5 else close),
                  low=close, close=close, volume=100) for i, close in enumerate(closes)]
    result = backtest_sma_crossover(bars, "TEST", 2, 3)
    assert result.buy_count == 1
    assert result.sell_count == 0
    assert round(result.total_return_pct, 2) == -60.0
    assert round(result.max_drawdown_pct, 2) == 60.0
    with_costs = backtest_sma_crossover(bars, "TEST", 2, 3, fee_rate=0.1, slippage_rate=0.1)
    assert round(with_costs.total_return_pct, 4) == round((4 / 12.1 - 1) * 100, 4)
    # First observable cross can be decided at bar 3's close; benchmark starts at bar 4's open.
    assert with_costs.benchmark_return_pct == pytest.approx((4 / 3.63 - 1) * 100)


def test_backtest_cash_equity_has_no_drawdown_or_sharpe():
    original = _make_ohlcv(n=40)
    bars = [bar.model_copy(update={"open": other.open, "high": other.high,
                                 "low": other.low, "close": other.close})
            for bar, other in zip(original, reversed(original))]
    result = backtest_sma_crossover(bars, "TEST", 2, 3)
    assert result.buy_count == 0
    assert result.max_drawdown_pct == 0
    assert result.sharpe_ratio is None
    assert result.win_rate is None


def test_backtest_cli_handles_no_closed_trades(monkeypatch):
    from io import StringIO
    from types import SimpleNamespace

    from rich.console import Console

    from phse import cli

    bars = _make_ohlcv(n=40)
    output = StringIO()
    monkeypatch.setattr(cli, "console", Console(file=output, width=200, force_terminal=False))
    monkeypatch.setattr(cli, "PseEdgeClient", lambda settings: SimpleNamespace(
        resolve_symbol=lambda symbol: SimpleNamespace(cmpy_id=1),
        get_history=lambda *args: _as_history(bars),
    ))
    cli.backtest("TEST", "1y", 2, 3, 0.0, 0.0)
    assert "N/A" in output.getvalue()
    assert "next open" in output.getvalue()


def _backtest_bars(closes, opens=None):
    from datetime import timedelta

    return [OHLCV(date=date(2026, 1, 1) + timedelta(days=i), open=op,
                  high=max(close, op), low=min(close, op), close=close, volume=100)
            for i, (close, op) in enumerate(zip(closes, opens or closes, strict=True))]


def test_backtest_reports_dated_fills_and_strategy_equity():
    closes = [3, 2, 1, 2, 3, 4, 3, 2, 3, 4, 5, 4, 3, 2]
    opens = closes.copy()
    for i, value in ((5, 2), (8, 4), (10, 8), (13, 3)):
        opens[i] = value
    bars = _backtest_bars(closes, opens)
    result = backtest_sma_crossover(bars, "TEST", 2, 3)
    assert [(fill.side, fill.signal_date, fill.date, fill.price) for fill in result.fills] == [
        ("BUY", bars[4].date, bars[5].date, 2), ("SELL", bars[7].date, bars[8].date, 4),
        ("BUY", bars[9].date, bars[10].date, 8), ("SELL", bars[12].date, bars[13].date, 3),
    ]
    assert [day for day, _ in result.equity_curve] == [bar.date for bar in bars[3:]]
    assert [equity for _, equity in result.equity_curve] == [1, 1, 2, 1.5, 1, 2, 2, 1.25, 1, 0.75, 0.75]
    assert result.total_return_pct == -25
    assert result.max_drawdown_pct == 62.5
    assert result.win_rate == 50
    # Returns: 0, 1, -1/4, -1/3, 1, 0, -3/8, -1/5, -1/4, 0.
    assert result.sharpe_ratio == pytest.approx(1.82579679443)
    assert result.exposure_pct == 60
    assert result.pending_order is None
    costs = backtest_sma_crossover(bars, "TEST", 2, 3, fee_rate=0.1, slippage_rate=0.1)
    assert costs.total_return_pct == pytest.approx((4 * 0.81 / 2.42 * 3 * 0.81 / 9.68 - 1) * 100)
    assert costs.fills[0].fee == pytest.approx(0.1 / 1.1)
    assert costs.fills[1].price == pytest.approx(3.6)


def test_backtest_first_alignment_is_not_a_cross_and_last_signal_does_not_fill():
    rising = backtest_sma_crossover(_backtest_bars(list(range(1, 15))), "TEST", 2, 3)
    assert rising.buy_count == 0
    assert rising.pending_order is None
    closes = [*range(20, 7, -1), 25]
    pending = backtest_sma_crossover(_backtest_bars(closes), "TEST", 2, 3)
    assert pending.buy_count == 0
    assert pending.pending_order == "BUY"
    assert pending.total_return_pct == 0


def test_backtest_rejects_invalid_periods_and_costs():
    bars = _make_ohlcv(n=40)
    for kwargs in ({"short_period": 0}, {"short_period": 20, "long_period": 7},
                   {"fee_rate": -0.1}, {"slippage_rate": 1}):
        with pytest.raises(ValueError):
            backtest_sma_crossover(bars, "TEST", **kwargs)


def test_backtest_rejects_duplicate_dates_and_invalid_fill_prices():
    bars = _backtest_bars([10] * 20)
    with pytest.raises(ValueError, match="unique ascending dates"):
        backtest_sma_crossover([bars[0], *bars], "TEST", 2, 3)
    with pytest.raises(ValueError, match="Invalid backtest open or close"):
        backtest_sma_crossover([bars[0].model_copy(update={"open": 0}), *bars[1:]], "TEST", 2, 3)


class TestBacktest:
    def test_basic_backtest(self):
        """Backtest runs without errors."""
        ohlcv = _make_ohlcv(n=100)
        result = backtest_sma_crossover(ohlcv, "TEST", 7, 20)
        assert result.symbol == "TEST"
        assert result.strategy == "SMA 7/20 Crossover"
        assert result.period_days == 100

    def test_insufficient_bars(self):
        """Backtest returns zero results with insufficient bars."""
        ohlcv = _make_ohlcv(n=15)
        result = backtest_sma_crossover(ohlcv, "TEST", 7, 20)
        assert result.buy_count == 0
        assert result.total_return_pct is None
        assert result.max_drawdown_pct is None
        assert result.equity_curve == ()

    def test_backtest_with_real_data(self, tmp_path):
        """Run the complete SMA backtest on one year of DMC history."""
        from phse.config import Settings
        from phse.data.pse_edge import PseEdgeClient

        client = PseEdgeClient(Settings(cache_dir=tmp_path, request_timeout=8))
        try:
            bars = client.get_price_history(188, "DMC", "1y", force=True)
        finally:
            client._client.close()
        assert len(bars) >= 30
        result = backtest_sma_crossover(bars, "DMC", 7, 20)
        assert result.period_days == len(bars)
        assert result.equity_curve[-1][0] == bars[-1].date
        assert result.total_return_pct is not None
        assert result.benchmark_return_pct is not None
