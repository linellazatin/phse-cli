"""Analysis result models."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class IndicatorResult:
    """Container for computed technical indicators."""
    symbol: str
    sma_7: float | None = None
    sma_20: float | None = None
    sma_50: float | None = None
    sma_200: float | None = None
    ema_12: float | None = None
    ema_26: float | None = None
    rsi_14: float | None = None
    macd_line: float | None = None
    macd_signal: float | None = None
    macd_hist: float | None = None
    bb_upper: float | None = None
    bb_middle: float | None = None
    bb_lower: float | None = None
    atr_14: float | None = None
    vwap: float | None = None

    def missing_indicators(self) -> tuple[str, ...]:
        """Name unavailable readings without treating zero as missing."""
        return tuple(label for label, value in (
            ("SMA 7", self.sma_7), ("SMA 20", self.sma_20),
            ("SMA 50", self.sma_50), ("SMA 200", self.sma_200),
            ("EMA 12", self.ema_12), ("EMA 26", self.ema_26),
            ("RSI 14", self.rsi_14), ("MACD", self.macd_signal),
            ("Bollinger bands", self.bb_middle), ("ATR 14", self.atr_14),
            ("period-weighted price", self.vwap),
        ) if value is None)


@dataclass
class Signal:
    """A single trading signal."""
    name: str
    direction: str  # "BUY", "SELL", "NEUTRAL"
    strength: float  # 0.0 to 1.0
    reason: str


@dataclass
class AnalysisResult:
    """Complete analysis for a stock."""
    symbol: str
    indicators: IndicatorResult
    signals: list[Signal] = field(default_factory=list)
    composite_signal: str = "INSUFFICIENT DATA"  # also BUY, HOLD, SELL
    composite_confidence: float = 0.0  # Legacy heuristic for Python callers; not probability.
    composite_score: float = 0.0  # -1.0 (strong sell) to +1.0 (strong buy)
    support_level: float | None = None
    resistance_level: float | None = None
    signal_coverage: tuple[str, ...] = ()

    def score_label(self) -> str:
        if self.composite_signal == "INSUFFICIENT DATA":
            return "Heuristic score: N/A (not a probability; needs at least two rule families)"
        return f"Heuristic score: {self.composite_score:+.3f} (not a probability)"

    def coverage_summary(self) -> str:
        families = ", ".join(self.signal_coverage) or "none"
        missing = ", ".join(self.indicators.missing_indicators()) or "none"
        return f"Available scoring rules: {families}. Unavailable indicators: {missing}."
