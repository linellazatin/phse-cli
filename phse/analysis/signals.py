"""Heuristic signal generation from the latest indicator readings."""

from __future__ import annotations

from .models import AnalysisResult, IndicatorResult, Signal


def generate_signals(result: IndicatorResult, current_price: float) -> AnalysisResult:
    """Score available rule families; neutral families contribute zero weight.

    At least two rule families must be available to report BUY, SELL or HOLD.
    The score is not calibrated to predict returns or a probability of profit.
    """
    signals: list[Signal] = []
    coverage: list[str] = []

    for label, short, long, weight in (
        ("SMA 7/20", result.sma_7, result.sma_20, 0.6),
        ("SMA 50/200", result.sma_50, result.sma_200, 0.8),
    ):
        if short is None or long is None:
            continue
        coverage.append(label)
        if current_price > short > long:
            signals.append(Signal(label, "BUY", weight, f"Price above {label} (bullish alignment)"))
        elif current_price < short < long:
            signals.append(Signal(label, "SELL", weight, f"Price below {label} (bearish alignment)"))
        elif label == "SMA 7/20" and short > long and current_price < short:
            signals.append(Signal(label, "NEUTRAL", 0.0, "SMA7 > SMA20 but price pulling back"))

    ema12, ema26 = result.ema_12, result.ema_26
    if ema12 is not None and ema26 is not None:
        coverage.append("EMA 12/26")
        if ema12 != ema26:
            direction, comparison = ("BUY", ">") if ema12 > ema26 else ("SELL", "<")
            signals.append(Signal("EMA 12/26", direction, 0.5,
                                  f"EMA12 ({ema12:.2f}) {comparison} EMA26 ({ema26:.2f})"))

    rsi = result.rsi_14
    if rsi is not None:
        coverage.append("RSI 14")
        if rsi < 30:
            signals.append(Signal("RSI 14", "BUY", 0.7, f"RSI at {rsi:.1f} (oversold < 30)"))
        elif rsi > 70:
            signals.append(Signal("RSI 14", "SELL", 0.7, f"RSI at {rsi:.1f} (overbought > 70)"))
        elif rsi < 45:
            signals.append(Signal("RSI 14", "BUY", 0.3, f"RSI at {rsi:.1f} (below 45)"))
        elif rsi > 55:
            signals.append(Signal("RSI 14", "SELL", 0.3, f"RSI at {rsi:.1f} (above 55)"))

    lower, middle, upper = result.bb_lower, result.bb_middle, result.bb_upper
    if lower is not None and middle is not None and upper is not None:
        coverage.append("Bollinger")
        if lower < upper and current_price <= lower:
            signals.append(Signal("Bollinger", "BUY", 0.6, f"Price at/below lower band ({lower:.2f})"))
        elif lower < upper and current_price >= upper:
            signals.append(Signal("Bollinger", "SELL", 0.6, f"Price at/above upper band ({upper:.2f})"))

    line, macd_signal = result.macd_line, result.macd_signal
    if line is not None and macd_signal is not None:
        coverage.append("MACD")
        if line != macd_signal:
            direction, comparison = ("BUY", "above") if line > macd_signal else ("SELL", "below")
            signals.append(Signal("MACD", direction, 0.5,
                                  f"MACD line ({line:.3f}) {comparison} signal ({macd_signal:.3f})"))

    buy_score = sum(s.strength for s in signals if s.direction == "BUY")
    sell_score = sum(s.strength for s in signals if s.direction == "SELL")
    score = (buy_score - sell_score) / max(len(coverage), 1)
    threshold_score = round(score, 12)
    if len(coverage) < 2:
        composite, confidence = "INSUFFICIENT DATA", 0.0
    elif threshold_score >= 0.3:
        composite, confidence = "BUY", min(buy_score / 3.0, 1.0)
    elif threshold_score <= -0.3:
        composite, confidence = "SELL", min(sell_score / 3.0, 1.0)
    else:
        composite, confidence = "HOLD", 0.5

    return AnalysisResult(
        symbol=result.symbol,
        indicators=result,
        signals=signals,
        composite_signal=composite,
        composite_confidence=confidence,
        composite_score=score,
        signal_coverage=tuple(coverage),
    )
